"""A row of the workbench that somebody hands over, puts off or comments on (QUE-5).

Three small records about a row, never about the thing the row asks for:

* **reassigned**: one of the people who hold the role takes it. Only a member whose own workbench asks the same of
  them can be chosen, so a hand-over gives nobody a right they did not have;
* **snoozed**: the reader puts it off until a date, with a reason. It is personal: nobody else's list changes. A
  legal deadline, anything a hold touches and anything overdue cannot be put off, and a snooze stops counting the
  moment one of those becomes true. The due date is never changed, and a snooze never outlasts it;
* **commented on**: a line for whoever else has the same row.

Each is kept in the row's history with who did it and when. A row is known only by whoever has it on their own
workbench, so nothing here tells a reader about a row they could not already see. Nobody is notified.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..authz import AuthContext, context_for_principal
from ..domain import iso
from ..errors import CaseRefused, Forbidden, InvalidRequest, NotFound
from ..opkit import Operation, Param
from .workbench import _date_words

KINDS = ("item_assigned", "item_snoozed", "item_commented")
BY_NAME = ("supply", "exception_answer", "acceptance")
LONGEST = 90                            # days a row can be put off for


class Items:
    """Mixed into the package's service."""

    def _item_events(self, tenant_id: str) -> dict[str, list]:
        found: dict[str, list] = {}
        for kind in KINDS:
            for event in self.store.events(tenant_id, kind):
                found.setdefault(event.subject, []).append(event)
        for events in found.values():
            events.sort(key=lambda e: e.seq)
        return found

    @staticmethod
    def _stays(row: dict, today: date) -> str | None:
        """Why this row cannot be put off, or None."""
        if row["legal"]:
            return "A legal deadline cannot be put off."
        if row["held"]:
            return "Something a hold touches cannot be put off."
        if row["due"] and row["due"][:10] < today.isoformat():
            return "It is overdue, so it cannot be put off."
        return None

    def _taken(self, tenant_id: str, events: list) -> dict | None:
        """Who took it over last, while they are still here in the role they had."""
        last = next((e for e in reversed(events) if e.kind == "item_assigned"), None)
        if last is None or self.store.members(tenant_id).get(last.payload["to"]) != last.payload["role"]:
            return None
        return {"to": last.payload["to"], "name": self.ws.ext("base").who(tenant_id, last.payload["to"], last.payload["to_name"]),
                "reason": last.payload["reason"], "by_says": self.ws.ext("base").who(tenant_id, last.actor, last.actor_name)}

    def overlay(self, ctx: AuthContext, tenant, rows: list[dict], now) -> None:
        """Lay what was recorded over the rows, before anything is counted."""
        held = {} if tenant.synthetic else self._item_events(tenant.id)
        today = now.date()
        for row in rows:
            events = held.get(row["id"], [])
            open_ = not tenant.synthetic and row["object"]["type"] != "workspace"
            taken = self._taken(tenant.id, events) if events else None
            yours = bool(row["mine"])              # what this row asks of the reader before anything was laid over it
            if taken and row["mine"]:
                row["actor"] = {"key": None, "role": row["actor"].get("role"), "person": True, "says": taken["name"]}
                row["mine"] = taken["to"] == ctx.principal
            nap = next((e for e in reversed(events) if e.kind == "item_snoozed" and e.actor == ctx.principal), None)
            snoozed = None
            if nap is not None and nap.payload["until"] and nap.payload["until"] > today.isoformat() \
                    and self._stays(row, today) is None and row["mine"]:
                snoozed = {"until": nap.payload["until"], "reason": nap.payload["reason"], "at": iso(nap.at)}
                row["mine"], row["watch"] = False, True
            row["item"] = {
                "can": {"comment": open_, "reassign": open_ and bool(row["mine"]),
                        "snooze": open_ and bool(row["mine"]) and self._stays(row, today) is None, "wake": snoozed is not None},
                "why_not_snooze": self._stays(row, today) if open_ and row["mine"] else None, "snoozed": snoozed, "yours": yours,
                "assigned": taken, "comments": sum(1 for e in events if e.kind == "item_commented")}

    # -- one row --

    @staticmethod
    def _holds(row: dict) -> bool:
        return bool(row["mine"] or row["item"]["snoozed"])

    def _item_row(self, ctx: AuthContext, item) -> tuple:
        """The row as it is on the caller's own workbench. A row they do not have is not there for them."""
        tenant = self.inv.view(ctx).tenant
        rows = self.ws.ext("workbench").own_rows(ctx) if isinstance(item, str) else []
        row = next((r for r in rows if r["id"] == item), None)
        if row is None:
            raise NotFound()
        return tenant, row

    def _others(self, ctx: AuthContext, tenant, row: dict) -> list[dict]:
        """The other members whose own workbench asks the same of them."""
        out = []
        for key in sorted(self.store.members(tenant.id)):
            if key == ctx.principal:
                continue
            theirs = context_for_principal(self.store, key, "rest", tenant.id)
            if theirs is None or not any(r["id"] == row["id"] and r["item"]["yours"] for r in self.ws.ext("workbench").own_rows(theirs)):
                continue
            out.append({"key": key, "says": self.ws.ext("base").person(tenant.id, key).says})
        return out

    def item_get(self, ctx: AuthContext, item: str):
        from .casework import Answer
        tenant, row = self._item_row(ctx, item)
        events = [] if tenant.synthetic else self._item_events(tenant.id).get(row["id"], [])
        base = self.ws.ext("base")
        history = []
        for e in events:
            p = e.payload
            text = (f"Handed to {base.who(tenant.id, p['to'], p['to_name'])}: {p['reason']}" if e.kind == "item_assigned" else
                    f"Comment: {p['text']}" if e.kind == "item_commented" else
                    f"Put off until {_date_words(p['until'])} on their own list: {p['reason']}" if p["until"] else
                    "Put back on their own list")
            history.append({"at": iso(e.at), "by_says": base.who(tenant.id, e.actor, e.actor_name), "kind": e.kind[5:], "text": text})
        others = self._others(ctx, tenant, row) if self._holds(row) and not tenant.synthetic else []
        by_name = row["ask_key"] in BY_NAME
        return Answer(item=row["id"], ask=row["ask"], due=row["due"], history=history, people=others,
                      longest=LONGEST, nobody=None if others or not self._holds(row) else
                      "It is asked of you by name. Whoever asked can ask somebody else." if by_name else
                      "Nobody else here has this to do. An IT operator adds a second person in the role under Members.",
                      says="Kept with this row. Nobody is notified, and what the row asks for is unchanged.")

    def _keep(self, ctx: AuthContext, item: str, kind: str, payload: dict):
        self.store.append_event(ctx.tenant_id, kind, subject=item, actor=ctx.principal, at=self.inv.clock(), payload=payload)
        return self.item_get(ctx, item)

    def item_reassign(self, ctx: AuthContext, item: str, to: str, reason: str):
        tenant, row = self._item_row(ctx, item)
        self._own(self.inv.view(ctx))
        why = self.ws.typed_text(reason, "reason", 300)
        if not self._holds(row):
            raise Forbidden()
        if to not in {p["key"] for p in self._others(ctx, tenant, row)}:
            raise InvalidRequest("Choose somebody here whose own workbench asks this of them.")
        person = self.ws.ext("base").person(tenant.id, to)
        return self._keep(ctx, item, "item_assigned", {"item": item, "to": to, "to_name": person.name, "reason": why,
                                                       "role": self.store.members(tenant.id)[to]})

    def item_snooze(self, ctx: AuthContext, item: str, until: str | None = None, reason: str | None = None):
        """Put a row off until a date, for the caller alone. With no date, put it back."""
        _, row = self._item_row(ctx, item)
        self._own(self.inv.view(ctx))
        if not self._holds(row):
            raise Forbidden()
        if until is None:
            return self._keep(ctx, item, "item_snoozed", {"item": item, "until": None, "reason": None})
        today = self.inv.clock().date()
        stays = self._stays(row, today)
        if stays:
            raise CaseRefused("cannot_snooze", stays)
        chosen = self.ws.future_date(until, "until")
        why = self.ws.typed_text(reason, "reason", 300)
        if chosen > (today + timedelta(days=LONGEST)).isoformat():
            raise InvalidRequest(f"Put it off for at most {LONGEST} days.")
        if row["due"] and chosen > row["due"][:10]:
            raise InvalidRequest("That is after its due date. Choose the due date or a day before it.")
        return self._keep(ctx, item, "item_snoozed", {"item": item, "until": chosen, "reason": why})

    def item_comment(self, ctx: AuthContext, item: str, text: str):
        self._item_row(ctx, item)
        self._own(self.inv.view(ctx))
        return self._keep(ctx, item, "item_commented", {"item": item, "text": self.ws.typed_text(text, "comment", 300)})


def operations(call) -> tuple[Operation, ...]:
    item = Param("item", "The row's identifier, as workbench_get gives it.", required=True, max_length=200)
    note = " Only for a row on the caller's own workbench. Nobody is notified and the due date never changes."
    return (
        Operation(name="workbench_item", path="/v1/workbench/item", permission="inventory.read", title="Read one row's history",
                  description="Who handed a row over, put it off or commented on it, and who else could take it." + note,
                  call=call("item_get"), params=(item,)),
        Operation(name="workbench_item_reassign", path="/v1/workbench/items/reassignment", permission="inventory.read",
                  method="POST", own_only=True, title="Hand a row to somebody else in the role",
                  description="The person chosen must already have the same row to do, so nobody gains a right by it." + note,
                  call=call("item_reassign"),
                  params=(item, Param("to", "The member's sign-in key.", required=True, max_length=120),
                          Param("reason", "Why it is handed over.", required=True, max_length=300))),
        Operation(name="workbench_item_snooze", path="/v1/workbench/items/snooze", permission="inventory.read", method="POST", own_only=True,
                  title="Put a row off until a date",
                  description="For the caller alone, with a reason. Refused for a legal deadline, for anything a hold touches "
                              "and for anything overdue. Left without a date it puts the row back." + note,
                  call=call("item_snooze"),
                  params=(item, Param("until", "The day it comes back (YYYY-MM-DD).", max_length=10),
                          Param("reason", "Why it can wait.", max_length=300))),
        Operation(name="workbench_item_comment", path="/v1/workbench/items/comments", permission="inventory.read", method="POST", own_only=True,
                  title="Comment on a row", description="One line for whoever else has the same row." + note,
                  call=call("item_comment"), params=(item, Param("text", "The comment.", required=True, max_length=300))),
    )
