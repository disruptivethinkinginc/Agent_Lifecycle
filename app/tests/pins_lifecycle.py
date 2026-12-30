"""What package ``lifecycle`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    # Reads.
    "/v1/assets/{asset_id}/lifecycle": ("get",), "/v1/lifecycle": ("get",), "/v1/proposals/form": ("get",),
    "/v1/proposals/tier": ("get",),
    # Writes. Each records in the workspace's own log: a proposal, a tier, a deputy asked, where evidence is kept, an
    # approver's decision, a go-live, a review, the outcome of a found item. None grants access, starts, stops or
    # sends anything.
    "/v1/proposals": ("post",), "/v1/assets/{asset_id}/tier": ("post",), "/v1/assets/{asset_id}/deputy": ("post",),
    "/v1/assets/{asset_id}/evidence": ("post",), "/v1/assets/{asset_id}/decision": ("post",),
    "/v1/assets/{asset_id}/go-live": ("post",), "/v1/assets/{asset_id}/review": ("post",),
    "/v1/triage": ("get", "post"),
}
# A sample sign-in is offered no button of this package: every control records something.
BUTTONS: set[str] = set()
