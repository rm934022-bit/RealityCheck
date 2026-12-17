"""Isolated FAISS subprocess worker preventing dual-libomp loading with PyTorch on macOS arm64.

This worker process imports ONLY stdlib, numpy, and faiss (never torch or sklearn), ensuring
exactly one OpenMP runtime (faiss/.dylibs/libomp.dylib) exists in its address space.
"""

from __future__ import annotations

import atexit
import base64
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import numpy as np


class FaissSubprocessClient:
    """Thread-safe persistent JSON-over-stdio client for an isolated FAISS worker process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        atexit.register(self.close)

    def _ensure_started(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        backend_dir = str(Path(__file__).resolve().parents[2])
        env = dict(os.environ)
        # Ensure clean single-OpenMP environment without needing KMP_DUPLICATE_LIB_OK
        env.pop("KMP_DUPLICATE_LIB_OK", None)
        env["OMP_NUM_THREADS"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{backend_dir}{os.pathsep}{existing_pp}" if existing_pp else backend_dir

        self._proc = subprocess.Popen(
            [sys.executable, "-m", "app.retrieval.faiss_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        return self._proc

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            line = json.dumps(payload) + "\n"
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
                resp_line = proc.stdout.readline()
            except BrokenPipeError:
                self.close()
                proc = self._ensure_started()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(line)
                proc.stdin.flush()
                resp_line = proc.stdout.readline()

            if not resp_line:
                err_out = proc.stderr.read() if proc.stderr else ""
                self.close()
                raise RuntimeError(f"FAISS isolated worker terminated unexpectedly: {err_out[:400]}")

            resp = json.loads(resp_line)
            if not resp.get("ok"):
                raise RuntimeError(resp.get("error", "Unknown FAISS worker error"))
            return resp

    def build_index(self, *, vectors: np.ndarray, output_path: Path) -> int:
        arr = np.ascontiguousarray(vectors, dtype=np.float32)
        b64 = base64.b64encode(arr.tobytes()).decode("ascii")
        resp = self.request(
            {
                "cmd": "build",
                "rows": int(arr.shape[0]),
                "dim": int(arr.shape[1]),
                "vectors_b64": b64,
                "output_path": str(output_path),
            }
        )
        return int(resp["ntotal"])

    def load_index(self, *, index_key: str, index_path: Path) -> tuple[int, int]:
        resp = self.request(
            {
                "cmd": "load",
                "index_key": index_key,
                "index_path": str(index_path),
            }
        )
        return int(resp["ntotal"]), int(resp["d"])

    def search_index(
        self,
        *,
        index_key: str,
        index_path: Path,
        query_vector: np.ndarray,
        k: int,
    ) -> list[tuple[int, float]]:
        q_arr = np.ascontiguousarray(query_vector.reshape(1, -1), dtype=np.float32)
        b64 = base64.b64encode(q_arr.tobytes()).decode("ascii")
        resp = self.request(
            {
                "cmd": "search",
                "index_key": index_key,
                "index_path": str(index_path),
                "dim": int(q_arr.shape[1]),
                "query_b64": b64,
                "k": int(k),
            }
        )
        return [(int(i), float(s)) for i, s in resp["hits"]]

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            finally:
                self._proc = None


_GLOBAL_FAISS_CLIENT: FaissSubprocessClient | None = None
_CLIENT_INIT_LOCK = threading.Lock()


def get_faiss_subprocess_client() -> FaissSubprocessClient:
    global _GLOBAL_FAISS_CLIENT
    with _CLIENT_INIT_LOCK:
        if _GLOBAL_FAISS_CLIENT is None:
            _GLOBAL_FAISS_CLIENT = FaissSubprocessClient()
        return _GLOBAL_FAISS_CLIENT


def _worker_loop() -> int:
    import faiss

    faiss.omp_set_num_threads(1)
    loaded_indexes: dict[str, tuple[str, tuple[int, int], Any]] = {}

    def _get_or_read(index_key: str, index_path: str, *, force_reload: bool = False) -> Any:
        st = os.stat(index_path)
        sig = (st.st_mtime_ns, st.st_size)
        cached = loaded_indexes.get(index_key)
        if not force_reload and cached is not None and cached[0] == index_path and cached[1] == sig:
            return cached[2]
        idx = faiss.read_index(index_path)
        loaded_indexes[index_key] = (index_path, sig, idx)
        return idx

    for raw_line in sys.stdin:
        if not raw_line.strip():
            continue
        try:
            req = json.loads(raw_line)
            cmd = req.get("cmd")
            if cmd == "ping":
                resp: dict[str, Any] = {"ok": True, "faiss_version": getattr(faiss, "__version__", "unknown")}
            elif cmd == "build":
                rows, dim = int(req["rows"]), int(req["dim"])
                buf = base64.b64decode(req["vectors_b64"])
                vecs = np.frombuffer(buf, dtype=np.float32).reshape(rows, dim).copy()
                base_flat = faiss.IndexFlatIP(dim)
                id_index = faiss.IndexIDMap2(base_flat)
                if rows > 0:
                    id_index.add_with_ids(vecs, np.arange(rows, dtype=np.int64))
                faiss.write_index(id_index, req["output_path"])
                resp = {"ok": True, "ntotal": int(id_index.ntotal)}
            elif cmd == "load":
                idx = _get_or_read(req["index_key"], req["index_path"], force_reload=True)
                resp = {"ok": True, "ntotal": int(idx.ntotal), "d": int(idx.d)}
            elif cmd == "search":
                idx = _get_or_read(req["index_key"], req["index_path"])
                dim = int(req["dim"])
                k = min(int(req["k"]), int(idx.ntotal))
                if k <= 0:
                    resp = {"ok": True, "hits": []}
                else:
                    q_buf = base64.b64decode(req["query_b64"])
                    q_vec = np.frombuffer(q_buf, dtype=np.float32).reshape(1, dim).copy()
                    scores, ids = idx.search(q_vec, k)
                    hits = [
                        [int(iid), float(sc)]
                        for sc, iid in zip(scores[0], ids[0])
                        if int(iid) >= 0
                    ]
                    resp = {"ok": True, "hits": hits}
            else:
                resp = {"ok": False, "error": f"Unknown command: {cmd!r}"}
        except Exception as exc:
            resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(_worker_loop())
