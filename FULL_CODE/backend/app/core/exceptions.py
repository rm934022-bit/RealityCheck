"""Structured domain and API exceptions for RealityCheck 2.0."""

from __future__ import annotations

from typing import Any


class RealityCheckError(Exception):
    """Base structured exception for RealityCheck domain and infrastructure errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "REALITYCHECK_ERROR",
        http_status: int = 500,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.details = details or {}


class DatasetValidationError(RealityCheckError):
    """Raised when official dataset files fail structural or domain validation."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="DATASET_VALIDATION_ERROR",
            http_status=422,
            details=details,
        )


class ResourceNotFoundError(RealityCheckError):
    """Raised when a requested product or policy section does not exist."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="RESOURCE_NOT_FOUND",
            http_status=404,
            details=details,
        )


class InvalidFilterError(RealityCheckError):
    """Raised when query or repository filter arguments are invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="INVALID_FILTER",
            http_status=400,
            details=details,
        )


class DatabaseNotReadyError(RealityCheckError):
    """Raised when the local SQLite database has not been initialized or is incomplete."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="DATABASE_NOT_READY",
            http_status=503,
            details=details,
        )
