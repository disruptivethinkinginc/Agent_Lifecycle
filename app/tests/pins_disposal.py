"""What package ``disposal`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/retention/rules": ("get", "post"),
    "/v1/retention/systems/{asset_id}": ("get",),
    "/v1/retention/systems/{asset_id}/records": ("post",),
    "/v1/retention/systems/{asset_id}/copies": ("post",),
    "/v1/retention/copies/{copy_id}/statements": ("post",),
    "/v1/retention/ledger": ("get",),
    "/v1/retention/recipes": ("get", "post"),
    "/v1/retention/cohorts": ("post",),
    "/v1/retention/replacements/{asset_id}": ("get",),
    "/v1/retention/kinds": ("get",),
    "/v1/destructions/{case_id}/clearances": ("post",),
    "/v1/destructions/{case_id}/collection": ("post",),
    "/v1/destructions/{case_id}/disposal-list": ("get",),
    "/v1/destructions/{case_id}/document": ("get",),
    "/v1/retirements/{case_id}/document": ("get",),
    "/v1/retirements/{case_id}/recovery": ("get",),
    "/v1/retirements/{case_id}/recovery-plan": ("post",),
    "/v1/retirements/{case_id}/recovery-plan/review": ("post",),
    "/v1/retirements/{case_id}/recovery-drills": ("post",),
    "/v1/retirements/{case_id}/replacement": ("post",),
}
BUTTONS: set[str] = set()
