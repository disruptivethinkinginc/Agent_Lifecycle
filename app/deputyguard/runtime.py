"""Process wiring for the local demo: the stores, one clock, one service, seeded with synthetic data.

The sample workspaces are built in memory at each start and are never written to disk. Workspaces a
local operator creates are kept in a SQLite file, so they are still there after a restart.

Environment variables (all optional):

* ``DEPUTYGUARD_DATA``   Where operator workspaces are kept: a file path, or ``memory`` to keep nothing
                 after the process exits. Default: ``var/deputyguard.db`` beside the package.
* ``DEPUTYGUARD_CLOCK``  ISO 8601 "now" for freshness decisions, or ``system``. Default: the fixed time the
                 synthetic estates were written for, so the demo reads the same on any day.
* ``DEPUTYGUARD_PORT``   Port for the local REST server and console. Default 8017. Binds to 127.0.0.1 only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .accounts import seed_operators
from .service import InventoryService
from .store import SplitStore, Store
from .synthetic import SYNTHETIC_NOW, fixed_clock, seed_demo

DEFAULT_DATA = Path(__file__).resolve().parents[1] / "var" / "deputyguard.db"


@dataclass
class Demo:
    store: SplitStore
    service: InventoryService


def data_url() -> str:
    setting = os.environ.get("DEPUTYGUARD_DATA", "").strip()
    if setting == "memory":
        return "sqlite://"
    path = Path(setting).expanduser().resolve() if setting else DEFAULT_DATA
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def clock():
    setting = os.environ.get("DEPUTYGUARD_CLOCK", SYNTHETIC_NOW)
    return None if setting == "system" else fixed_clock(setting)


def demo() -> Demo:
    store = SplitStore(samples=Store("sqlite://"), workspaces=Store(data_url()))
    seed_demo(store)          # sample workspaces: rebuilt from fixtures, in memory
    seed_operators(store)     # the local sign-ins; seeding again changes nothing
    return Demo(store, InventoryService(store, clock=clock()))


def port() -> int:
    return int(os.environ.get("DEPUTYGUARD_PORT", "8017"))
