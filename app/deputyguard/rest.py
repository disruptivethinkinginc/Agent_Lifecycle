"""REST adapter over the shared operation table, plus the local console's static files.

Every route resolves the caller from a bearer token and then calls the same service method
the MCP tool calls. The workspace comes from the caller: a sample sign-in has one, and a
local operator has the workspaces they are a current member of. Query strings and bodies
are parsed strictly: an unknown or repeated name is a 400, not something to ignore.

The routes that accept a POST write only to the workspace's own records: a new workspace,
an explicit import, an owner and their answer, a keep decision, a saved group, an access
request and its review, a retirement contract, a person added to or removed from the workspace
by its IT operator. None of them reaches another system, and none sends an invitation.

A practice copy of a sample (``practice.py``) is reached through the same routes. The caller names the copy they
made and the role they are playing in it; the service that answers is that copy's own.

Each call to an operation leaves one line in the workspace log (``ext/people.py``): who asked,
for which operation and how it ended. Never a body, a query value or a token.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import accounts, brand, practice
from .authz import AuthContext, Identity, authenticate_token, identify_token
from .csvio import MAX_BODY_BYTES
from .ext import people
from .errors import Forbidden, InvalidRequest, NotFound, ServiceError, Unauthenticated
from .operations import OPERATIONS, Operation, admit, execute
from .store import Store

WORKSPACE_HEADER = "x-deputyguard-workspace"
PLAYING_HEADER = "x-deputyguard-playing"        # the role played in a practice copy. Refused everywhere else.
SHOW_HEADER = "x-deputyguard-show"              # "actions": a sample's page also shows what the role could do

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


@dataclass(frozen=True)
class Door:
    """Who is calling, which service answers, and how its answer names the workspace."""

    ctx: AuthContext
    service: object
    named: Callable[[dict], dict]
    sample: tuple | None = None         # a sample's own caller and service, when its page shows what a role could do


def door(store: Store, service, request: Request) -> Door:
    """Resolve the caller, then the workspace, then the service that holds it.

    A practice copy is found by its identifier and the sign-in that made it, together. A played role is accepted
    with a practice copy only: anywhere else, naming one is refused, so nobody can act as somebody else in a
    workspace of their own.
    """
    wanted, playing = request.headers.get(WORKSPACE_HEADER) or None, request.headers.get(PLAYING_HEADER)
    if wanted is not None and wanted.startswith(practice.PREFIX):
        copy = practice.of(service).find(identity(store, request).key, wanted)
        return Door(copy.seat(playing), copy.service, lambda body: practice.named(
            body, copy, label=copy.label, ident=copy.id, synthetic=False, practice=True))
    ctx = caller(store, request)
    if playing is not None:
        raise Forbidden("A role can be played in a practice copy only.")
    if request.method == "GET" and request.headers.get(SHOW_HEADER) == "actions" and store.tenant(ctx.tenant_id).synthetic:
        copy = practice.of(service).shown(ctx.tenant_id)
        seat = next((s.key for s in copy.seats if s.stands_for == ctx.principal), None)
        if seat is not None:
            label = store.tenant(ctx.tenant_id).label
            return Door(copy.seat(seat), copy.service, lambda body: practice.named(
                body, copy, label=label, ident=ctx.tenant_id, synthetic=True, practice=False), (ctx, service))
    return Door(ctx, service, lambda body: body)


def _shown(operation: Operation, at: Door, arguments: dict) -> dict:
    """A sample's page with what its role could do. The sample's own answer stands wherever it is about the sample."""
    ctx, service = at.sample
    own = {} if operation.name not in practice.OWN_ANSWERS and operation.name != "workspace_get" else \
        execute(operation, service, ctx, arguments).model_dump(mode="json")
    if operation.name in practice.OWN_ANSWERS:
        return own
    with people.logged(operation, service, ctx, arguments):
        body = at.named(execute(operation, at.service, at.ctx, arguments).model_dump(mode="json"))
    if operation.name != "workspace_get":
        return body
    return {**own, "operations": body["operations"], "imports": body["imports"],
            "principal": {**own["principal"], "permissions": body["principal"]["permissions"]}}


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
            at = door(store, service, request)
            asked = query_arguments(request)
            if set(asked) & set(by_header):         # what somebody typed is never taken from an address
                raise InvalidRequest("Unknown parameter.")
            for name, header in by_header.items():
                if header in request.headers:
                    asked[name] = unquote(request.headers[header], errors="replace")
            arguments = {**asked, **request.path_params}
            if at.sample is not None:
                return JSONResponse(_shown(operation, at, arguments))
            return JSONResponse(at.named(execute(operation, at.service, at.ctx, arguments).model_dump(mode="json")))

        async def write(request: Request):
            at = door(store, service, request)
            with people.logged(operation, at.service, at.ctx, request.path_params, refusals_only=True):
                admit(operation, at.service, at.ctx)      # who and which plan, before the body is read
            if query_arguments(request):
                raise InvalidRequest("Unknown parameter.")
            body = await json_body(request)
            if not isinstance(body, dict) or set(body) & set(request.path_params):
                raise InvalidRequest()
            result = await run_in_threadpool(execute, operation, at.service, at.ctx, {**body, **request.path_params})
            return JSONResponse(at.named(result.model_dump(mode="json")))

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
        at = door(store, service, request)
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        text = at.service.workspace.inventory_csv(at.ctx)
        people.note(*(at.sample[::-1] if at.sample else (at.service, at.ctx)), "inventory_export", "GET")
        return Response(text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="inventory.csv"'})

    _add_import_route(app, store, service)
    _add_practice_routes(app, store, service)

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


def _add_import_route(app: FastAPI, store: Store, main) -> None:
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
        at = door(store, main, request)
        ctx, service = at.ctx, at.service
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
        return JSONResponse(at.named(result.model_dump(mode="json")))


def _add_practice_routes(app: FastAPI, store: Store, service) -> None:
    """A sign-in's own practice copies: list them, make one, start one again. No other sign-in's is ever named."""

    async def fields(request: Request, allowed: set[str]) -> dict:
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        body = await json_body(request)
        if not isinstance(body, dict) or not set(body) <= allowed:
            raise InvalidRequest("Unknown field.")
        return body

    def schema(properties: dict, required: list[str]) -> dict:
        return {"requestBody": {"required": bool(required), "content": {"application/json": {"schema": {
            "type": "object", "additionalProperties": False, "required": required, "properties": properties}}}}}

    @app.get("/v1/practice", name="practice_list", summary="List this sign-in's practice copies",
             description="The practice copies of the samples this sign-in made, the roles each can be played in and how "
                         "many entries have been recorded in it since.")
    def practice_list(request: Request) -> JSONResponse:
        who = identity(store, request)
        if query_arguments(request):
            raise InvalidRequest("Unknown parameter.")
        return JSONResponse({"practice": [practice.says(c) for c in practice.of(service).copies(who.key)]})

    @app.post("/v1/practice", name="practice_make", summary="Open a practice copy of a sample",
              description="Make a disposable copy of a sample for this sign-in, or return the one it has. A sample "
                          "sign-in copies its own sample. It counts against no plan and is gone when DeputyGuard stops.",
              openapi_extra=schema({"sample": {"type": "string", "maxLength": 64}}, []))
    async def practice_make(request: Request) -> JSONResponse:
        who = identity(store, request)
        body = await fields(request, {"sample"})
        own = store.principal_by_key(who.key) if who.kind == "sample" else None
        sample = body.get("sample", own[0].id if own else None)
        if not isinstance(sample, str):
            raise InvalidRequest("Say which sample to copy.")
        tenant = store.tenant(sample)
        if tenant is None or not tenant.synthetic or (own is not None and own[0].id != sample):
            raise NotFound()
        return JSONResponse(practice.says(await run_in_threadpool(practice.of(service).make, who.key, sample)))

    @app.post("/v1/practice/{copy_id}/restart", name="practice_restart", summary="Start a practice copy again",
              description="Put a fresh copy of the sample in the place of one of this sign-in's practice copies. What was "
                          "recorded in that copy goes. The caller says how many entries they were told would go; if that is "
                          "no longer the number, nothing happens. No other workspace can be named.",
              openapi_extra=schema({"entries": {"type": "integer", "minimum": 0}}, ["entries"]))
    async def practice_restart(copy_id: str, request: Request) -> JSONResponse:
        who = identity(store, request)
        body = await fields(request, {"entries"})
        entries = body.get("entries")
        if not isinstance(entries, int) or isinstance(entries, bool) or entries < 0:
            raise InvalidRequest("Say how many entries you were told would go.")
        fresh, gone = await run_in_threadpool(practice.of(service).restart, who.key, copy_id, entries)
        return JSONResponse({**practice.says(fresh), "removed": gone})


def main() -> None:
    import uvicorn

    from .runtime import demo, port
    world = demo()
    # Loopback only: fixture tokens are not credentials and this server must not be exposed.
    uvicorn.run(create_app(world.store, world.service), host="127.0.0.1", port=port(), log_level="warning")


if __name__ == "__main__":
    main()
