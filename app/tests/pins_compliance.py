"""What package ``compliance`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/sampling-method": ("get",),
    "/v1/exams/{exam_id}/sample-revisions": ("get",),
    "/v1/exams/{exam_id}/sample-previews": ("post",),
    "/v1/exams/{exam_id}/working-samples": ("post",),
    "/v1/exams/{exam_id}/relied-sample": ("post",),
    "/v1/exams/{exam_id}/decision-population": ("get",),
    "/v1/exams/{exam_id}/scope": ("post",),
    "/v1/exceptions/{exception_id}/criteria": ("post",),
    "/v1/exceptions/{exception_id}/retests": ("post",),
    "/v1/assets/{asset_id}/decisions": ("get",),
    "/v1/decisions/{decision_id}/lookups": ("post",),
    "/v1/assurance-evidence": ("get", "post"),
    "/v1/assurance-evidence/requests": ("post",),
    "/v1/providers": ("get", "post"),
    "/v1/releases": ("get", "post"),
    "/v1/audit-rooms": ("get", "post"),
    "/v1/audit-rooms/{room_id}/closure": ("post",),
}
# Buttons a read-only sample sign-in is offered: each reads, prints, downloads, copies or rearranges the screen.
BUTTONS: set[str] = {"Download as a spreadsheet (CSV)", "Download as text"}
