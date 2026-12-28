"""REST adapter over the shared operation table, plus the local console's static files.

Every route resolves the caller from a bearer token and then calls the same service method
the MCP tool calls. Query strings are parsed strictly: an unknown or repeated parameter is
a 400, not something to ignore.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .authz import AuthContext, authenticate_token
from .errors import InvalidRequest, NotFound, ServiceError, Unauthenticated
from .operations import OPERATIONS, Operation, execute
from .store import Store

WEB_DIR = Path(__file__).parent / "web"

SECURITY_HEADERS = {
    # The console loads nothing from anywhere else and may only talk to the origin that served it.
    "Content-Security-Policy": "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                               "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def caller(store: Store, request: Request) -> AuthContext:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    ctx = authenticate_token(store, token.strip(), client="rest") if scheme.lower() == "bearer" else None
    if ctx is None:
        raise Unauthenticated()
    return ctx


def query_arguments(request: Request) -> dict:
    pairs = request.query_params.multi_items()
    if len({name for name, _ in pairs}) != len(pairs):
        raise InvalidRequest("A parameter was given more than once.")
    return dict(pairs)


def _error(error: ServiceError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
    return JSONResponse(error.body(), status_code=error.status, headers=headers)


def create_app(store: Store, service) -> FastAPI:
    app = FastAPI(title="Agent lifecycle prototype (synthetic)", version="0.1.0", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, error: ServiceError):
        return _error(error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, __: RequestValidationError):
        return _error(InvalidRequest())

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, error: StarletteHTTPException):
        if error.status_code == 404:
            return _error(NotFound())
        body = {"error": {"code": "method_not_allowed" if error.status_code == 405 else "http_error",
                          "message": "Request not supported."}}
        return JSONResponse(body, status_code=error.status_code, headers=getattr(error, "headers", None))

    @app.get("/healthz", summary="Liveness")
    def healthz() -> dict:
        return {"status": "ok", "synthetic": True}

    def add(operation: Operation) -> None:
        def endpoint(request: Request):
            ctx = caller(store, request)
            result = execute(operation, service, ctx, {**query_arguments(request), **request.path_params})
            return JSONResponse(result.model_dump(mode="json"))

        app.add_api_route(
            operation.path, endpoint, methods=["GET"], name=operation.name, summary=operation.title,
            description=operation.description,
            openapi_extra={"parameters": [
                {"name": p.name, "in": "path" if p.in_path else "query", "required": p.required,
                 "description": p.description, "schema": p.schema()} for p in operation.params]})

    for operation in OPERATIONS:
        add(operation)

    if (WEB_DIR / "index.html").exists():
        @app.get("/", include_in_schema=False)
        def console() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

        app.mount("/ui", StaticFiles(directory=WEB_DIR), name="ui")
    return app


def main() -> None:
    import uvicorn

    from .runtime import demo, port
    world = demo()
    # Loopback only: fixture tokens are not credentials and this server must not be exposed.
    uvicorn.run(create_app(world.store, world.service), host="127.0.0.1", port=port(), log_level="warning")


if __name__ == "__main__":
    main()
