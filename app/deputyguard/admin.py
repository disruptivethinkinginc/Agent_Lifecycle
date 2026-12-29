"""Server-side fixture commands for operator workspaces. Run on the machine that holds the data file.

    python -m deputyguard.admin workspaces
    python -m deputyguard.admin plan <workspace-id> <Free|Essentials|Professional|Premium>
    python -m deputyguard.admin grant <workspace-id> <sign-in> <technician|viewer|reviewer|compliance|legal|auditor|security>
    python -m deputyguard.admin revoke <workspace-id> <sign-in>
    python -m deputyguard.admin practice <workspace-id>

A reviewer reads the workspace and decides what someone else asked for. A reviewer takes none of
the plan's places, so a one-person workspace can have one. These are the only way a plan or a
membership changes. No REST route and no MCP tool reaches them,
so nothing a caller sends can choose a plan or add a person to a workspace. Plans are synthetic
records: nothing is charged, and a plan change deletes, hides and rewrites nothing.

``practice`` loads the synthetic insurer's sources into an empty operator workspace, so that its own
compliance officer, counsel and auditor can practise the regulated workflows. Every record in them is
invented. It queries nothing: the two collections read fixtures that live in this package.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from . import accounts
from . import regulated_fixture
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
        elif len(args) == 2 and args[0] == "practice":
            regulated_fixture.seed_workspace(store, args[1], now)
            print(f"{args[1]} now holds the synthetic insurer's sources. Every record in them is invented, and "
                  "no examination, matter or route was created.")
        else:
            print(USAGE, file=sys.stderr)
            return 2
    except (ValueError, ServiceError) as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
