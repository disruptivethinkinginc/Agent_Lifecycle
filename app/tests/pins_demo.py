"""What package ``demo`` adds to the surface older tests pin. See ``pins.py``."""

# Practice copies of the samples. These three are answered before any workspace is resolved, so they are in no
# operation table. The two that accept a POST write to a disposable copy in memory and to nothing else.
ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/practice": ("get", "post"), "/v1/practice/{copy_id}/restart": ("post",),
}
# On a sample: the one way forward. In a practice copy: starting it again, which asks first.
BUTTONS: set[str] = {"Try this on a practice copy", "Start again", "Yes, start again", "Keep this copy"}
