"""What package ``people`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/people": ("get", "post"), "/v1/people/{sign_in}/removal": ("post",), "/v1/brief": ("get",),
    "/v1/me/desk": ("get",), "/v1/me/marks": ("post",), "/v1/trend": ("get",), "/v1/log": ("get",),
    "/v1/usage": ("get",), "/v1/pilot": ("get",), "/v1/pilot/scores": ("post",), "/v1/leaving": ("get",),
    "/v1/leaving/export": ("get",)}
# Each of these reads, filters, downloads or rearranges: the log's filters, the counts of use and the pilot's
# templates as files, and the brief's copy without staff names.
BUTTONS: set[str] = {"All", "Reads", "Writes", "Refused", "By an assistant", "Download the counts (CSV)",
                     "Download template (CSV)", "Board copy, without staff names"}
