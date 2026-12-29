"""What package ``industry`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/organisation": ("get",), "/v1/boundary": ("get", "post"),
    "/v1/incidents/{incident_id}/assessment": ("get", "post"),
}
BUTTONS: set[str] = set()
