"""REST adapter over the shared operation table, plus the local console's static files.

Every route resolves the caller from a bearer token and then calls the same service method
the MCP tool calls. The workspace comes from the caller: a sample sign-in has one, and a
local operator has the workspaces they are a current member of. Query strings and bodies
are parsed strictly: an unknown or repeated name is a 400, not something to ignore.

The routes that accept a POST write only to the workspace's own records: a new workspace,
an explicit import, an owner and their answer, a keep decision, a saved group, an access
request and its review, a retirement contract, a person added to or removed from the workspace
by its IT operator. None of them reaches another system, and none sends an invitation.

Each call to an operation leaves one line in the workspace log (``ext/people.py``): who asked,
for which operation and how it ended. Never a body, a query value or a token.
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import accounts, brand
from .authz import AuthContext, Identity, authenticate_token, identify_token
from .csvio import MAX_BODY_BYTES
from .ext import people
from .errors import Forbidden, InvalidRequest, NotFound, ServiceError, Unauthenticated
from .operations import OPERATIONS, Operation, admit, execute
from .store import Store

WORKSPACE_HEADER = "x-deputyguard-workspace"

WEB_DIR = Path(__file__).parent / "web"

SECURITY_HEADERS = {
    # The console loads nothing from anywhere else and may only talk to the origin that served it.
    "Content-Security-Policy": "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                               "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def caller(store: Store, request: Request) -> AuthContext:
    """The caller and their workspace. A member of several workspaces says which; nobody can name one they are not in."""
    ctx = authenticate_token(store, _token(request), client="rest",
                             workspace=request.headers.get(WORKSPACE_HEADER) or None)
    if ctx is None:
        raise Unauthenticated()
    return ctx


def identity(store: Store, request: Request) -> Identity:
    found = identify_token(store, _token(request))
    if found is None:
        raise Unauthenticated()
    return found


async def json_body(request: Request):
    """The request body as JSON. Its size is checked from the declared length and again from what arrived."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise _TooLarge()
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > MAX_BODY_BYTES:
            raise _TooLarge()
    try:
        return json.loads(bytes(received).decode("utf-8")) if received else {}
    except (ValueError, UnicodeDecodeError):
        raise InvalidRequest("The request body is not valid JSON.") from None


class _TooLarge(ServiceError):
    status, code, default_message = 413, "payload_too_large", "The request body is too large."


def query_arguments(request: Request) -> dict:
    pairs = request.query_params.multi_items()
    if len({name for name, _ in pairs}) != len(pairs):
        raise InvalidRequest("A parameter was given more than once.")
    return dict(pairs)


def _error(error: ServiceError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
    return JSONResponse(error.body(), status_code=error.status, headers=headers)


def create_app(store: Store, service) -> FastAPI:
    """The local API and console.

    A sample sign-in holds no permission that writes, so every sample workspace is read-only on every route.
    """
    app = FastAPI(title=f"{brand.NAME} local prototype (synthetic)", version="0.2.0", docs_url=None, redoc_url=None)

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
        by_header = {p.name: p.in_header for p in operation.params if p.in_header}

        def read(request: Request):
            ctx = caller(store, request)
            asked = query_arguments(request)
            if set(asked) & set(by_header):         # what somebody typed is never taken from an address
                raise InvalidRequest("Unknown parameter.")
            for name, header in by_header.items():
                if header in request.headers:
                    asked[name] = unquote(request.headers[header], errors="replace")
            result = execute(operation, service, ctx, {**asked, **request.path_params})
            return JSONResponse(result.model_dump(mode="json"))

        async def write(request: Request):
            ctx = caller(store, request)
            with people.logged(operation, service, ctx, request.path_params, refusals_only=True):
                admit(operation, service, ctx)      # who and which plan, before the body is read
            if query_arguments(request):
                raise InvalidRequest("Unknown parameter.")
            body = await json_body(request)
            if not isinstance(body, dict) or set(body) & set(request.path_params):
                raise InvalidRequest()
            result = await run_in_threadpool(execute, operation, service, ctx, {**body, **request.path_params})
            return JSONResponse(result.model_dump(mode="json"))

        in_path = [p for p in operation.params if p.in_path]
        extra: dict = {"parameters": [
            {"name": p.in_header or p.name, "in": "path" if p.in_path else "header" if p.in_header else "query",
             "required": p.required,
             "description": p.description, "schema": p.schema()}
            for p in (operation.params if operation.method == "GET" else in_path)]}
        if operation.method == "POST":
            fields = [p for p in operation.params if not p.in_path]
            extra["requestBody"] = {"required": bool(fields), "content": {"application/json": {"schema": {
                "type": "object", "additionalProperties": False, "required": [p.name for p in fields if p.required],
                "properties": {p.name: p.schema() for p in fields}}}}}
        app.add_api_route(
            operation.path, read if operation.method == "GET" else write, methods=[operation.method],
            name=operation.name, summary=operation.title, description=operation.description, openapi_extra=extra)

    for operation in OPERATIONS:
        add(operation)

    @app.get("/v1/account", name="account_get", summary="Show this sign-in and its workspaces",
             description="Who is signed in and which workspaces they are a current member of. A local operator "
                         "with no workspace can create one.")
    def account_get(request: Request) -> JSONResponse:
        who = identity(store, request)
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        return JSONResponse(_account(store, who))

    @app.post("/v1/workspaces", name="workspace_create", summary="Create a workspace", status_code=201,
              description="Create an empty workspace on the Free plan for a local operator who has none. The "
                          "caller becomes its technician. The plan cannot be chosen here or anywhere else.",
              openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {
                  "type": "object", "additionalProperties": False, "required": ["name"],
                  "properties": {"name": {"type": "string", "maxLength": accounts.NAME_LIMIT}}}}}}})
    async def workspace_create(request: Request) -> JSONResponse:
        who = identity(store, request)
        if who.kind != "operator":
            raise Forbidden()
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        body = await json_body(request)
        if not isinstance(body, dict) or set(body) != {"name"}:
            raise InvalidRequest("A workspace takes a name and nothing else.")
        tenant = await run_in_threadpool(accounts.create_workspace, store, who.key, body["name"],
                                         now=service.clock())
        return JSONResponse({"workspace": {"id": tenant.id, "label": tenant.label, "edition": tenant.edition,
                                           "synthetic": tenant.synthetic}, "role": "technician"}, status_code=201)

    @app.get("/v1/stand-ins", name="stand_ins", summary="List the stand-in sign-ins of this build",
             description="The sign-ins this local build offers: the local stand-ins and each sample workspace's "
                         "invented people. Choosing one is not authentication, so the list needs none. It names "
                         "no workspace an operator made and nothing a workspace holds.")
    def stand_ins(request: Request) -> JSONResponse:
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        return JSONResponse({"stand_ins": _stand_ins(store),
                             "note": "Stand-ins of a local prototype. Not accounts, and not authentication."})

    @app.post("/v1/account/name", name="account_name", summary="Say what you are called",
              description="Keep the name a local sign-in gives for itself, so that what they record can show it. "
                          "It is what the person typed, not a verified identity. A sample sign-in cannot.",
              openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {
                  "type": "object", "additionalProperties": False, "required": ["name"],
                  "properties": {"name": {"type": "string", "maxLength": accounts.NAME_LIMIT}}}}}}})
    async def account_name(request: Request) -> JSONResponse:
        who = identity(store, request)
        if who.kind != "operator":
            raise Forbidden()
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        body = await json_body(request)
        if not isinstance(body, dict) or set(body) != {"name"}:
            raise InvalidRequest("Give a name and nothing else.")
        await run_in_threadpool(accounts.name_person, store, who.key, body["name"])
        return JSONResponse(_account(store, identity(store, request)))

    @app.get("/v1/reports/inventory.csv", name="inventory_export", summary="Export the inventory",
             description="Systems and applications as CSV, stating the same facts as the API. Cells that a "
                         "spreadsheet could read as a formula are written as text.",
             response_class=Response,
             responses={200: {"content": {"text/csv": {}}, "description": "The inventory as CSV."}})
    def inventory_export(request: Request) -> Response:
        ctx = caller(store, request)
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        text = service.workspace.inventory_csv(ctx)
        people.note(service, ctx, "inventory_export", "GET")
        return Response(text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="inventory.csv"'})

    _add_import_route(app, store, service)

    if (WEB_DIR / "index.html").exists():
        @app.get("/", include_in_schema=False)
        def console() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

        app.mount("/ui", StaticFiles(directory=WEB_DIR), name="ui")
    return app


def _stand_ins(store: Store) -> list[dict]:
    from .authz import ROLE_TITLES

    found = [{"key": key, "kind": "operator", "group": "Local stand-ins", "label": label, "person": None, "role": None,
              "workspace": None} for key, label in accounts.OPERATORS if store.account_by_key(key) is not None]
    for tenant_id in store.tenant_ids():
        tenant = store.tenant(tenant_id)
        if tenant is None or not tenant.synthetic:
            continue                               # a workspace somebody made is never listed here
        for principal in tenant.principals:
            if not principal.role:
                continue                           # a fixture of the evidence tests, not a person of a sample
            found.append({"key": principal.key, "kind": "sample", "group": f"Sample: {tenant.label}",
                          "label": ROLE_TITLES.get(principal.role or "", principal.label or principal.key),
                          "person": principal.person, "role": principal.role, "workspace": tenant.label})
    return found


def _account(store: Store, who: Identity) -> dict:
    if who.kind == "sample":
        tenant, _ = store.principal_by_key(who.key)
        held = {tenant.id: "sample"}
    else:
        held = store.memberships(who.key)
    workspaces = sorted(({"id": t.id, "label": t.label, "edition": t.edition, "role": role, "synthetic": t.synthetic}
                         for t, role in ((store.tenant(tid), role) for tid, role in held.items()) if t is not None),
                        key=lambda w: (w["label"].casefold(), w["id"]))
    can_create = who.kind == "operator" and not workspaces
    return {"account": {"key": who.key, "label": who.label, "kind": who.kind, "name": who.name},
            "workspaces": workspaces,
            "can_create_workspace": can_create,
            "note": ("Create a workspace to save an import." if can_create else
                     "Sample sign-ins use the sample workspaces and cannot create one." if who.kind == "sample" else
                     "This build keeps one workspace per sign-in.")}


def _add_import_route(app: FastAPI, store: Store, service) -> None:
    @app.post("/v1/imports", name="imports_create", summary="Import one file's rows",
              description="Appends typed rows from an explicitly imported file to a source of the caller's own "
                          "workspace. Needs the inventory.import permission, which no sample sign-in holds. Only "
                          "listed fields are accepted; a row with any other field is rejected by field name. "
                          "Replaying the same file adds nothing. A file above a limit of the workspace's plan is "
                          "refused with its totals until the request names the subset to keep.",
              openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {
                  "type": "object", "additionalProperties": False,
                  "required": ["source", "format", "collected_at", "rows"],
                  "properties": {
                      "source": {"type": "string", "maxLength": 64},
                      "format": {"type": "string", "enum": ["device_software", "aggregate_apps", "roster",
                                                            "asset_register", "access_grants", "model_registry",
                                                            "scheduler_jobs", "platform_agents"]},
                      "collected_at": {"type": "string", "maxLength": 40},
                      "rows": {"type": "array", "maxItems": 5000, "items": {"type": "object"}},
                      "complete": {"type": "boolean"},
                      "subset": {"type": "object", "additionalProperties": False, "properties": {
                          "devices": {"type": "array", "items": {"type": "string"}},
                          "assets": {"type": "array", "items": {"type": "string"}}}}}}}}}})
    async def imports_create(request: Request) -> JSONResponse:
        ctx = caller(store, request)
        if not ctx.allows("inventory.import"):
            people.note(service, ctx, "imports_create", "POST", "forbidden")
            raise Forbidden()
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        body = await json_body(request)
        try:
            result = await run_in_threadpool(service.workspace.import_rows, ctx, body)
        except ServiceError as error:
            people.note(service, ctx, "imports_create", "POST", error.code)
            raise
        people.note(service, ctx, "imports_create", "POST")
        return JSONResponse(result.model_dump(mode="json"))


def main() -> None:
    import uvicorn

    from .runtime import demo, port
    world = demo()
    # Loopback only: fixture tokens are not credentials and this server must not be exposed.
    uvicorn.run(create_app(world.store, world.service), host="127.0.0.1", port=port(), log_level="warning")


if __name__ == "__main__":
    main()
