"""What package ``base`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {"/v1/account/name": ("post",), "/v1/settings": ("get", "post"), "/v1/members": ("get",),
                                      "/v1/stand-ins": ("get",)}
BUTTONS: set[str] = set()
