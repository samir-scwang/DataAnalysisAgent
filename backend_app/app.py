from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .auth.exceptions import AuthAPIError
from .db import close_database
from .errors import AppError, new_request_id
from .routers.auth import router as auth_router
from .routers.chat import router as chat_router
from .routers.export import router as export_router
from .routers.sessions import router as sessions_router
from .routers.workspaces import router as workspaces_router
from .routers.workspace import router as workspace_router
from .services.auth_rate_limit import close_auth_rate_limit_redis
from .services.docker_executor import ensure_execution_backend_ready, shutdown_execution_backend
from .services.session_store import close_redis
from .settings import settings, validate_runtime_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_settings(settings)
    ensure_execution_backend_ready()
    try:
        yield
    finally:
        await close_auth_rate_limit_redis()
        await close_database()
        await close_redis()
        shutdown_execution_backend()


def create_app() -> FastAPI:
    app = FastAPI(lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("x-request-id") or new_request_id()
        request.state.request_id = rid
        response = await call_next(request)
        response.headers.setdefault("x-request-id", rid)
        return response

    @app.middleware("http")
    async def legacy_api_deprecation_middleware(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/workspace/") or path == "/sessions" or path.startswith("/sessions/"):
            response.headers["Deprecation"] = "true"
            response.headers["X-API-Migration"] = (
                "Prefer /v1/workspaces and nested routes for authenticated workspace flows"
            )
        return response

    @app.exception_handler(AuthAPIError)
    async def auth_api_error_handler(_: Request, exc: AuthAPIError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=exc.headers,
        )

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        rid = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.to_payload(request_id=rid),
            headers={"x-request-id": rid} if rid else None,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", None)
        payload = {
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "服务内部错误。",
                "request_id": rid,
            }
        }
        return JSONResponse(
            status_code=500,
            content=payload,
            headers={"x-request-id": rid} if rid else None,
        )

    app.include_router(workspace_router)
    app.include_router(sessions_router)
    app.include_router(workspaces_router)
    app.include_router(chat_router)
    app.include_router(export_router)
    app.include_router(auth_router)
    return app


app = create_app()
