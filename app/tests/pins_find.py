"""What package ``find`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads: the search, this person's own pins and the views they may open.
    "/v1/search": ("get",), "/v1/views": ("get",),
    # Writes: a person's own list of up to seven pins, kept in this workspace's records. Nothing else changes.
    "/v1/pins": ("get", "post"), "/v1/pins/removal": ("post",),
}
# The one button a read-only sample sign-in is offered: it opens the search, which reads.
BUTTONS: set[str] = {"Search"}
