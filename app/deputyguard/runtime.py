"""Process wiring for the local demo: one store, one clock, one service, seeded with synthetic data.

Environment variables (all optional):

* ``DEPUTYGUARD_DB``     SQLAlchemy URL. Default: a private in-memory SQLite database, rebuilt at each start.
* ``DEPUTYGUARD_CLOCK``  ISO 8601 "now" for freshness decisions, or ``system``. Default: the fixed time the
                 synthetic estates were written for, so the demo reads the same on any day.
* ``DEPUTYGUARD_PORT``   Port for the local REST server and console. Default 8017. Binds to 127.0.0.1 only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .service import InventoryService
from .store import Store
from .synthetic import SYNTHETIC_NOW, fixed_clock, seed_demo


@dataclass
class Demo:
    store: Store
    service: InventoryService


def demo() -> Demo:
    store = Store(os.environ.get("DEPUTYGUARD_DB", "sqlite://"))
    seed_demo(store)   # an import replay: loading it again into a kept database adds nothing
    clock_setting = os.environ.get("DEPUTYGUARD_CLOCK", SYNTHETIC_NOW)
    clock = None if clock_setting == "system" else fixed_clock(clock_setting)
    return Demo(store, InventoryService(store, clock=clock))


def port() -> int:
    return int(os.environ.get("DEPUTYGUARD_PORT", "8017"))
