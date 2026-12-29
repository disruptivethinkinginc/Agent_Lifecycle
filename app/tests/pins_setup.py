"""What package ``setup`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads.
    "/v1/import-guides": ("get",), "/v1/plans": ("get",), "/v1/imports/left-out": ("get",),
    "/v1/people/uses": ("get",), "/v1/inventory/everything": ("get",), "/v1/ai-or-not": ("get",),
    "/v1/coverage/summary": ("get",), "/v1/sources/account": ("get",), "/v1/data-rules": ("get",),
    "/v1/schedules": ("get",), "/v1/setup/summary": ("get",),
    # Writes. Each records in the workspace's own log: something a person typed, an owner named for an
    # application, an answer to "AI or not", a mark on a system, a team named for a signal, how often a
    # connection is to be read, and a read of what is due from a scripted stand-in. None reaches another system.
    "/v1/typed/tools": ("post",), "/v1/typed/people": ("post",), "/v1/typed/people/{person_id}/leaving": ("post",),
    "/v1/products/owners": ("post",), "/v1/assets/{asset_id}/ai-decision": ("post",),
    "/v1/assets/{asset_id}/marks": ("get", "post"), "/v1/ai-use/signals/team": ("post",),
    "/v1/connectors/{key}/schedule": ("post",), "/v1/schedules/run": ("post",),
}
# Buttons a read-only sample sign-in is offered: each reads, copies, downloads or rearranges the screen.
BUTTONS: set[str] = {"Download a sample file", "Copy the request",
                     # the parts of Settings
                     "Sources", "Connections", "AI-use signals", "Plan", "Data rules", "Imports"}
