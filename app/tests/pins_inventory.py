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
# A condition chip narrows the table and a column heading sorts it. The count on a chip is drawn beside its label and
# is not part of it. "Close record" is the person record's way back, where the departure preview said "Close preview".
BUTTONS: set[str] = {
    # The conditions, one chip each.
    "Owner missing", "AI not triaged", "Material access change", "Exit incomplete", "Retired activity returned",
    "Nobody named as owner", "Owner leaving", "No deputy named", "Not reviewed", "High risk, no approval record",
    "Approval out of date", "Not assessed against a rule set", "Review overdue", "Review asked for",
    "No exit plan recorded", "Can send outside the company", "Can reach sensitive information", "Shares an account",
    "Found, not registered", "Marked by a person", "On hold",
    # Column headings that sort, for the columns a role is shown first.
    "Name", "Type", "Stage", "Risk tier", "Owner", "Approval", "Rule sets", "Next review", "Open items", "Team",
    # The table's own tools, the map's zoom and the way back from a person's record.
    "Clear filters", "Export the ticked rows (CSV)", "Zoom out", "Zoom in", "Fit", "Close record",
}
