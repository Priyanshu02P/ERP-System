from typing import Optional


class ServiceError(Exception):
    """Base class for all business-rule errors raised by the service layer."""

    def __init__(self, message: str, code: Optional[str] = None):
        self.message = message
        self.code = code
        super().__init__(message)


class NotFoundError(ServiceError):
    """Raised when a requested entity does not exist."""


class ConflictError(ServiceError):
    """Raised when an operation would violate a uniqueness or state constraint."""


class ValidationError(ServiceError):
    """Raised when input fails a business rule (distinct from Pydantic schema validation)."""


class ReferencedEntityError(ServiceError):
    """Raised when deletion is blocked because other records still reference this entity."""


class AuthenticationError(ServiceError):
    """Raised when authentication is missing, invalid, expired, or revoked (HTTP 401)."""

    def __init__(self, message: str = "Not authenticated", code: str = "unauthenticated"):
        super().__init__(message, code=code)


class PermissionDeniedError(ServiceError):
    """Raised when a principal lacks permission or fails CSRF/SoD/password-change checks (HTTP 403)."""

    def __init__(self, message: str = "Forbidden", code: str = "forbidden"):
        super().__init__(message, code=code)


class SandboxExpiredError(ServiceError):
    """Raised when a Visitor's sandbox has expired or been dropped (HTTP 410)."""

    def __init__(self, message: str = "Sandbox has expired", code: str = "sandbox_expired"):
        super().__init__(message, code=code)


class RateLimitError(ServiceError):
    """Raised when an IP or Visitor exceeds rate limits (HTTP 429)."""

    def __init__(
        self,
        message: str = "Too many requests",
        retry_after: int = 60,
        code: str = "rate_limited",
    ):
        self.retry_after = retry_after
        super().__init__(message, code=code)


class SandboxUnavailableError(ServiceError):
    """Raised when sandbox creation fails or concurrent cap is reached (HTTP 503)."""

    def __init__(self, message: str = "Sandbox is temporarily unavailable", code: str = "sandbox_unavailable"):
        super().__init__(message, code=code)
