"""REST adapter over the shared operation table, plus the local console's static files.

Every route resolves the caller from a bearer token and then calls the same service method
the MCP tool calls. Query strings are parsed strictly: an unknown or repeated parameter is
a 400, not something to ignore.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import brand
from .authz import AuthContext, authenticate_token
from .csvio import MAX_BODY_BYTES
from .errors import Forbidden, InvalidRequest, NotFound, ServiceError, Unauthenticated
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


def _too_large() -> JSONResponse:
    return JSONResponse({"error": {"code": "payload_too_large", "message": "The request body is too large."}},
                        status_code=413)


def create_app(store: Store, service, *, imports_enabled: bool = False) -> FastAPI:
    """The local API and console. Read only unless ``imports_enabled`` is set by whoever builds the app.

    Importing a file into a workspace belongs to the next slice. The route is kept and tested, and is not
    served by default: nothing a caller sends can turn it on.
    """
    app = FastAPI(title=f"{brand.NAME} local prototype (synthetic)", version="0.1.0", docs_url=None, redoc_url=None)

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
        return {"status": "ok", "product": brand.NAME, "synthetic": True}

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

    @app.get("/v1/reports/inventory.csv", name="inventory_export", summary="Export the inventory",
             description="Assets and applications as CSV, stating the same facts as the API. Cells that a "
                         "spreadsheet could read as a formula are written as text.",
             response_class=Response,
             responses={200: {"content": {"text/csv": {}}, "description": "The inventory as CSV."}})
    def inventory_export(request: Request) -> Response:
        ctx = caller(store, request)
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        text = service.workspace.inventory_csv(ctx)
        return Response(text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="inventory.csv"'})

    if imports_enabled:
        _add_import_route(app, store, service)

    if (WEB_DIR / "index.html").exists():
        @app.get("/", include_in_schema=False)
        def console() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

        app.mount("/ui", StaticFiles(directory=WEB_DIR), name="ui")
    return app


def _add_import_route(app: FastAPI, store: Store, service) -> None:
    @app.post("/v1/imports", name="imports_create", summary="Import one file's rows",
              description="The one write in this build. Appends typed rows from an explicitly imported file to "
                          "a source of the caller's own workspace. Needs the inventory.import permission. Only "
                          "listed fields are accepted; a row with any other field is rejected by field name. "
                          "Replaying the same file adds nothing.",
              openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {
                  "type": "object", "additionalProperties": False,
                  "required": ["source", "format", "collected_at", "rows"],
                  "properties": {
                      "source": {"type": "string", "maxLength": 64},
                      "format": {"type": "string", "enum": ["device_software", "aggregate_apps", "roster"]},
                      "collected_at": {"type": "string", "maxLength": 40},
                      "rows": {"type": "array", "maxItems": 5000, "items": {"type": "object"}},
                      "complete": {"type": "boolean"}}}}}}})
    async def imports_create(request: Request) -> JSONResponse:
        ctx = caller(store, request)
        if not ctx.allows("inventory.import"):
            raise Forbidden()
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        # Size is checked before anything is parsed, from the declared length and again from what arrived.
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return _too_large()
        received = bytearray()
        async for chunk in request.stream():
            received += chunk
            if len(received) > MAX_BODY_BYTES:
                return _too_large()
        try:
            body = json.loads(bytes(received).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise InvalidRequest("The request body is not valid JSON.") from None
        result = await run_in_threadpool(service.workspace.import_rows, ctx, body)
        return JSONResponse(result.model_dump(mode="json"))


def main() -> None:
    import uvicorn

    from .runtime import demo, port
    world = demo()
    # Loopback only: fixture tokens are not credentials and this server must not be exposed.
    uvicorn.run(create_app(world.store, world.service), host="127.0.0.1", port=port(), log_level="warning")


if __name__ == "__main__":
    main()
