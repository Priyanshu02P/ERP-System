from fastapi import Request
from fastapi.responses import JSONResponse

from app.shared.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ReferencedEntityError,
    SandboxExpiredError,
    SandboxUnavailableError,
    ValidationError,
)


def _body(message: str, code: str | None = None) -> dict[str, str]:
    payload = {"detail": message}
    if code:
        payload["code"] = code
    return payload


async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content=_body(exc.message, exc.code))


async def conflict_handler(request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content=_body(exc.message, exc.code))


async def validation_handler(request: Request, exc: ValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content=_body(exc.message, exc.code))


async def referenced_entity_handler(request: Request, exc: ReferencedEntityError) -> JSONResponse:
    return JSONResponse(status_code=409, content=_body(exc.message, exc.code))


async def authentication_handler(request: Request, exc: AuthenticationError) -> JSONResponse:
    return JSONResponse(status_code=401, content=_body(exc.message, exc.code))


async def permission_denied_handler(request: Request, exc: PermissionDeniedError) -> JSONResponse:
    return JSONResponse(status_code=403, content=_body(exc.message, exc.code))


async def sandbox_expired_handler(request: Request, exc: SandboxExpiredError) -> JSONResponse:
    return JSONResponse(status_code=410, content=_body(exc.message, exc.code))


async def rate_limit_handler(request: Request, exc: RateLimitError) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content=_body(exc.message, exc.code),
        headers={"Retry-After": str(exc.retry_after)},
    )


async def sandbox_unavailable_handler(request: Request, exc: SandboxUnavailableError) -> JSONResponse:
    return JSONResponse(status_code=503, content=_body(exc.message, exc.code))


def register_exception_handlers(app) -> None:
    app.add_exception_handler(NotFoundError, not_found_handler)
    app.add_exception_handler(ConflictError, conflict_handler)
    app.add_exception_handler(ValidationError, validation_handler)
    app.add_exception_handler(ReferencedEntityError, referenced_entity_handler)
    app.add_exception_handler(AuthenticationError, authentication_handler)
    app.add_exception_handler(PermissionDeniedError, permission_denied_handler)
    app.add_exception_handler(SandboxExpiredError, sandbox_expired_handler)
    app.add_exception_handler(RateLimitError, rate_limit_handler)
    app.add_exception_handler(SandboxUnavailableError, sandbox_unavailable_handler)
