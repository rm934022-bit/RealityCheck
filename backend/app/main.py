from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes import ensure_runtime_initialized, get_pipeline, router
from backend.app.core.config import ROOT_DIR, get_settings, is_vercel_runtime
from backend.app.db.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_runtime_initialized()
    try:
        get_pipeline().retriever.ensure_indexes_loaded()
    except Exception:
        pass
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    init_db(settings.resolve_path(settings.sqlite_db_path))

    app = FastAPI(
        title="RealityCheck — Evidence-Grounded AI Shopping Assistant",
        description="ZENITH'26 RT-03 Backend API: Hybrid SQLite + FAISS retrieval with deterministic fact verification.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    dist_dir = ROOT_DIR / "frontend" / "dist"
    if not is_vercel_runtime() and dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        products_dir = dist_dir / "products"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        if products_dir.exists():
            app.mount("/products", StaticFiles(directory=str(products_dir)), name="products")

        @app.get("/", include_in_schema=False)
        @app.get("/catalogue", include_in_schema=False)
        @app.get("/assistant", include_in_schema=False)
        @app.get("/evaluation", include_in_schema=False)
        def serve_spa() -> FileResponse:
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
