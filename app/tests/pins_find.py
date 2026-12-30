"""What package ``find`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads: the search, this person's own pins and the views they may open.
    "/v1/search": ("get",), "/v1/views": ("get",),
    # Writes: a person's own list of up to seven pins, kept in this workspace's records. Nothing else changes.
    "/v1/pins": ("get", "post"), "/v1/pins/removal": ("post",),
}
# Search is in the header and pins are in the menu, outside the screens those tests read. A sample is offered neither a
# pin nor a saved view, only the reason.
BUTTONS: set[str] = set()
