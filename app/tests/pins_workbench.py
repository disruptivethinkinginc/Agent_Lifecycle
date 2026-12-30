"""What package ``workbench`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {"/v1/me/workbench": ("get",)}
# Each of these rearranges the page or shows what is already on it: the three tabs of the queue and the role's
# explainer, opened again from the page's own help.
BUTTONS: set[str] = {"Needs you", "To read", "Waiting on others", "Watching", "What this role does here"}
