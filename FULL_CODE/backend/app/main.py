"""RealityCheck 2.0 — Minimal Read-Only FastAPI Foundation (Phase 1).

Exposes validated, read-only endpoints backed by the authoritative SQLite database.
Business logic resides in app.repositories and app.services so the upcoming Phase 2/3
engine and batch evaluator remain completely independent of HTTP transport.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Path as ApiPath, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.admin.auth import AdminAuthManager
from app.admin.router import build_admin_router
from app.admin.sandbox_manager import SandboxCatalogueManager
from app.admin.schemas import CatalogueMode, CatalogueModeStatusResponse
from app.core.config import FULL_CODE_DIR, MAX_REQUEST_BODY_BYTES, Settings, get_settings
from app.core.exceptions import InvalidFilterError, RealityCheckError, ResourceNotFoundError
from app.feedback import FeedbackRepository, build_feedback_router
from app.intelligence import IntelligenceService, get_cached_intelligence_service
from app.intelligence.contracts import (
    IntelligenceAnalyzeResponse,
    IntelligenceParseRequest,
    IntelligenceStatusResponse,
    QueryPlan,
)
from app.repositories.metadata_repository import MetadataRepository
from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import (
    AttributeFilter,
    ProductRepository,
    SortDirection,
    SortField,
)
from app.retrieval import RetrievalService, get_cached_retrieval_service
from app.retrieval.contracts import (
    PolicyRetrievalQuery,
    PolicyRetrievalResult,
    RetrievalQuery,
    RetrievalResult,
    RetrievalStatusResponse,
)
from app.schemas.api import (
    CategoriesResponse,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    PaginatedProductsResponse,
    PaginationMeta,
    PolicyListResponse,
    ProductOut,
    ReadyResponse,
)
from app.schemas.catalogue import StockStatus
from app.schemas.policy import PolicySection
from app.schemas.submission import FinalAction, StatedFact, StatedPrice, SubmissionRecord
from app.llm.contracts import LLMStatusResponse
from app.response.response_builder import ComposedDraftResponse
from app.retrieval.contracts import ProductConstraints
from app.verification.contracts import VerificationDiagnostics, VerificationStatus
from pydantic import BaseModel, ConfigDict, Field
from app.services.evaluation_reports import EvaluationReportService
from app.services.shopping_assistant import (
    AssistantTurnResult,
    ChatTurnRequest,
    ConversationCreateRequest,
    ConversationCreateResponse,
    ConversationDeleteResponse,
    ConversationMessagesResponse,
    DecisionStatusResponse,
    ShoppingAssistantService,
    get_cached_shopping_assistant_service,
)
from app.conversation.contracts import ConversationState


logger = logging.getLogger("realitycheck.api")

_SENSITIVE_DETAIL_KEYS: frozenset[str] = frozenset({"db_path", "path", "error", "traceback"})


def _sanitize_error_details(details: dict[str, Any]) -> dict[str, Any]:
    """Strip internal filesystem paths and raw driver error strings before HTTP serialization."""
    return {k: v for k, v in details.items() if k not in _SENSITIVE_DETAIL_KEYS}


def _parse_typed_query_scalar(raw_val: str) -> Any:
    """Safely parse a query string scalar into bool, int, float, or exact string without eval."""
    stripped = raw_val.strip()
    low = stripped.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if stripped.lstrip("-").isdigit():
        return int(stripped)
    try:
        if "." in stripped:
            return float(stripped)
    except ValueError:
        pass
    return stripped


def get_app_settings(request: Request) -> Settings:
    """Resolve active Settings attached to the FastAPI instance."""
    return request.app.state.settings


def resolve_catalogue_mode(
    request: Request,
    catalogue_mode: Annotated[CatalogueMode | None, Query(alias="catalogue_mode")] = None,
    x_catalogue_mode: Annotated[str | None, Header(alias="X-RealityCheck-Catalogue-Mode", max_length=16)] = None,
    x_simple_mode: Annotated[str | None, Header(alias="X-Catalogue-Mode", max_length=16)] = None,
) -> CatalogueMode:
    raw = (catalogue_mode or x_catalogue_mode or x_simple_mode or "official").strip().lower()
    if raw not in ("official", "sandbox"):
        raise InvalidFilterError(
            f"Unsupported catalogue_mode {raw!r}; expected 'official' or 'sandbox'.",
            details={"catalogue_mode": raw},
        )
    if raw == "sandbox":
        request.app.state.sandbox_manager.ensure_initialized()
    return raw  # type: ignore[return-value]


def ensure_retrieval_index_ready(
    request: Request,
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> CatalogueMode:
    if mode == "sandbox":
        mgr = request.app.state.sandbox_manager
        with mgr._lock:
            mgr.synchronizer.assert_ready()
    return mode


def get_product_repository(
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> ProductRepository:
    return ProductRepository(cfg.sandbox_db_path if mode == "sandbox" else cfg.db_path)


def get_policy_repository(
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> PolicyRepository:
    return PolicyRepository(cfg.sandbox_db_path if mode == "sandbox" else cfg.db_path)


def get_metadata_repository(
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> MetadataRepository:
    return MetadataRepository(cfg.sandbox_db_path if mode == "sandbox" else cfg.db_path)


def get_retrieval_service(
    request: Request,
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> RetrievalService:
    if mode == "sandbox":
        with request.app.state.sandbox_manager._lock:
            return get_cached_retrieval_service(
                db_path=cfg.sandbox_db_path,
                indexes_dir=cfg.sandbox_indexes_dir,
                models_dir=cfg.models_dir,
                embedding_model_name=cfg.embedding_model_name,
            )
    return get_cached_retrieval_service(
        db_path=cfg.db_path,
        indexes_dir=cfg.indexes_dir,
        models_dir=cfg.models_dir,
        embedding_model_name=cfg.embedding_model_name,
    )


def get_intelligence_service(
    request: Request,
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> IntelligenceService:
    if mode == "sandbox":
        with request.app.state.sandbox_manager._lock:
            return get_cached_intelligence_service(
                db_path=cfg.sandbox_db_path,
                indexes_dir=cfg.sandbox_indexes_dir,
                models_dir=cfg.models_dir,
                embedding_model_name=cfg.embedding_model_name,
            )
    return get_cached_intelligence_service(
        db_path=cfg.db_path,
        indexes_dir=cfg.indexes_dir,
        models_dir=cfg.models_dir,
        embedding_model_name=cfg.embedding_model_name,
    )


def get_shopping_assistant_service(
    request: Request,
    cfg: Annotated[Settings, Depends(get_app_settings)],
    mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
) -> ShoppingAssistantService:
    if mode == "sandbox":
        with request.app.state.sandbox_manager._lock:
            return get_cached_shopping_assistant_service(
                db_path=cfg.sandbox_db_path,
                conversations_db_path=cfg.sandbox_conversations_db_path,
                indexes_dir=cfg.sandbox_indexes_dir,
                models_dir=cfg.models_dir,
                embedding_model_name=cfg.embedding_model_name,
                enable_optional_llm=cfg.enable_optional_llm,
            )
    return get_cached_shopping_assistant_service(
        db_path=cfg.db_path,
        conversations_db_path=cfg.conversations_db_path,
        indexes_dir=cfg.indexes_dir,
        models_dir=cfg.models_dir,
        embedding_model_name=cfg.embedding_model_name,
        enable_optional_llm=cfg.enable_optional_llm,
    )


class FactGateVerifyRequest(BaseModel):
    """Diagnostic request payload for POST /api/v1/verification/verify (Evidence Inspector / EvalLab)."""

    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(default="Q-VERIFY", min_length=1, max_length=128)
    action: FinalAction
    answer_text: str = Field(default="", max_length=20_000)
    cited_product_ids: list[str] = Field(default_factory=list, max_length=50)
    cited_policy_sections: list[str] = Field(default_factory=list, max_length=30)
    stated_prices: list[StatedPrice] = Field(default_factory=list, max_length=50)
    stated_facts: list[StatedFact] = Field(default_factory=list, max_length=100)
    conversation_queries: list[str] = Field(default_factory=list, max_length=50)
    hard_constraints: ProductConstraints | None = None


class FactGateVerifyResponse(BaseModel):
    """Diagnostic verification result returned by POST /api/v1/verification/verify."""

    model_config = ConfigDict(extra="forbid")

    record: SubmissionRecord
    diagnostics: VerificationDiagnostics


class VerificationStatusResponse(BaseModel):
    """Diagnostic status returned by GET /api/v1/verification/status."""

    model_config = ConfigDict(extra="forbid")

    ready: bool
    factgate_version: str
    valid_product_count: int
    valid_policy_section_count: int
    supported_statuses: list[str]
    price_guard_active: bool
    policy_verifier_active: bool
    constraint_verifier_active: bool


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create a FastAPI application instance with structured error handlers and DI-friendly settings."""
    active_settings = settings_override or get_settings()

    app = FastAPI(
        title=f"{active_settings.app_name} API",
        version=active_settings.app_version,
        description=(
            "Phase 1 read-only catalogue and store policy foundation for Saffron Retail Group "
            f"({active_settings.team_name} — ZENITH'26 RT-03 / R3)."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.settings = active_settings
    app.state.feedback_repo = FeedbackRepository(active_settings.feedback_db_path)
    app.state.admin_auth = AdminAuthManager(active_settings)
    app.state.sandbox_manager = SandboxCatalogueManager(active_settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-Session-Token",
            "X-Catalogue-Mode",
            "X-RealityCheck-Catalogue-Mode",
            "X-Admin-CSRF",
            "Authorization",
        ],
    )

    @app.middleware("http")
    async def _security_headers_and_size_guard(request: Request, call_next: Any) -> Any:
        raw_cl = request.headers.get("content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl) > MAX_REQUEST_BODY_BYTES:
                    payload = ErrorResponse(
                        error=ErrorDetail(
                            code="PAYLOAD_TOO_LARGE",
                            message=f"Request body exceeds maximum allowed size ({MAX_REQUEST_BODY_BYTES} bytes).",
                            details={"max_bytes": MAX_REQUEST_BODY_BYTES},
                        )
                    )
                    return JSONResponse(status_code=413, content=payload.model_dump(mode="json"))
            except ValueError:
                pass
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.exception_handler(RealityCheckError)
    async def _handle_domain_error(_request: Request, exc: RealityCheckError) -> JSONResponse:
        if exc.http_status >= 500:
            logger.warning("Domain infrastructure error %s: %s (%s)", exc.code, exc.message, exc.details)
        safe_message = (
            "Authoritative catalogue database is unavailable or uninitialized."
            if exc.code == "DATABASE_NOT_READY"
            else exc.message
        )
        payload = ErrorResponse(
            error=ErrorDetail(
                code=exc.code,
                message=safe_message,
                details=_sanitize_error_details(exc.details),
            )
        )
        return JSONResponse(status_code=exc.http_status, content=payload.model_dump(mode="json"))

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": err.get("msg", "Invalid input"),
                "type": err.get("type", "validation_error"),
            }
            for err in exc.errors()
        ]
        payload = ErrorResponse(
            error=ErrorDetail(
                code="REQUEST_VALIDATION_ERROR",
                message="Request parameter validation failed.",
                details={"errors": sanitized_errors},
            )
        )
        return JSONResponse(status_code=422, content=payload.model_dump(mode="json"))

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error during %s %s: %s", request.method, request.url.path, type(exc).__name__)
        payload = ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
                details={},
            )
        )
        return JSONResponse(status_code=500, content=payload.model_dump(mode="json"))

    prefix = active_settings.api_prefix.rstrip("/")
    app.include_router(build_feedback_router(), prefix=prefix)
    app.include_router(build_admin_router(), prefix=prefix)

    @app.get(
        f"{prefix}/mode",
        response_model=CatalogueModeStatusResponse,
        tags=["System"],
    )
    def get_catalogue_mode_status(
        request: Request,
        catalogue_mode: Annotated[CatalogueMode | None, Query(alias="catalogue_mode")] = None,
        x_catalogue_mode: Annotated[str | None, Header(alias="X-RealityCheck-Catalogue-Mode", max_length=16)] = None,
        x_simple_mode: Annotated[str | None, Header(alias="X-Catalogue-Mode", max_length=16)] = None,
    ) -> CatalogueModeStatusResponse:
        raw = (catalogue_mode or x_catalogue_mode or x_simple_mode or "official").strip().lower()
        mode: CatalogueMode = "sandbox" if raw == "sandbox" else "official"
        return request.app.state.sandbox_manager.get_mode_status(mode)

    @app.get(
        f"{prefix}/health",
        response_model=HealthResponse,
        tags=["System"],
    )
    def get_health(cfg: Annotated[Settings, Depends(get_app_settings)]) -> HealthResponse:
        return HealthResponse(
            status="ok",
            app_name=cfg.app_name,
            team_name=cfg.team_name,
            version=cfg.app_version,
            phase="phase-1-foundation",
        )

    @app.get(
        f"{prefix}/ready",
        response_model=ReadyResponse,
        tags=["System"],
    )
    def get_ready(meta_repo: Annotated[MetadataRepository, Depends(get_metadata_repository)]) -> ReadyResponse:
        return meta_repo.get_readiness()

    @app.get(
        f"{prefix}/products",
        response_model=PaginatedProductsResponse,
        tags=["Catalogue"],
    )
    def list_products(
        cfg: Annotated[Settings, Depends(get_app_settings)],
        repo: Annotated[ProductRepository, Depends(get_product_repository)],
        limit: Annotated[int | None, Query(ge=1, description="Maximum items per page")] = None,
        offset: Annotated[int, Query(ge=0, description="Zero-based item offset")] = 0,
        category: Annotated[str | None, Query(max_length=120)] = None,
        sub_category: Annotated[str | None, Query(max_length=120)] = None,
        brand: Annotated[str | None, Query(max_length=120)] = None,
        product_line: Annotated[str | None, Query(max_length=120)] = None,
        exact_title: Annotated[str | None, Query(max_length=300)] = None,
        min_price: Annotated[int | None, Query(ge=0)] = None,
        max_price: Annotated[int | None, Query(ge=0)] = None,
        min_price_inclusive: Annotated[bool, Query()] = True,
        max_price_inclusive: Annotated[bool, Query()] = True,
        stock_status: Annotated[StockStatus | None, Query()] = None,
        orderable_only: Annotated[bool, Query()] = False,
        min_rating: Annotated[float | None, Query(ge=0.0, le=5.0)] = None,
        max_rating: Annotated[float | None, Query(ge=0.0, le=5.0)] = None,
        colour: Annotated[str | None, Query(max_length=80)] = None,
        material: Annotated[str | None, Query(max_length=80)] = None,
        gender: Annotated[str | None, Query(max_length=40)] = None,
        size: Annotated[str | None, Query(max_length=40)] = None,
        attr_key: Annotated[str | None, Query(max_length=80)] = None,
        attr_value: Annotated[str | None, Query(max_length=120)] = None,
        sort_by: Annotated[SortField, Query()] = "product_id",
        sort_dir: Annotated[SortDirection, Query()] = "asc",
    ) -> PaginatedProductsResponse:
        effective_limit = cfg.default_page_size if limit is None else limit
        if effective_limit > cfg.max_page_size:
            raise InvalidFilterError(
                f"limit ({effective_limit}) exceeds max_page_size ({cfg.max_page_size}).",
                details={"limit": effective_limit, "max_page_size": cfg.max_page_size},
            )

        if (attr_key is None) != (attr_value is None):
            raise InvalidFilterError(
                "Both attr_key and attr_value must be supplied together when filtering by custom attribute.",
                details={"attr_key": attr_key, "attr_value": attr_value},
            )

        attr_filters: list[AttributeFilter] = []
        if colour is not None:
            attr_filters.append(AttributeFilter(key="colour", op="eq", value=colour))
        if material is not None:
            attr_filters.append(AttributeFilter(key="material", op="eq", value=material))
        if gender is not None:
            attr_filters.append(AttributeFilter(key="gender", op="eq", value=gender))
        if size is not None:
            attr_filters.append(AttributeFilter(key="sizes", op="contains", value=size))
        if attr_key is not None and attr_value is not None:
            attr_filters.append(
                AttributeFilter(key=attr_key, op="eq", value=_parse_typed_query_scalar(attr_value))
            )

        items, total = repo.list_products(
            limit=effective_limit,
            offset=offset,
            sort_by=sort_by,
            sort_dir=sort_dir,
            category=category,
            sub_category=sub_category,
            brand=brand,
            product_line=product_line,
            exact_title=exact_title,
            min_price=min_price,
            max_price=max_price,
            min_price_inclusive=min_price_inclusive,
            max_price_inclusive=max_price_inclusive,
            stock_status=stock_status,
            orderable_only=orderable_only,
            min_rating=min_rating,
            max_rating=max_rating,
            attribute_filters=attr_filters or None,
        )

        return PaginatedProductsResponse(
            items=items,
            pagination=PaginationMeta(
                total=total,
                limit=effective_limit,
                offset=offset,
                has_more=(offset + len(items)) < total,
            ),
        )

    @app.get(
        f"{prefix}/products/{{product_id}}",
        response_model=ProductOut,
        tags=["Catalogue"],
    )
    def get_product(
        product_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        request: Request,
        mode: Annotated[CatalogueMode, Depends(resolve_catalogue_mode)],
        repo: Annotated[ProductRepository, Depends(get_product_repository)],
    ) -> ProductOut:
        prod = repo.get_by_id(product_id)
        if prod is not None:
            return prod
        if mode == "sandbox":
            tomb = request.app.state.sandbox_manager.get_tombstone(product_id)
            if tomb is not None:
                prev = tomb["previous_value"]
                raise RealityCheckError(
                    f"Product {product_id!r} was removed from the sandbox catalogue at revision {tomb['deleted_revision']}.",
                    code="PRODUCT_ARCHIVED",
                    http_status=404,
                    details={
                        "product_id": product_id,
                        "archived": True,
                        "deleted_at_utc": tomb["deleted_at_utc"],
                        "deleted_revision": tomb["deleted_revision"],
                        "previous_title": prev.get("title"),
                        "previous_brand": prev.get("brand"),
                        "previous_price_inr": prev.get("price_inr"),
                    },
                )
        raise ResourceNotFoundError(
            f"Product {product_id!r} not found in catalogue.",
            details={"product_id": product_id},
        )

    @app.get(
        f"{prefix}/categories",
        response_model=CategoriesResponse,
        tags=["Catalogue"],
    )
    def get_categories(
        repo: Annotated[ProductRepository, Depends(get_product_repository)],
    ) -> CategoriesResponse:
        return repo.list_categories()

    @app.get(
        f"{prefix}/policies",
        response_model=PolicyListResponse,
        tags=["Policies"],
    )
    def list_policies(
        policy_repo: Annotated[PolicyRepository, Depends(get_policy_repository)],
        parent_only: Annotated[bool, Query()] = False,
        subsections_only: Annotated[bool, Query()] = False,
        parent_section_id: Annotated[str | None, Query(max_length=16)] = None,
    ) -> PolicyListResponse:
        if parent_only and subsections_only:
            raise InvalidFilterError("parent_only and subsections_only cannot both be true.")
        sections = policy_repo.list_sections(
            parent_only=parent_only,
            subsections_only=subsections_only,
            parent_section_id=parent_section_id,
        )
        parent_cnt = sum(1 for s in sections if s.is_parent)
        sub_cnt = sum(1 for s in sections if not s.is_parent)
        policy_ver = sections[0].policy_version if sections else None
        return PolicyListResponse(
            policy_version=policy_ver,
            total_sections=len(sections),
            parent_section_count=parent_cnt,
            subsection_count=sub_cnt,
            sections=sections,
        )

    @app.get(
        f"{prefix}/policies/{{section_id}}",
        response_model=PolicySection,
        tags=["Policies"],
    )
    def get_policy_section(
        section_id: Annotated[str, ApiPath(min_length=1, max_length=32)],
        policy_repo: Annotated[PolicyRepository, Depends(get_policy_repository)],
    ) -> PolicySection:
        return policy_repo.get_section_or_raise(section_id)

    @app.get(
        f"{prefix}/retrieval/status",
        response_model=RetrievalStatusResponse,
        tags=["Retrieval"],
    )
    def get_retrieval_status(
        retrieval_svc: Annotated[RetrievalService, Depends(get_retrieval_service)],
    ) -> RetrievalStatusResponse:
        return retrieval_svc.status()

    @app.post(
        f"{prefix}/retrieval/products",
        response_model=RetrievalResult,
        tags=["Retrieval"],
    )
    def search_products(
        payload: RetrievalQuery,
        _sync_ok: Annotated[CatalogueMode, Depends(ensure_retrieval_index_ready)],
        retrieval_svc: Annotated[RetrievalService, Depends(get_retrieval_service)],
    ) -> RetrievalResult:
        return retrieval_svc.retrieve_products(payload)

    @app.post(
        f"{prefix}/retrieval/policies",
        response_model=PolicyRetrievalResult,
        tags=["Retrieval"],
    )
    def search_policies(
        payload: PolicyRetrievalQuery,
        _sync_ok: Annotated[CatalogueMode, Depends(ensure_retrieval_index_ready)],
        retrieval_svc: Annotated[RetrievalService, Depends(get_retrieval_service)],
    ) -> PolicyRetrievalResult:
        return retrieval_svc.retrieve_policies(payload)

    @app.get(
        f"{prefix}/intelligence/status",
        response_model=IntelligenceStatusResponse,
        tags=["Intelligence"],
    )
    def get_intelligence_status(
        intel_svc: Annotated[IntelligenceService, Depends(get_intelligence_service)],
    ) -> IntelligenceStatusResponse:
        return intel_svc.status()

    @app.post(
        f"{prefix}/intelligence/parse",
        response_model=QueryPlan,
        tags=["Intelligence"],
    )
    def parse_query_plan(
        payload: IntelligenceParseRequest,
        intel_svc: Annotated[IntelligenceService, Depends(get_intelligence_service)],
    ) -> QueryPlan:
        return intel_svc.parse(payload.query, previous_state=payload.previous_state)

    @app.post(
        f"{prefix}/intelligence/analyze",
        response_model=IntelligenceAnalyzeResponse,
        tags=["Intelligence"],
    )
    def analyze_query_plan(
        payload: IntelligenceParseRequest,
        intel_svc: Annotated[IntelligenceService, Depends(get_intelligence_service)],
    ) -> IntelligenceAnalyzeResponse:
        return intel_svc.analyze(payload)

    @app.get(
        f"{prefix}/decision/status",
        response_model=DecisionStatusResponse,
        tags=["Chat & Decision Engine"],
    )
    def get_decision_status(
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
    ) -> DecisionStatusResponse:
        return assistant_svc.status()

    @app.post(
        f"{prefix}/conversations",
        response_model=ConversationCreateResponse,
        status_code=201,
        tags=["Chat & Decision Engine"],
    )
    def create_conversation_session(
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
        payload: Annotated[ConversationCreateRequest | None, Body()] = None,
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
    ) -> ConversationCreateResponse:
        cid = payload.conversation_id if payload is not None else None
        return assistant_svc.create_conversation(conversation_id=cid, session_token=x_session_token)

    @app.get(
        f"{prefix}/conversations/{{conversation_id}}",
        response_model=ConversationState,
        tags=["Chat & Decision Engine"],
    )
    def get_conversation_session(
        conversation_id: Annotated[str, ApiPath(min_length=1, max_length=128)],
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
    ) -> ConversationState:
        return assistant_svc.get_conversation(conversation_id, session_token=x_session_token)

    @app.get(
        f"{prefix}/conversations/{{conversation_id}}/messages",
        response_model=ConversationMessagesResponse,
        tags=["Chat & Decision Engine"],
    )
    def get_conversation_messages(
        conversation_id: Annotated[str, ApiPath(min_length=1, max_length=128)],
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
    ) -> ConversationMessagesResponse:
        return assistant_svc.list_conversation_messages(conversation_id, session_token=x_session_token)

    @app.delete(
        f"{prefix}/conversations/{{conversation_id}}",
        response_model=ConversationDeleteResponse,
        tags=["Chat & Decision Engine"],
    )
    def delete_conversation_session(
        conversation_id: Annotated[str, ApiPath(min_length=1, max_length=128)],
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
    ) -> ConversationDeleteResponse:
        return assistant_svc.delete_conversation(conversation_id, session_token=x_session_token)

    @app.post(
        f"{prefix}/chat",
        response_model=AssistantTurnResult,
        tags=["Chat & Decision Engine"],
    )
    def post_chat_turn(
        payload: ChatTurnRequest,
        _sync_ok: Annotated[CatalogueMode, Depends(ensure_retrieval_index_ready)],
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
    ) -> AssistantTurnResult:
        return assistant_svc.handle_turn(
            user_query=payload.query,
            conversation_id=payload.conversation_id,
            turn=payload.turn,
            question_id=payload.question_id,
            session_token=x_session_token,
            enforce_session_token_on_create=True,
            retrieval_mode=payload.retrieval_mode,
            use_optional_llm=payload.use_optional_llm,
        )

    @app.get(
        f"{prefix}/verification/status",
        response_model=VerificationStatusResponse,
        tags=["Verification & Diagnostics"],
    )
    def get_verification_status(
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
    ) -> VerificationStatusResponse:
        fg = assistant_svc.fact_gate
        return VerificationStatusResponse(
            ready=True,
            factgate_version="realitycheck-2.1-factgate-v2",
            valid_product_count=len(fg.valid_product_ids),
            valid_policy_section_count=len(fg.valid_policy_sections),
            supported_statuses=[s.value for s in VerificationStatus],
            price_guard_active=True,
            policy_verifier_active=True,
            constraint_verifier_active=True,
        )

    @app.post(
        f"{prefix}/verification/verify",
        response_model=FactGateVerifyResponse,
        tags=["Verification & Diagnostics"],
    )
    def verify_draft_response(
        payload: FactGateVerifyRequest,
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
    ) -> FactGateVerifyResponse:
        fg = assistant_svc.fact_gate
        draft = ComposedDraftResponse(
            action=payload.action,
            answer_text=payload.answer_text,
            cited_product_ids=payload.cited_product_ids,
            cited_policy_sections=payload.cited_policy_sections,
            stated_prices=payload.stated_prices,
            stated_facts=payload.stated_facts,
        )
        # Derive QueryPlan from conversation_queries so FactGate Lab applies full relevance verification parity
        queries = [q.strip() for q in (payload.conversation_queries or []) if q and q.strip()]
        derived_plan = assistant_svc._intel_svc.planner.plan(queries[-1]) if queries else None
        record, diag = fg.verify_and_serialize(
            question_id=payload.question_id,
            draft=draft,
            conversation_queries=queries,
            latency_ms=0.0,
            plan=derived_plan,
            hard_constraints=payload.hard_constraints,
        )
        return FactGateVerifyResponse(record=record, diagnostics=diag)

    @app.get(
        f"{prefix}/llm/status",
        response_model=LLMStatusResponse,
        tags=["Verification & Diagnostics"],
    )
    def get_llm_status(
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
    ) -> LLMStatusResponse:
        return assistant_svc.llm_status()

    @app.post(
        f"{prefix}/warmup",
        tags=["Verification & Diagnostics"],
    )
    def warmup_assistant(
        assistant_svc: Annotated[ShoppingAssistantService, Depends(get_shopping_assistant_service)],
    ) -> dict[str, float]:
        return assistant_svc.warmup()

    @app.get(
        f"{prefix}/evaluation/summary",
        tags=["EvalLab"],
    )
    def get_evaluation_summary(
        cfg: Annotated[Settings, Depends(get_app_settings)],
    ) -> dict[str, Any]:
        return EvaluationReportService(cfg.reports_dir).get_summary()

    @app.get(
        f"{prefix}/evaluation/runs",
        tags=["EvalLab"],
    )
    def list_evaluation_runs(
        cfg: Annotated[Settings, Depends(get_app_settings)],
    ) -> dict[str, Any]:
        return EvaluationReportService(cfg.reports_dir).list_runs()

    @app.get(
        f"{prefix}/evaluation/runs/{{run_id}}",
        tags=["EvalLab"],
    )
    def get_evaluation_run(
        run_id: Annotated[str, ApiPath(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9\-_]+$")],
        cfg: Annotated[Settings, Depends(get_app_settings)],
    ) -> dict[str, Any]:
        return EvaluationReportService(cfg.reports_dir).get_run(run_id)

    @app.get(
        f"{prefix}/evaluation/comparison",
        tags=["EvalLab"],
    )
    def get_evaluation_comparison(
        cfg: Annotated[Settings, Depends(get_app_settings)],
    ) -> dict[str, Any]:
        return EvaluationReportService(cfg.reports_dir).get_comparison()

    @app.get(
        f"{prefix}/evaluation/failures",
        tags=["EvalLab"],
    )
    def get_evaluation_failures(
        cfg: Annotated[Settings, Depends(get_app_settings)],
    ) -> dict[str, Any]:
        return EvaluationReportService(cfg.reports_dir).get_failures()

    # Same-origin production React bundle serving (when FULL_CODE/frontend/dist is built)
    dist_dir = FULL_CODE_DIR / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def serve_root() -> FileResponse:
            return FileResponse(str(dist_dir / "index.html"))

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API route not found")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
