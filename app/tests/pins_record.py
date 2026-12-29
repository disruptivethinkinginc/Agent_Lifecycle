"""What package ``record`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/assets/{asset_id}/verdict": ("get",),
    "/v1/verdicts": ("get",),
    "/v1/evidence-names": ("get",),
    "/v1/assets/{asset_id}/approval": ("get", "post"),
    "/v1/assets/{asset_id}/purpose": ("get", "post"),
    "/v1/assets/{asset_id}/versions": ("get", "post"),
    "/v1/assets/{asset_id}/lineage": ("post",),
    "/v1/assets/{asset_id}/work": ("get", "post"),
    "/v1/findings/{finding_id}/plan": ("post",),
    "/v1/owners/{owner_id}/sign-in": ("post",),
    "/v1/me/systems": ("get",),
    "/v1/assets/{asset_id}/owner/answer": ("post",),
    "/v1/offboardings": ("get",),
    "/v1/offboardings/{offboarding_id}": ("get",),
    "/v1/owners/{owner_id}/offboarding": ("post",),
    "/v1/offboardings/{offboarding_id}/tasks": ("post",),
    "/v1/offboardings/{offboarding_id}/closure": ("post",),
}
BUTTONS: set[str] = set()
