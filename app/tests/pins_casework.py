"""What package ``casework`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads: what a case is waiting for, what one person is asked for by name, and the history of one row.
    "/v1/cases/next-step": ("get",), "/v1/me/asked": ("get",), "/v1/workbench/item": ("get",),
    # Writes. Each records in the workspace's own log. None sends anything, moves an access or changes another system.
    "/v1/applicability/decisions": ("post",), "/v1/applicability/second-checks": ("post",),
    "/v1/evidence-owed/assignments": ("post",), "/v1/evidence-owed/answers": ("post",), "/v1/evidence-owed/exceptions": ("post",),
    "/v1/exceptions/{exception_id}/answers": ("post",), "/v1/incidents/{incident_id}/notice-plan": ("post",),
    "/v1/offboardings/{offboarding_id}/outcomes": ("post",),
    "/v1/workbench/items/reassignment": ("post",), "/v1/workbench/items/snooze": ("post",), "/v1/workbench/items/comments": ("post",),
}
# Buttons a read-only sample sign-in is offered: the five views of the rule-set decisions, each of which filters the
# list. A button that records is drawn in a sample only inside a form that is shut, with the reason beside it.
BUTTONS: set[str] = {"Not assessed", "With counsel", "Waiting for a second check", "Disputed", "Checked"}
