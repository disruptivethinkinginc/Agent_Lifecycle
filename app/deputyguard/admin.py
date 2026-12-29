"""Server-side fixture commands for operator workspaces. Run on the machine that holds the data file.

    python -m deputyguard.admin workspaces
    python -m deputyguard.admin plan <workspace-id> <Free|Essentials|Professional|Premium>
    python -m deputyguard.admin grant <workspace-id> <sign-in> <technician|viewer|reviewer|compliance|legal|auditor|security>
    python -m deputyguard.admin revoke <workspace-id> <sign-in>
    python -m deputyguard.admin practice <workspace-id> [small_business|insurer|adviser|healthcare|utility]
    python -m deputyguard.admin source <workspace-id> <connector> <file.json>

A reviewer reads the workspace and decides what someone else asked for. A reviewer takes none of
the plan's places, so a one-person workspace can have one. This is the only way a plan changes: no
REST route and no MCP tool reaches it, so nothing a caller sends can choose a plan. A membership
also changes from the console, where a workspace's own IT operator adds or removes a local stand-in
on the People page: the same record, held to the same plan limit, and nothing is sent to anybody.
Plans are synthetic records: nothing is charged, and a plan change deletes, hides and rewrites nothing.

``practice`` loads invented practice sources into an empty operator workspace, so that its own people can
practise the workflows. It loads what the workspace said it is (a studio, an insurer, an investment adviser, a
healthcare provider or a utility) and never guesses: a workspace that has not said is asked to, or the kind is
named on the command. Every record in them is invented. It queries nothing: the sources are fixtures that live
in this package.

``source`` sets what a connector's scripted source answers in one operator workspace, from a JSON file on
this computer (see ``samples/source-*.json``). It is the only way a scripted source changes: no request can
say what a source holds, so nothing a caller sends can become a reading. It connects nothing and reads
nothing by itself.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

import json
from pathlib import Path

from . import accounts
from . import connectors
from . import industry_fixture
from .ext import industry
from .errors import ServiceError
from .runtime import clock, data_url
from .store import Store

USAGE = __doc__.split("\n\n")[1]


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    store = Store(data_url())
    now = (clock() or (lambda: datetime.now(timezone.utc)))()
    try:
        if args == ["workspaces"]:
            for tenant_id in store.tenant_ids():
                tenant = store.tenant(tenant_id)
                members = ", ".join(f"{key} ({role})" for key, role in sorted(store.members(tenant_id).items()))
                print(f"{tenant.id}  {tenant.edition:<12}  {tenant.label}  [{members}]")
            if not store.tenant_ids():
                print("No operator workspace yet. Create one in the console first.")
        elif len(args) == 3 and args[0] == "plan":
            accounts.set_plan(store, args[1], args[2], now=now)
            print(f"{args[1]} is now on the {args[2]} plan. Nothing was deleted or hidden.")
        elif len(args) == 4 and args[0] == "grant":
            accounts.seed_operators(store)
            accounts.grant(store, args[1], args[2], args[3], actor="fixture", now=now)
            print(f"{args[2]} is now a {args[3]} of {args[1]}.")
        elif len(args) == 3 and args[0] == "revoke":
            accounts.revoke(store, args[1], args[2], actor="fixture", now=now)
            print(f"{args[2]} is no longer a member of {args[1]}.")
        elif len(args) in (2, 3) and args[0] == "practice":
            kind = industry_fixture.practice(store, args[1], now, args[2] if len(args) == 3 else None)
            print(f"{args[1]} now holds practice sources for {industry.article(kind)}. Every record in them is "
                  "invented, and no examination, matter, route or rule set was created.")
        elif len(args) == 4 and args[0] == "source":
            path = Path(args[3])
            if not path.is_file() or path.stat().st_size > 1_048_576:
                raise ValueError("the scripted source must be a JSON file of at most 1 MiB")
            connectors.load_source(store, args[1], args[2], json.loads(path.read_text(encoding="utf-8")), at=now,
                                   actor="local_command")
            print(f"{args[2]} in {args[1]} now answers from {path.name}. Nothing was connected or read: connect "
                  "it and ask it to read in the console.")
        else:
            print(USAGE, file=sys.stderr)
            return 2
    except (ValueError, KeyError, ServiceError) as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
