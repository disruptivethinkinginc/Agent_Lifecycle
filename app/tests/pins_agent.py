"""What package ``agent`` adds to the surface older tests pin. See ``pins.py``."""

# Two reads and no write: what the top of a system's record shows, and what other records are linked to it.
ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/assets/{asset_id}/header": ("get",), "/v1/assets/{asset_id}/linked": ("get",),
}
# The tabs of a system's record, and the one-word button that opens where a statement comes from. Each shows what
# is already on the page.
BUTTONS: set[str] = {"Overview", "Linked", "Connections", "Activity", "Exit plan", "Records and retention", "Decisions",
                     "Evidence", "History", "Everything", "Details"}
