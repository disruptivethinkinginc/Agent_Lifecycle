"""What package ``record`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/assets/{asset_id}/verdict": ("get",),
    "/v1/verdicts": ("get",),
}
BUTTONS: set[str] = set()
