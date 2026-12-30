"""What a gap package adds to the things other tests pin.

Older tests pin the product's whole surface on purpose: every route, every route that accepts a POST, and every
button a read-only sample sign-in is offered. A package that adds to one of those says so in
``tests/pins_<package>.py``, and the older tests read the additions from here:

* ``ROUTES``   path -> methods, as the server spells them (``"/v1/things/{thing_id}/step": ("post",)``). A route
               that accepts a POST writes only to the workspace's own records.
* ``BUTTONS``  labels of buttons it draws on screens a sample sign-in can open. Only buttons that read, compare,
               download, print, copy or rearrange the screen belong there.
"""
from __future__ import annotations

import importlib

PACKAGES = ("base", "setup", "record", "cases", "disposal", "compliance", "legal", "people", "industry", "workbench",
            "inventory", "casework", "nav", "lifecycle", "agent", "find", "demo", "copy")
# Routes the REST adapter serves itself, for a caller before any workspace is resolved. Not in the operation table.
NOT_OPERATIONS = ("/v1/account/name", "/v1/stand-ins", "/v1/practice", "/v1/practice/{copy_id}/restart")


def _each(name: str):
    return [getattr(importlib.import_module(f"pins_{package}"), name) for package in PACKAGES]


def buttons() -> set[str]:
    return set().union(*_each("BUTTONS"))


def routes() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for listed in _each("ROUTES"):
        for path, methods in listed.items():
            assert path not in found, f"two packages list {path}"
            found[path] = sorted(methods)
    return found


def writes() -> list[str]:
    return [path for path, methods in routes().items() if "post" in methods]


def operation_writes() -> list[str]:
    return [path for path in writes() if path not in NOT_OPERATIONS]
