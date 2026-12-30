"""What package ``inventory`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads.
    "/v1/inventory/systems": ("get",), "/v1/inventory/measures": ("get",), "/v1/inventory/people": ("get",),
    "/v1/people/records/{person_id}": ("get",),
    # Writes. Each records in the workspace's own log: a person added or tied to a sign-in, a role given to a local
    # stand-in, a review asked of an owner, where a system sits, and an owner's own review. None reaches another
    # system and none sends anything.
    "/v1/people/records": ("post",), "/v1/people/records/{person_id}/access": ("post",),
    "/v1/inventory/reviews/ask": ("post",), "/v1/inventory/placement": ("post",),
    "/v1/assets/{asset_id}/attestation": ("post",),
}
# Buttons a read-only sample sign-in is offered: each reads, copies, downloads or rearranges the screen.
BUTTONS: set[str] = set()
