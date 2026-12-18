"""Authenticated FastAPI Admin Router for Sandbox Catalogue, Inventory, Sync & Audit."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path as ApiPath, Query, Request, Response

from app.admin.auth import AdminAuthManager
from app.admin.sandbox_manager import SandboxCatalogueManager
from app.admin.schemas import (
    AdminAuditListResponse,
    AdminBulkStockUpdateRequest,
    AdminDashboardStatsResponse,
    AdminLoginRequest,
    AdminProductCreateRequest,
    AdminProductMutationResponse,
    AdminProductUpdateRequest,
    AdminSchemaResponse,
    AdminSessionResponse,
    AdminStockUpdateRequest,
    SandboxResetRequest,
    SandboxResetResponse,
    SandboxSyncStatus,
)
from app.core.config import Settings
from app.core.exceptions import InvalidFilterError
from app.feedback.repository import FeedbackRepository
from app.feedback.schemas import (
    FeedbackAuditEntry,
    FeedbackCategory,
    FeedbackListResponse,
    FeedbackRecord,
    FeedbackSentiment,
    FeedbackStatsSummary,
    FeedbackStatus,
    FeedbackStatusUpdateRequest,
)
from app.repositories.product_repository import SortDirection, SortField
from app.schemas.api import PaginatedProductsResponse, PaginationMeta, ProductOut
from app.schemas.catalogue import StockStatus


def get_admin_auth(request: Request) -> AdminAuthManager:
    return request.app.state.admin_auth


def get_sandbox_manager(request: Request) -> SandboxCatalogueManager:
    return request.app.state.sandbox_manager


def get_feedback_repo(request: Request) -> FeedbackRepository:
    return request.app.state.feedback_repo


def require_admin_user(
    request: Request,
    auth: Annotated[AdminAuthManager, Depends(get_admin_auth)],
) -> dict[str, Any]:
    return auth.require_session(request)


def build_admin_router() -> APIRouter:
    router = APIRouter(prefix="/admin", tags=["Admin Portal (Sandbox Only)"])

    @router.get("/auth/session", response_model=AdminSessionResponse)
    def get_admin_session(
        request: Request,
        auth: Annotated[AdminAuthManager, Depends(get_admin_auth)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminSessionResponse:
        info = auth.get_session_info(request)
        sbx_init = mgr.is_sandbox_initialized()
        st = mgr.synchronizer.get_status() if sbx_init else None
        return AdminSessionResponse(
            authenticated=bool(info["authenticated"]),
            configured=bool(info["configured"]),
            username=info["username"],
            expires_at_utc=info["expires_at_utc"],
            sandbox_initialized=sbx_init,
            sandbox_revision=st.revision if st else 0,
            sync_status=st.status if st else "uninitialized",
        )

    @router.post("/auth/login", response_model=AdminSessionResponse)
    def admin_login(
        payload: AdminLoginRequest,
        request: Request,
        response: Response,
        auth: Annotated[AdminAuthManager, Depends(get_admin_auth)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminSessionResponse:
        client_host = request.client.host if request.client else "unknown"
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").strip().lower() == "https"
        )
        res = auth.login(
            username=payload.username,
            password=payload.password,
            client_key=client_host,
            response=response,
            secure_cookie=is_https,
        )
        mgr.ensure_initialized()
        st = mgr.synchronizer.get_status()
        return AdminSessionResponse(
            authenticated=True,
            configured=True,
            username=res["username"],
            expires_at_utc=res["expires_at_utc"],
            session_token=res["session_token"],
            sandbox_initialized=True,
            sandbox_revision=st.revision,
            sync_status=st.status,
        )

    @router.post("/auth/logout", response_model=AdminSessionResponse)
    def admin_logout(
        request: Request,
        response: Response,
        auth: Annotated[AdminAuthManager, Depends(get_admin_auth)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminSessionResponse:
        res = auth.logout(request, response)
        sbx_init = mgr.is_sandbox_initialized()
        st = mgr.synchronizer.get_status() if sbx_init else None
        return AdminSessionResponse(
            authenticated=False,
            configured=bool(res["configured"]),
            username=None,
            expires_at_utc=None,
            sandbox_initialized=sbx_init,
            sandbox_revision=st.revision if st else 0,
            sync_status=st.status if st else "uninitialized",
        )

    @router.get("/dashboard", response_model=AdminDashboardStatsResponse)
    def get_dashboard_stats(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminDashboardStatsResponse:
        return mgr.get_dashboard_stats()

    @router.get("/schema/attributes", response_model=AdminSchemaResponse)
    def get_admin_schema(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminSchemaResponse:
        return mgr.get_schema_metadata()

    @router.get("/products", response_model=PaginatedProductsResponse)
    def list_admin_products(
        request: Request,
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
        limit: Annotated[int, Query(ge=1, le=200)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
        q: Annotated[str | None, Query(max_length=200)] = None,
        category: Annotated[str | None, Query(max_length=120)] = None,
        sub_category: Annotated[str | None, Query(max_length=120)] = None,
        brand: Annotated[str | None, Query(max_length=120)] = None,
        stock_status: Annotated[StockStatus | None, Query()] = None,
        sort_by: Annotated[SortField, Query()] = "product_id",
        sort_dir: Annotated[SortDirection, Query()] = "asc",
    ) -> PaginatedProductsResponse:
        cfg: Settings = request.app.state.settings
        if limit > cfg.max_page_size:
            raise InvalidFilterError(f"limit ({limit}) exceeds max_page_size ({cfg.max_page_size}).")
        items, total = mgr.list_sandbox_products(
            limit=limit,
            offset=offset,
            q=q,
            category=category,
            sub_category=sub_category,
            brand=brand,
            stock_status=stock_status,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        return PaginatedProductsResponse(
            items=items,
            pagination=PaginationMeta(
                total=total,
                limit=limit,
                offset=offset,
                has_more=(offset + len(items)) < total,
            ),
        )

    @router.get("/products/{product_id}", response_model=ProductOut)
    def get_admin_product(
        product_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> ProductOut:
        mgr.ensure_initialized()
        from app.repositories.product_repository import ProductRepository

        repo = ProductRepository(mgr._sandbox_db)
        return repo.get_by_id_or_raise(product_id)

    @router.post("/products", response_model=AdminProductMutationResponse, status_code=201)
    def create_admin_product(
        payload: AdminProductCreateRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.create_product(payload, admin_username=str(admin["username"]))

    @router.put("/products/{product_id}", response_model=AdminProductMutationResponse)
    def update_admin_product(
        product_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        payload: AdminProductUpdateRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.update_product(product_id, payload, admin_username=str(admin["username"]))

    @router.patch("/products/{product_id}/stock", response_model=AdminProductMutationResponse)
    def update_admin_product_stock(
        product_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        payload: AdminStockUpdateRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.update_stock(product_id, payload, admin_username=str(admin["username"]))

    @router.post("/inventory/bulk-stock", response_model=AdminProductMutationResponse)
    def bulk_update_admin_stock(
        payload: AdminBulkStockUpdateRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.bulk_update_stock(payload, admin_username=str(admin["username"]))

    @router.delete("/products/{product_id}", response_model=AdminProductMutationResponse)
    def delete_admin_product(
        product_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.delete_product(product_id, admin_username=str(admin["username"]))

    @router.get("/audit", response_model=AdminAuditListResponse)
    def list_audit_log(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
        limit: Annotated[int, Query(ge=1, le=200)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
        action: Annotated[str | None, Query(max_length=40)] = None,
        product_id: Annotated[str | None, Query(max_length=64)] = None,
        q: Annotated[str | None, Query(max_length=160)] = None,
    ) -> AdminAuditListResponse:
        return mgr.list_audit_entries(
            limit=limit,
            offset=offset,
            action=action,
            product_id=product_id,
            q=q,
        )

    @router.post("/audit/{audit_id}/restore", response_model=AdminProductMutationResponse)
    def restore_from_audit_entry(
        audit_id: Annotated[int, ApiPath(ge=1)],
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> AdminProductMutationResponse:
        return mgr.restore_from_audit(audit_id, admin_username=str(admin["username"]))

    @router.get("/index-status", response_model=SandboxSyncStatus)
    def get_sandbox_index_status(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> SandboxSyncStatus:
        mgr.ensure_initialized()
        return mgr.synchronizer.get_status()

    @router.post("/index-rebuild", response_model=SandboxSyncStatus)
    def rebuild_sandbox_indexes(
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> SandboxSyncStatus:
        return mgr.rebuild_indexes(admin_username=str(admin["username"]))

    @router.post("/sandbox/reset", response_model=SandboxResetResponse)
    def reset_sandbox_catalogue(
        payload: SandboxResetRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        mgr: Annotated[SandboxCatalogueManager, Depends(get_sandbox_manager)],
    ) -> SandboxResetResponse:
        return mgr.reset_sandbox(payload, admin_username=str(admin["username"]))

    @router.get("/feedback/summary", response_model=FeedbackStatsSummary)
    def get_feedback_summary(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        fb_repo: Annotated[FeedbackRepository, Depends(get_feedback_repo)],
    ) -> FeedbackStatsSummary:
        return fb_repo.get_summary()

    @router.get("/feedback", response_model=FeedbackListResponse)
    def list_customer_feedback(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        fb_repo: Annotated[FeedbackRepository, Depends(get_feedback_repo)],
        limit: Annotated[int, Query(ge=1, le=200)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
        status: Annotated[FeedbackStatus | None, Query()] = None,
        category: Annotated[FeedbackCategory | None, Query()] = None,
        sentiment: Annotated[FeedbackSentiment | None, Query()] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
    ) -> FeedbackListResponse:
        items, total = fb_repo.list_feedback(
            limit=limit,
            offset=offset,
            status=status,
            category=category,
            sentiment=sentiment,
            q=q,
        )
        return FeedbackListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items)) < total,
        )

    @router.get("/feedback/audit", response_model=list[FeedbackAuditEntry])
    def list_feedback_audit(
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        fb_repo: Annotated[FeedbackRepository, Depends(get_feedback_repo)],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[FeedbackAuditEntry]:
        items, _ = fb_repo.list_audit_entries(limit=limit, offset=offset)
        return items

    @router.get("/feedback/{feedback_id}", response_model=FeedbackRecord)
    def get_feedback_detail(
        feedback_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        _admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        fb_repo: Annotated[FeedbackRepository, Depends(get_feedback_repo)],
    ) -> FeedbackRecord:
        return fb_repo.get_by_id(feedback_id)

    @router.patch("/feedback/{feedback_id}", response_model=FeedbackRecord)
    def update_feedback_status(
        feedback_id: Annotated[str, ApiPath(min_length=1, max_length=64)],
        payload: FeedbackStatusUpdateRequest,
        admin: Annotated[dict[str, Any], Depends(require_admin_user)],
        fb_repo: Annotated[FeedbackRepository, Depends(get_feedback_repo)],
    ) -> FeedbackRecord:
        return fb_repo.update_status(
            feedback_id,
            payload,
            admin_username=str(admin["username"]),
        )

    return router
