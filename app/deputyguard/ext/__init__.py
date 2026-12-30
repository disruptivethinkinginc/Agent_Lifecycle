"""The gap packages.

After the persona study the owner asked for every gap in the review list to be built. The work is split into
packages by the part of the product it touches. Each package is one module here with the same five names, and
adds to the service without editing the core tables:

* ``NAME``        the package's name; ``WorkspaceService.ext(NAME)`` returns its ``Service``.
* ``GRANTS``      permissions it adds to a membership role, for records of its own.
* ``SETTINGS``    workspace settings it keeps (see ``opkit.Setting``); ``base`` stores and serves them.
* ``Service``     its service class, made once per process with the workspace service.
* ``OPERATIONS``  its operations. REST routes are generated from them exactly as from the core table.

Nothing here reaches another system, sends anything or stores a credential: the prototype's rules hold for
every package.
"""
from __future__ import annotations

from . import (agent, base, cases, casework, compliance, demo, disposal, find, industry, inventory, legal, lifecycle,
               people, record, setup, workbench)

PACKAGES = (base, setup, record, cases, disposal, compliance, legal, people, industry, workbench, inventory, casework,
            lifecycle, agent, find, demo)
BY_NAME = {package.NAME: package for package in PACKAGES}


def grants() -> dict[str, frozenset[str]]:
    """Role by role, the permissions the packages add."""
    held: dict[str, frozenset[str]] = {}
    for package in PACKAGES:
        for role, permissions in package.GRANTS.items():
            held[role] = held.get(role, frozenset()) | frozenset(permissions)
    return held


def settings() -> dict:
    """Every workspace setting a package declares, by key."""
    found = {}
    for package in PACKAGES:
        for setting in package.SETTINGS:
            assert setting.key not in found, f"two packages keep a setting called {setting.key}"
            found[setting.key] = setting
    return found


OPERATIONS = tuple(op for package in PACKAGES for op in package.OPERATIONS) + base.settings_operations(settings())
