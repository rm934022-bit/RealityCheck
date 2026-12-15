"""Optional offline local LLM service (disabled by default; strictly bounded by FactGate)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Protocol

from app.llm.contracts import (
    LLMInterpretationSuggestion,
    LLMModelInfo,
    LLMStatusResponse,
    LLMWordingResult,
)
from app.schemas.submission import FinalAction, StatedPrice

_CANDIDATE_MODELS: tuple[tuple[str, str, str, str], ...] = (
    (
        "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "91cad51170dc346986eccefdc2dd33a9da36ead9",
        "Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "Apache-2.0",
    ),
    (
        "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "9217f5db79a29953eb74d5343926648285ec7e67",
        "Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "Apache-2.0",
    ),
)

_JSON_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)


class LocalLLMBackend(Protocol):
    """Protocol for an offline local LLM backend returning (text, tokens_in, tokens_out)."""

    def generate(self, prompt: str, *, max_tokens: int = 128) -> tuple[str, int, int]:
        ...


class LlamaCppLocalBackend:
    """Lazy llama-cpp-python wrapper for local GGUF inference (zero network calls)."""

    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._llm = None

    def _ensure_loaded(self) -> None:
        if self._llm is not None:
            return
        from llama_cpp import Llama  # type: ignore[import-not-found]

        try:
            self._llm = Llama(
                model_path=str(self._model_path),
                n_ctx=2048,
                n_gpu_layers=-1,
                verbose=False,
            )
        except Exception:
            self._llm = Llama(
                model_path=str(self._model_path),
                n_ctx=2048,
                n_gpu_layers=0,
                verbose=False,
            )

    def generate(self, prompt: str, *, max_tokens: int = 160) -> tuple[str, int, int]:
        self._ensure_loaded()
        assert self._llm is not None
        out = self._llm.create_chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict semantic query parser for an Indian retail shopping assistant. "
                        "Output ONLY valid compact JSON. Never invent SKU IDs, prices, or policies."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=0.0,
        )
        text = str(out["choices"][0]["message"]["content"] or "").strip()
        usage = out.get("usage", {})
        tin = int(usage.get("prompt_tokens", 0))
        tout = int(usage.get("completion_tokens", 0))
        return text, tin, tout


class OptionalLocalLLMService:
    """Optional offline Qwen2.5 GGUF assistant (disabled by default; never trusted for facts)."""

    def __init__(
        self,
        *,
        models_dir: Path,
        enabled_by_default: bool = False,
        backend: LocalLLMBackend | None = None,
    ) -> None:
        self._models_dir = models_dir.resolve()
        self._enabled_by_default = enabled_by_default
        self._injected_backend = backend
        self._llama_backend: LlamaCppLocalBackend | None = None
        self._info = self._probe_model()

    def _probe_model(self) -> LLMModelInfo:
        chosen_meta = _CANDIDATE_MODELS[0]
        chosen_path = self._models_dir / chosen_meta[2]
        file_present = False
        for meta in _CANDIDATE_MODELS:
            p = self._models_dir / meta[2]
            if p.is_file() and p.stat().st_size > 0:
                chosen_meta = meta
                chosen_path = p
                file_present = True
                break

        if self._injected_backend is not None:
            return LLMModelInfo(
                model_id=chosen_meta[0],
                revision=chosen_meta[1],
                gguf_filename=chosen_path.name,
                licence=chosen_meta[3],
                model_path=str(chosen_path),
                model_file_present=file_present,
                runtime_backend="injected_backend",
                available=True,
                enabled_by_default=self._enabled_by_default,
            )

        llama_installed = False
        try:
            import llama_cpp  # noqa: F401
            llama_installed = True
        except ImportError:
            llama_installed = False

        available = file_present and llama_installed
        return LLMModelInfo(
            model_id=chosen_meta[0],
            revision=chosen_meta[1],
            gguf_filename=chosen_path.name,
            licence=chosen_meta[3],
            model_path=str(chosen_path),
            model_file_present=file_present,
            runtime_backend="llama_cpp" if available else "unavailable",
            available=available,
            enabled_by_default=self._enabled_by_default,
        )

    @property
    def info(self) -> LLMModelInfo:
        return self._info

    def status(self) -> LLMStatusResponse:
        if self._info.available:
            note = "Local GGUF model available; disabled by default unless explicitly requested."
        elif not self._info.model_file_present:
            note = (
                "No GGUF model cached in models/ (run `python download_models.py --set default` while online). "
                "Operating in zero-token deterministic mode."
            )
        else:
            note = "GGUF file present but llama-cpp-python is not installed; operating in zero-token deterministic mode."
        return LLMStatusResponse(
            enabled_by_default=self._enabled_by_default,
            active=self._enabled_by_default and self._info.available,
            model_info=self._info,
            notes=note,
        )

    def _get_backend(self) -> LocalLLMBackend | None:
        if self._injected_backend is not None:
            return self._injected_backend
        if not self._info.available:
            return None
        if self._llama_backend is None:
            self._llama_backend = LlamaCppLocalBackend(Path(self._info.model_path))
        return self._llama_backend

    def interpret_uncertain_query(
        self, raw_query: str
    ) -> tuple[LLMInterpretationSuggestion | None, int, int, float]:
        """Extract schema-validated structured query understanding without inventing catalogue facts."""
        backend = self._get_backend()
        if backend is None:
            return None, 0, 0, 0.0

        t0 = time.perf_counter()
        prompt = (
            "Parse this Indian retail shopping query into valid JSON with ONLY these keys:\n"
            '{"clarified_query": string|null, "intent": "PRODUCT_SEARCH|PRODUCT_LOOKUP|PRICE_LOOKUP|STOCK_LOOKUP|ATTRIBUTE_LOOKUP|PRODUCT_COMPARISON|POLICY_QUERY|FOLLOW_UP|UNSUPPORTED_REQUEST", '
            '"product_entities": [string], "category": string|null, "requested_facts": [string], '
            '"hard_constraints": [string], "soft_preferences": [string], '
            '"price_boundaries": {"min_price_inr": int|null, "max_price_inr": int|null}, '
            '"negation": [string], "comparison_criteria": [string], "policy_topics": [string], '
            '"follow_up_references": [string], "ambiguity": bool, "unsupported_instructions": bool, "notes": string}\n'
            "Rules: NEVER invent SKU IDs or prices; translate Hinglish shopping terms into clarified_query cleanly.\n"
            f"Query: {raw_query}"
        )
        tin = 0
        tout = 0
        try:
            raw_out, tin, tout = backend.generate(prompt, max_tokens=260)
            m = _JSON_OBJ_RE.search(raw_out)
            if not m:
                return None, tin, tout, round((time.perf_counter() - t0) * 1000.0, 3)
            raw_dict = json.loads(m.group(0))
            if not isinstance(raw_dict, dict):
                return None, tin, tout, round((time.perf_counter() - t0) * 1000.0, 3)
            if "detected_intent_hint" not in raw_dict and isinstance(raw_dict.get("intent"), str):
                raw_dict["detected_intent_hint"] = raw_dict["intent"][:64]
            allowed_keys = set(LLMInterpretationSuggestion.model_fields)
            list_fields = {
                "product_entities", "requested_facts", "hard_constraints", "soft_preferences",
                "attribute_conditions", "negation", "comparison_criteria", "policy_topics", "follow_up_references",
            }
            clean_dict: dict[str, object] = {}
            for k, v in raw_dict.items():
                if k not in allowed_keys or v is None:
                    continue
                if k in list_fields:
                    if isinstance(v, list):
                        clean_dict[k] = [str(x) for x in v if x is not None][:10]
                    elif isinstance(v, str) and v.strip():
                        clean_dict[k] = [v.strip()]
                elif k in ("ambiguity", "unsupported_instructions"):
                    clean_dict[k] = bool(v)
                elif k == "price_boundaries":
                    if isinstance(v, dict):
                        clean_dict[k] = {
                            str(pk): pv for pk, pv in v.items() if isinstance(pv, (int, float, bool)) or pv is None
                        }
                elif k in ("clarified_query", "detected_intent_hint", "intent", "category", "notes"):
                    clean_dict[k] = str(v)[:300]
            parsed = LLMInterpretationSuggestion.model_validate(clean_dict)
            if not parsed.clarified_query:
                parts: list[str] = []
                if parsed.category:
                    parts.append(parsed.category)
                parts.extend(parsed.product_entities[:3])
                parts.extend(parsed.hard_constraints[:3])
                parts.extend(parsed.policy_topics[:2])
                if parsed.price_boundaries.get("max_price_inr"):
                    parts.append(f"under ₹{parsed.price_boundaries['max_price_inr']}")
                if parts:
                    parsed = parsed.model_copy(update={"clarified_query": " ".join(parts)[:300]})
            return parsed, tin, tout, round((time.perf_counter() - t0) * 1000.0, 3)
        except Exception:
            return None, tin, tout, round((time.perf_counter() - t0) * 1000.0, 3)

    def polish_non_factual_wording(
        self,
        *,
        draft_text: str,
        action: FinalAction,
        cited_product_ids: list[str],
        cited_policy_sections: list[str],
        stated_prices: list[StatedPrice],
    ) -> LLMWordingResult:
        """Optionally polish conversational wording while preserving all IDs, policy sections, and prices."""
        backend = self._get_backend()
        if backend is None:
            return LLMWordingResult(
                rewritten_text=draft_text,
                used_llm=False,
                rejected_reason="LLM backend unavailable",
            )

        t0 = time.perf_counter()
        prompt = (
            "Polish the wording of this customer response to sound natural and polite. "
            "Do NOT change, add, or remove any SKU ID, policy section number, rupee price, or factual claim.\n"
            f"Draft ({action.value}): {draft_text}\nRewritten:"
        )
        try:
            raw_out, tin, tout = backend.generate(prompt, max_tokens=160)
            lat = round((time.perf_counter() - t0) * 1000.0, 3)
            candidate = raw_out.strip()
            if not candidate:
                return LLMWordingResult(
                    rewritten_text=draft_text,
                    tokens_in=tin,
                    tokens_out=tout,
                    latency_ms=lat,
                    used_llm=True,
                    rejected_reason="Empty LLM wording output",
                )
            # Enforce exact preservation of every cited SKU and stated price token before FactGate
            for pid in cited_product_ids:
                if pid not in candidate:
                    return LLMWordingResult(
                        rewritten_text=draft_text,
                        tokens_in=tin,
                        tokens_out=tout,
                        latency_ms=lat,
                        used_llm=True,
                        rejected_reason=f"LLM wording dropped cited SKU {pid}",
                    )
            for sp in stated_prices:
                if str(sp.price_inr) not in candidate.replace(",", ""):
                    return LLMWordingResult(
                        rewritten_text=draft_text,
                        tokens_in=tin,
                        tokens_out=tout,
                        latency_ms=lat,
                        used_llm=True,
                        rejected_reason=f"LLM wording dropped or altered stated price {sp.price_inr}",
                    )
            for sec in cited_policy_sections:
                if sec not in candidate:
                    return LLMWordingResult(
                        rewritten_text=draft_text,
                        tokens_in=tin,
                        tokens_out=tout,
                        latency_ms=lat,
                        used_llm=True,
                        rejected_reason=f"LLM wording dropped policy section {sec}",
                    )
            return LLMWordingResult(
                rewritten_text=candidate,
                tokens_in=tin,
                tokens_out=tout,
                latency_ms=lat,
                used_llm=True,
            )
        except Exception as exc:
            return LLMWordingResult(
                rewritten_text=draft_text,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                used_llm=False,
                rejected_reason=f"LLM generation error: {exc}",
            )
