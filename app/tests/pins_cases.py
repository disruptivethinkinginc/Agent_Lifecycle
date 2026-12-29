"""What package ``cases`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # reads
    "/v1/cases/desk": ("get",),
    "/v1/assets/{asset_id}/cases": ("get",),
    "/v1/cases/{case_id}/bundle": ("get",),
    "/v1/proofs/{proof_id}": ("get",),
    "/v1/quarantines/{case_id}/report": ("get",),
    "/v1/assets/{asset_id}/holds-near": ("get",),
    "/v1/assets/{asset_id}/hold-guidance": ("get",),
    "/v1/assets/{asset_id}/deployments": ("get",),
    "/v1/cases/templates": ("get",),
    "/v1/assets/{asset_id}/access-review": ("get",),
    # records of this workspace: who a hand-off is with, what was asked, a question and its answer, a rule
    "/v1/quarantines/{case_id}/assignments": ("post",),
    "/v1/quarantines/{case_id}/tasks/all": ("post",),
    "/v1/quarantines/{case_id}/reports": ("post",),
    "/v1/quarantines/{case_id}/rechecks/collection": ("post",),
    "/v1/assets/{asset_id}/hold-questions": ("post",),
    "/v1/hold-questions/{question_id}/answer": ("post",),
    "/v1/findings/{finding_id}/refusal": ("post",),
    "/v1/assets/{asset_id}/deployment-cases": ("post",),
    "/v1/operation-rules": ("get", "post"),
    "/v1/operation-rules/{rule_id}/withdrawal": ("post",),
    "/v1/access-requests/{request_id}/put-in-place": ("post",),
    "/v1/access-requests/{request_id}/renewal": ("post",),
}
# Buttons a sample sign-in can meet on a screen of this package. Each reads, copies, downloads, prints or
# rearranges the screen. None records anything.
BUTTONS: set[str] = set()
