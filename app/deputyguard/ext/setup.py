"""Setting a workspace up and keeping its inventory: gap package ``setup``.

What a person needs to get lists in and to read what came of them: where a file comes from, what was left out,
one account of the counts, AI or not for every system, how much is covered, how each source's data arrived, and
the workspace's own rules about files and signals.

Everything here reads fixtures or what a member recorded. A "schedule" runs only when a person asks for what is
due; a "connection" is a scripted stand-in; nothing reaches another system. A person's word is recorded as
theirs and is never a verified reading.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict

from .. import accounts, csvio, entitlements
from ..analysis import SENSITIVE
from ..authz import AuthContext
from ..catalog import default_catalog
from ..domain import iso, parse_timestamp
from ..errors import CaseRefused, Conflict, InvalidRequest, NotFound
from ..ingest import ImportRejected, import_run
from ..opkit import Operation, Param, Setting
from ..service import valid_id
from . import setup_guides

NAME = "setup"
GRANTS: dict[str, frozenset[str]] = {
    "technician": frozenset({"ai.classify", "scope.mark", "signals.manage"}),
    "compliance": frozenset({"ai.classify"}),
    "risk": frozenset({"ai.classify"}),
    "security": frozenset({"scope.mark"}),
    "steward": frozenset({"scope.mark"}),
}


def _switch(value) -> str:
    if value not in ("on", "off"):
        raise InvalidRequest("file_only must be on or off.")
    return value


def _days(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (value == 0 or 7 <= value <= 730):
        raise InvalidRequest("signal_retention_days must be 0 (no rule) or between 7 and 730.")
    return value


def _group(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 20:
        raise InvalidRequest("signal_min_group must be between 0 (no rule) and 20.")
    return value


SETTINGS: tuple[Setting, ...] = (
    Setting("file_only", "on: this workspace takes files only. Every connection is refused and none can be made "
                         "or read until this is turned off again. off: connections may be made where the plan "
                         "includes them.", _switch, default="off"),
    Setting("signal_retention_days", "How many days an AI-use signal is shown and counted for. 0 keeps no rule. "
                                     "Nothing is deleted: an older signal is left out of every count and said so.",
            _days, default=0, type="integer"),
    Setting("signal_min_group", "The smallest group of computers a signal count is shown for. A smaller group is "
                                "shown as fewer than this number, so that a count never points at one person. "
                                "0 keeps no rule.", _group, default=0, type="integer"),
)

MARKS = {
    "sensitive": "Sensitive: handle what is written about it with care.",
    "out_of_scope": "Out of scope: kept on the list and left out of reviews and counts of what needs work.",
    "operational_technology": "Operational technology: it runs plant or equipment. Nothing here proposes to "
                              "switch it off.",
}
ANSWERS = {"ai": "AI", "not_ai": "Not AI", "not_sure": "Not sure yet"}
KINDS = {
    "automation": ("Automation", "A scheduled job, flow or script that runs without a person starting it each "
                                 "time. It may or may not use AI."),
    "agent": ("Agent", "A system that chooses its own next step and can act through the tools it was given."),
    "tool": ("AI tool", "An AI product the business relies on, put on your list by a person."),
    "unclassified": ("Type not stated", "A system whose type no source and no person has stated."),
    "ai_app": ("AI app on computers", "An application with AI features that a computer list or an application "
                                      "summary names. It is counted from software lists. It is not a system on "
                                      "your list until somebody adds it."),
}
SIGNS = {
    "agent_candidate": ("agent_seen", "Seen running as an agent"),
    "ai_use_observed": ("model_called", "Seen calling an AI model"),
    "potential_ai_use": ("could_call", "Could call an AI model"),
    "ai_capable": ("could_call", "Could call an AI model"),
    "unknown": ("no_sign", "No sign of AI seen"),
}
SIGN_ORDER = ("model_called", "agent_seen", "could_call", "listed_ai", "no_sign")
SIGN_SAYS = {
    "model_called": "Seen calling an AI model", "agent_seen": "Seen running as an agent",
    "could_call": "Could call an AI model", "listed_ai": "Listed as AI, no sign seen",
    "no_sign": "No sign of AI seen",
}
STATUS_SAYS = {"fresh": "Current", "stale": "Out of date", "degraded": "Latest import incomplete",
               "never_collected": "Nothing imported yet", "not_connected": "Not connected"}
REASON_SAYS = {
    "watermark_lag": "No complete import arrived inside the time this source is expected to refresh.",
    "declared_incomplete": "The latest import was marked as not being the whole list.",
    "row_count_mismatch": "The latest import held a different number of rows than it said it would.",
    "partition_missing": "A part of this source that is expected was not in the latest import.",
    "rows_quarantined": "Some rows of the latest import could not be read and were set aside.",
    "sentinel_missing": "The latest import did not carry its closing marker, so it may have been cut short.",
    "run_manifest_conflict": "The same import arrived twice with different contents.",
    "source_unreachable": "The source did not answer.", "access_denied": "The source refused the read.",
    "page_missing": "A page of the read did not arrive.",
    "cursor_stale": "The source no longer honoured the place the read had reached.",
    "cursor_repeated": "The source handed back a place it had already given.",
    "schema_changed": "The source's listing changed and has not been approved.",
}
# What no source in this build can show, whatever is connected. Said wherever coverage is summarised.
NO_SOURCE_FOR = (
    "Personal and unmanaged computers and phones.",
    "AI features inside software you already buy, when a supplier turns them on.",
    "AI websites that staff use in a browser, with nothing installed.",
    "AI that your suppliers use on your information.",
    "Anything an export leaves out: a list shows what its system chose to list.",
)
STOP_AFTER, MAX_BACKOFF_HOURS = 5, 24
FIELDS_TAKEN = {
    fmt: sorted(model.model_fields) for fmt, model in csvio.ROW_MODELS.items()
}


class Page(BaseModel):
    """A plain answer. Each field is named where it is built."""

    model_config = ConfigDict(extra="allow")


def name_key(name: str) -> str:
    """A key worked out from a name. The same rule runs in the browser for a file that has no key column."""
    plain = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(name)).lower()).strip()
    code = 0x811C9DC5
    for ch in plain:
        code = ((code ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    tail = f"{code:08x}"[:6]
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].rstrip("-")
    return f"{csvio.NAME_KEY}{slug}-{tail}" if slug else f"{csvio.NAME_KEY}{tail}"


def by_name(identifier: str | None) -> bool:
    return bool(identifier) and identifier.startswith(csvio.NAME_KEY)


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _join(parts: list[str]) -> str:
    parts = [p for p in parts if p]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def coverage_says(expected: int, connected: int, current: int) -> str:
    """The one sentence about coverage, for the header, the workbench, the brief, Settings and Inventory (INF-3)."""
    if not expected:
        return "No source is expected yet"
    return f"{connected} of {_n(expected, 'expected source')} connected, " + (
        "none current" if not current else "all current" if current == connected else f"{current} current")



def _are(count: int) -> str:
    return "is" if count == 1 else "are"


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    # -- shared helpers --

    @property
    def store(self):
        return self.inv.store

    @property
    def base(self):
        return self.ws.ext("base")

    def _own(self, ctx: AuthContext, permission: str):
        """Open a workspace for a write of this package. A sample workspace is read-only whoever asks."""
        view, an = self.ws._open(ctx, permission)
        if view.tenant.synthetic:
            raise NotFound()
        return view, an

    def _latest(self, tenant_id: str, kind: str) -> dict[str, Any]:
        """The newest event of one kind for each subject."""
        return {event.subject: event for event in self.store.events(tenant_id, kind)}

    @staticmethod
    def _subject(agent) -> str:
        return agent.key or agent.id

    @staticmethod
    def _text(value, name: str, limit: int, *, required: bool = True) -> str | None:
        if value is None and not required:
            return None
        if not isinstance(value, str) or any(unicodedata.category(ch).startswith("C") for ch in value):
            raise InvalidRequest(f"{name} must be one line of text.")
        text = value.strip()
        if not text and not required:
            return None
        if not 1 <= len(text) <= limit:
            raise InvalidRequest(f'Fill in "{name.replace("_", " ")}" with 1 to {limit} characters.')
        return text

    # -- G-012: names beside device codes --

    def device_labels(self, tenant_id: str) -> dict[str, dict]:
        """The name and main user a computer list gave for each device code, newest file last."""
        labels: dict[str, dict] = {}
        for event in self.store.events(tenant_id, "device_labels"):
            for device, label in event.payload["labels"].items():
                labels[device] = {**labels.get(device, {}), **label}
        return labels

    def people_uses(self, ctx: AuthContext) -> Page:
        """Who uses what: the applications on each computer, under the main user the computer list names."""
        view, _ = self.ws._open(ctx)
        labels = self.device_labels(view.tenant.id)
        by_device: dict[str, list[dict]] = {}
        for product in self.ws._visible_products(view):
            for install in product.installations:
                if install.active and view.node_visible(install.device_id):
                    device = view.p.nodes[install.device_id].native.id
                    by_device.setdefault(device, []).append(
                        {"product_id": product.id, "name": product.name, "ai": product.ai_capable})
        people: dict[str, dict] = {}
        unnamed = 0
        for device, apps in sorted(by_device.items()):
            label = labels.get(device, {})
            user = label.get("user")
            if not user:
                unnamed += 1
                continue
            entry = people.setdefault(user, {"user": user, "computers": [], "apps": {}})
            entry["computers"].append({"device": device, "name": label.get("name")})
            for app in apps:
                entry["apps"][app["product_id"]] = app
        rows = []
        for user, entry in sorted(people.items(), key=lambda item: item[0].casefold()):
            apps = sorted(entry["apps"].values(), key=lambda a: (not a["ai"], a["name"].casefold()))
            rows.append({"user": user, "computers": entry["computers"], "apps": apps,
                         "ai_apps": sum(1 for a in apps if a["ai"])})
        says = ("Names are the main user each computer list gives for a computer. They are not matched to the "
                "staff list, and installed is not the same as used.")
        if unnamed:
            says += f" {_n(unnamed, 'computer')} in the lists {'has' if unnamed == 1 else 'have'} no main user named."
        if not by_device:
            says = "No computer list has been imported, so there is nothing to show by person."
        return Page(people=rows, computers=len(by_device), computers_without_user=unnamed, says=says)

    # -- G-013: what was left out at import --

    def _ai_apps(self, rows) -> list[dict]:
        """Catalog AI products among rows a choice left out, with how many computers each was on."""
        catalog = default_catalog()
        found: dict[str, set] = {}
        for row in rows:
            product = row.get("product") if isinstance(row, dict) else getattr(row, "product", None)
            publisher = row.get("publisher") if isinstance(row, dict) else getattr(row, "publisher", None)
            device = row.get("device_id") if isinstance(row, dict) else getattr(row, "device_id", None)
            if not isinstance(product, str) or not product.strip() or len(product) > 300:
                continue
            match = catalog.match(product, publisher if isinstance(publisher, str) else None)
            if match.ai_capable:
                found.setdefault(match.entry.name, set()).add(device if isinstance(device, str) else len(found))
        return [{"name": name, "computers": len(devices)} for name, devices in sorted(found.items())]

    def after_import(self, ctx: AuthContext, scope_key: str, format_id: str, run_id: str, typed: list, at: str,
                     left=()) -> None:
        """Keep what an import says beside its rows: who sent it, names for device codes, and what was left out."""
        tenant_id, now = ctx.tenant_id, self.inv.clock()
        self.store.append_event(tenant_id, "import_by", subject=scope_key, actor=ctx.principal, at=now,
                                payload={"run_id": run_id, "format": format_id, "collected_at": at})
        if format_id == "device_software":
            labels: dict[str, dict] = {}
            for row in typed:
                label = {k: v for k, v in (("name", row.device_name), ("user", row.user)) if v}
                if label:
                    labels[row.device_id] = {**labels.get(row.device_id, {}), **label}
            held = self.device_labels(tenant_id)
            fresh = {device: label for device, label in labels.items()
                     if any(held.get(device, {}).get(k) != v for k, v in label.items())}
            if fresh:
                self.store.append_event(tenant_id, "device_labels", subject=scope_key, actor=ctx.principal, at=now,
                                        payload={"run_id": run_id, "labels": fresh})
        if format_id == "asset_register":
            self.ws.ext("inventory").placed_from_list(ctx, typed)
        left = list(left)
        if not left:
            return
        payload: dict[str, Any] = {"run_id": run_id, "format": format_id, "collected_at": at, "reason": "plan_limit"}
        if format_id == "device_software":
            payload.update(measure="devices", left=len({row.device_id for row in left}), ai_apps=self._ai_apps(left))
        else:
            names = list(dict.fromkeys(getattr(row, "name", None) or row.asset_key for row in left))
            payload.update(measure="assets", left=len({row.asset_key for row in left}), names=names[:20],
                           names_omitted=max(0, len(names) - 20))
        self.store.append_event(tenant_id, "import_left_out", subject=scope_key, actor=ctx.principal, at=now,
                                payload=payload)

    def note_refused(self, ctx: AuthContext, format_id: str, rows) -> None:
        """A whole list the plan turned away. Nothing of it is stored but this note: how long it was and which
        AI apps the catalog recognises in it."""
        self.store.append_event(
            ctx.tenant_id, "import_left_out", subject=accounts.SOURCES[format_id]["key"], actor=ctx.principal,
            at=self.inv.clock(), payload={
                "format": format_id, "reason": "one_list", "measure": "list",
                "left": len(rows) if isinstance(rows, list) else 0,
                "ai_apps": self._ai_apps(rows if isinstance(rows, list) else [])})

    def _left_out(self, view) -> list[dict]:
        tenant = view.tenant
        notes: dict[str, Any] = {}
        refused: dict[str, Any] = {}
        for event in self.store.events(tenant.id, "import_left_out"):
            if event.payload["reason"] == "one_list":
                refused[event.subject] = event
            else:
                notes[event.payload["run_id"]] = event
        items = []
        for cover in self.ws._latest_coverage(view):
            if cover["kept"] >= cover["in_file"] or tenant.scope(cover["scope"]) is None:
                continue
            note = notes.get(cover["run_id"])
            rest = cover["in_file"] - cover["kept"]
            noun = ("computer", "computers") if cover["measure"] == "devices" else ("system", "systems")
            says = (f"{_n(rest, *noun)} of the {cover['in_file']} in the latest file "
                    f"{'was' if rest == 1 else 'were'} left out because of the plan's limit, and "
                    f"{_are(rest)} not assessed.")
            apps = note.payload.get("ai_apps", []) if note else []
            names = note.payload.get("names", []) if note else []
            if apps:
                says += " On them the file named " + _join(
                    [f"{a['name']} ({_n(a['computers'], 'computer')})" for a in apps]) + "."
            elif note and cover["measure"] == "devices":
                says += " The file named no AI app the catalog recognises on them."
            items.append({
                "source": view.source(cover["scope"]).model_dump(), "format": note.payload["format"] if note else None,
                "measure": cover["measure"], "in_file": cover["in_file"], "kept": cover["kept"], "left": rest,
                "ai_apps": apps, "names": names, "names_omitted": note.payload.get("names_omitted", 0) if note else 0,
                "collected_at": cover["collected_at"], "reason": "plan_limit", "says": says,
                "recorded": self.base.recorded(tenant.id, note).model_dump() if note else None})
        for key, event in sorted(refused.items()):
            if tenant.scope(key) is not None:
                continue                      # the list was imported since: nothing is left out any more
            apps = event.payload["ai_apps"]
            label = accounts.SOURCES[event.payload["format"]]["label"]
            says = (f"A list was turned away because the plan keeps one list of that kind: {label}, "
                    f"{_n(event.payload['left'], 'row')}. Nothing in it was stored.")
            if apps:
                says += " It named " + _join([a["name"] for a in apps]) + "."
            items.append({"source": None, "format": event.payload["format"], "measure": "list", "in_file": None,
                          "kept": 0, "left": event.payload["left"], "ai_apps": apps, "names": [], "names_omitted": 0,
                          "collected_at": None, "reason": "one_list", "says": says,
                          "recorded": self.base.recorded(tenant.id, event).model_dump()})
        return items

    def left_out(self, ctx: AuthContext) -> Page:
        view, _ = self.ws._open(ctx)
        items = self._left_out(view)
        return Page(items=items, says=(
            "Nothing was left out at import." if not items else
            "Left out means not in this workspace and not assessed. It does not mean clean. Importing the whole "
            "list, on a plan that covers it, clears the line."))

    # -- G-009: where each list comes from --

    def guides(self, ctx: AuthContext) -> Page:
        return Page(notice=setup_guides.UNCHECKED, guides=[dict(guide) for guide in setup_guides.GUIDES])

    # -- G-017, G-019: plans side by side --

    def plans(self, ctx: AuthContext) -> Page:
        view = self.inv.view(ctx)
        body = entitlements.comparison(view.tenant.edition)
        body["usage"] = self.ws._usage(view) if ctx.allows("inventory.read") else None
        return Page(**body)

    # -- G-011: typing a tool, a person or a leaving date --

    def _typed_run(self, ctx: AuthContext, tenant, observation: dict | list[dict], at: str, what: dict) -> None:
        tenant = accounts.ensure_typed_source(self.store, tenant)
        scope = tenant.scope(accounts.TYPED_SOURCE["key"])
        run_id = csvio.run_identity(scope.key, "typed", at, True, [what])
        rows = observation if isinstance(observation, list) else [observation]
        rows = [{"spec": "deputyguard.observation/1", "event_id": f"{run_id}:t:{n}", "event_version": 1,
                 "occurred_at": at, **{k: v for k, v in row.items() if v is not None}} for n, row in enumerate(rows, 1)]
        envelope = {"manifest": {"spec": "deputyguard.run/1", "run_id": run_id, "scope": scope.key,
                                 "collector_version": "typed-entry-1", "started_at": at, "ended_at": at,
                                 "watermark": at, "observed_partitions": list(scope.expected_partitions), "pages": 1,
                                 "rows": len(rows), "complete": True, "reason_codes": []},
                    "observations": rows}
        try:
            report = import_run(self.store, tenant.id, envelope, received_at=self.inv.clock())
        except ImportRejected as error:
            raise InvalidRequest(f"That could not be recorded: {error.code}.") from None
        if report.accepted != len(rows):
            raise InvalidRequest("That could not be recorded. Check each value and try again.")
        self.ws.requests.after_import(ctx)
        self.store.append_event(tenant.id, "typed_entry", subject=what["key"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"what": what["what"], "run_id": run_id})

    def typed_tool(self, ctx: AuthContext, name: str, type: str = "tool", purpose: str | None = None,
                   owner_id: str | None = None) -> Page:
        """Put one system on the list by typing it. Its key is worked out from its name."""
        view, an = self._own(ctx, "inventory.import")
        name = self._text(name, "name", 120)
        purpose = self._text(purpose, "purpose", 300, required=False)
        if type not in ("tool", "automation", "agent"):
            raise InvalidRequest("type must be tool, automation or agent.")
        key = name_key(name)
        registered = self.ws._registered(view)
        if any(a.key == key for a in registered):
            raise Conflict("Something with exactly this name is already on your list. Open it to change it.")
        cap = entitlements.limit(view.tenant.edition, "tracked_agents")
        if cap is not None and len(registered) >= cap:
            raise entitlements.exceeded(
                view.tenant.edition, "tracked_agents",
                f"This workspace tracks {len(registered)} systems and the {view.tenant.edition} plan covers {cap}. "
                "Nothing was added.", already=len(registered))
        owner = self.ws.person_on_roster(view, an, owner_id) if owner_id is not None else None
        at = iso(self.inv.clock())
        self._typed_run(ctx, view.tenant, {
            "kind": "agent_declared", "agent_key": key, "display_name": name, "purpose": purpose, "asset_type": type,
            "business_owner": owner.display_name if owner else None,
            "business_owner_ref": owner.person_id if owner else None, "lifecycle": "active",
            "risk_class": "unclassified"}, at, {"what": "tool", "key": key, "name": name, "type": type})
        after = self.inv.view(ctx)
        agent = next(a for a in after.agents() if a.key == key)
        return Page(status="recorded", asset={"id": agent.id, "key": key, "name": name, "type": type},
                    says=f"{name} is on your list, typed in by {self.base.who(view.tenant.id, ctx.principal)}. "
                         "No source has confirmed it: it is what a person entered.")

    def _person(self, view, person_id: str):
        person = next((p for p in self.ws._visible_people(view) if p.id == person_id), None) \
            if valid_id(person_id, "per") else None
        if person is None:
            raise NotFound()
        return person

    def typed_person(self, ctx: AuthContext, name: str, team: str | None = None) -> Page:
        """Add one person who is on no staff list yet. They are identified by their name."""
        view, an = self._own(ctx, "inventory.import")
        name = self._text(name, "name", 120)
        team = self._text(team, "team", 80, required=False)
        key = name_key(name)
        if an.namesakes(name) or any(p.person_id == key for p in self.ws._visible_people(view)):
            raise Conflict("Somebody with exactly this name is already listed. Two people with the same name "
                           "cannot be told apart without a staff number.")
        at = iso(self.inv.clock())
        self._typed_run(ctx, view.tenant, {"kind": "person_listed", "person_id": key, "display_name": name,
                                           "status": "active", "team": team}, at,
                        {"what": "person", "key": key, "name": name})
        person = next(p for p in self.ws._visible_people(self.inv.view(ctx)) if p.person_id == key)
        return Page(status="recorded", person={"id": person.id, "person_id": key, "name": name, "team": team},
                    says=f"{name} was added, typed in by {self.base.who(view.tenant.id, ctx.principal)}, and is "
                         "identified by name. A staff list that names them later takes over.")

    def typed_leaving(self, ctx: AuthContext, person_id: str, end_date: str) -> Page:
        """Record the day a person leaves, without importing the staff list again."""
        view, an = self._own(ctx, "inventory.import")
        person = self._person(view, person_id)
        if not isinstance(end_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_date):
            raise InvalidRequest("end_date must be a date such as 2027-01-31.")
        try:
            parse_timestamp(end_date + "T00:00:00Z")
        except ValueError:
            raise InvalidRequest("end_date must be a real date.") from None
        at = iso(self.inv.clock())
        self._typed_run(ctx, view.tenant, {
            "kind": "person_listed", "person_id": person.person_id, "display_name": person.display_name,
            "status": person.status if person.status in ("active", "on_leave", "departed") else "active",
            "team": person.team, "end_date": end_date}, at,
            {"what": "leaving", "key": person.person_id, "end_date": end_date})
        after_view = self.inv.view(ctx)
        after = self._person(after_view, person.id)
        state = self.ws.analysis(after_view).person_state(after)
        return Page(status="recorded",
                    person={"id": after.id, "name": after.display_name, "end_date": after.end_date, "state": state},
                    says=f"{after.display_name}'s last day is recorded as {end_date}, typed in by "
                         f"{self.base.who(view.tenant.id, ctx.principal)}. A newer staff list has the last word.")

    # -- G-028: owners for applications --

    def product_owners(self, view) -> dict[str, dict]:
        """For each application somebody was named for: who, and whether they are still on the staff list."""
        held = self._latest(view.tenant.id, "product_owner_set")
        if not held:
            return {}
        an = self.ws.analysis(view)
        people = {p.person_id: p for p in self.ws._visible_people(view)}
        owners = {}
        for product in self.ws._visible_products(view):
            event = held.get(product.key)
            if event is None or not event.payload.get("person_id"):
                continue
            person = people.get(event.payload["person_id"])
            owners[product.id] = {
                "person_id": person.id if person else None,
                "name": person.display_name if person else None,
                "state": an.person_state(person) if person else "not_on_roster",
                "recorded": self.base.recorded(view.tenant.id, event).model_dump()}
        return owners

    def product_owners_set(self, ctx: AuthContext, products: list, owner_id: str | None = None) -> Page:
        """Name one person as the owner of one or more applications, or clear the owner with no owner_id."""
        view, an = self._own(ctx, "ownership.assign")
        if not products or len(set(products)) != len(products):
            raise InvalidRequest("products must name at least one application, each once.")
        visible = {p.id: p for p in self.ws._visible_products(view)}
        chosen = [visible.get(pid) if valid_id(pid, "prd") else None for pid in products]
        if any(p is None for p in chosen):
            raise NotFound()
        person = self.ws.person_on_roster(view, an, owner_id) if owner_id is not None else None
        now = self.inv.clock()
        for product in chosen:
            self.store.append_event(view.tenant.id, "product_owner_set", subject=product.key, actor=ctx.principal,
                                    at=now, payload={"person_id": person.person_id if person else None})
        who = self.base.who(view.tenant.id, ctx.principal)
        return Page(status="recorded", products=[p.id for p in chosen],
                    owner={"id": person.id, "name": person.display_name} if person else None,
                    says=(f"{person.display_name} is named as the owner of {_n(len(chosen), 'application')}, by "
                          f"{who}. It is a name on a record: they have not been asked and nothing was sent."
                          if person else f"The owner was cleared for {_n(len(chosen), 'application')}, by {who}."))

    # -- G-106: marks on a system --

    def _marks(self, tenant_id: str) -> dict[str, dict[str, Any]]:
        marks: dict[str, dict[str, Any]] = {}
        for event in self.store.events(tenant_id, "asset_mark"):
            held = marks.setdefault(event.subject, {})
            if event.payload["on"]:
                held[event.payload["mark"]] = event
            else:
                held.pop(event.payload["mark"], None)
        return marks

    def marks_of(self, tenant_id: str, agent, marks: dict | None = None) -> list[dict]:
        held = (marks if marks is not None else self._marks(tenant_id)).get(self._subject(agent), {})
        return [{"mark": mark, "says": MARKS[mark], "reason": event.payload["reason"],
                 "recorded": self.base.recorded(tenant_id, event).model_dump()}
                for mark, event in sorted(held.items())]

    def mark_set(self, ctx: AuthContext, asset_id: str, mark: str, on: str, reason: str | None = None) -> Page:
        view, _ = self._own(ctx, "scope.mark")
        agent = self.ws._agent(view, asset_id)
        if mark not in MARKS or on not in ("on", "off"):
            raise InvalidRequest("mark must be sensitive, out_of_scope or operational_technology, and on must be "
                                 "on or off.")
        reason = self._text(reason, "reason", 300, required=on == "on")
        self.store.append_event(view.tenant.id, "asset_mark", subject=self._subject(agent), actor=ctx.principal,
                                at=self.inv.clock(), payload={"mark": mark, "on": on == "on", "reason": reason})
        return Page(status="recorded", asset_id=agent.id, marks=self.marks_of(view.tenant.id, agent),
                    can_mark=True, choices=[{"mark": m, "says": s} for m, s in MARKS.items()],
                    says="A mark is what a person recorded about this system. It changes what is shown and "
                         "counted here and nothing about the system itself.")

    def marks_get(self, ctx: AuthContext, asset_id: str) -> Page:
        view, _ = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        return Page(asset_id=agent.id, marks=self.marks_of(view.tenant.id, agent),
                    can_mark=ctx.allows("scope.mark") and not view.tenant.synthetic,
                    choices=[{"mark": m, "says": s} for m, s in MARKS.items()],
                    says="A mark is what a person recorded about this system. It changes what is shown and "
                         "counted here and nothing about the system itself.")

    # -- G-074: AI or not, for every system --

    def _decisions(self, tenant_id: str) -> dict[str, Any]:
        return self._latest(tenant_id, "ai_decision")

    def _sign(self, an, agent) -> dict:
        usage = an.usage(agent)
        code, says = SIGNS[usage.code]
        if code == "no_sign" and agent.asset_type in ("agent", "tool"):
            code, says = "listed_ai", SIGN_SAYS["listed_ai"]
        return {"code": code, "says": says, "signals": usage.signals, "current": usage.current,
                "evidence": usage.evidence}

    def _ai_row(self, view, an, agent, decisions: dict) -> dict:
        event = decisions.get(self._subject(agent))
        decision = None
        if event is not None:
            decision = {"answer": event.payload["answer"], "says": ANSWERS[event.payload["answer"]],
                        "reason": event.payload["reason"],
                        "recorded": self.base.recorded(view.tenant.id, event).model_dump()}
        owner = next(s for s in an.owner_slots(agent) if s.role == "business")
        return {"id": agent.id, "name": agent.display_name or agent.key or "No name recorded",
                "kind": agent.asset_type, "kind_says": KINDS.get(agent.asset_type, KINDS["unclassified"])[0],
                "listed": agent.lifecycle == "registered", "sign": self._sign(an, agent), "decision": decision,
                "owner": owner.name}

    def ai_or_not(self, ctx: AuthContext) -> Page:
        view, an = self.ws._open(ctx)
        decisions = self._decisions(view.tenant.id)
        rows = [self._ai_row(view, an, agent, decisions) for agent in view.agents()]
        rows.sort(key=lambda r: (SIGN_ORDER.index(r["sign"]["code"]), r["name"].casefold(), r["id"]))
        signs = Counter(r["sign"]["code"] for r in rows)
        seen = signs["model_called"] + signs["agent_seen"] + signs["could_call"]
        decided = Counter(r["decision"]["answer"] for r in rows if r["decision"])
        apps = self.ws._summary(view).ai_tools
        says = (f"{_n(len(rows), 'system')} = {seen} with a sign of AI + {signs['listed_ai']} listed as AI with no "
                f"sign seen + {signs['no_sign']} with no sign of AI seen.")
        says += (" No sign seen is not the same as not AI: it means no connected source showed one."
                 if signs["no_sign"] or signs["listed_ai"] else "")
        people = (f"People have recorded {decided['ai']} as AI, {decided['not_ai']} as not AI and "
                  f"{decided['not_sure']} as not sure yet. {len(rows) - sum(decided.values())} "
                  f"{'has' if len(rows) - sum(decided.values()) == 1 else 'have'} no answer recorded.")
        return Page(
            rows=rows, systems=len(rows), says=says, people_say=people,
            bars=[{"code": code, "label": SIGN_SAYS[code], "count": signs[code]} for code in SIGN_ORDER],
            decided={answer: decided[answer] for answer in ANSWERS}, ai_apps=apps,
            apps_say=(f"Beside these, {_n(apps, 'AI app')} {_are(apps)} installed on computers or named in an "
                      "application summary. An app is not a system on your list and is not in the count above."
                      if apps else "No AI app is named by a computer list or an application summary."),
            can_decide=ctx.allows("ai.classify") and not view.tenant.synthetic,
            answers=[{"answer": a, "says": s} for a, s in ANSWERS.items()],
            note="An answer is what a named person recorded, with their reason. It is not a report from a system and "
                 "no source is changed by it.")

    def ai_decision(self, ctx: AuthContext, asset_id: str, answer: str, reason: str) -> Page:
        view, an = self._own(ctx, "ai.classify")
        agent = self.ws._agent(view, asset_id)
        if answer not in ANSWERS:
            raise InvalidRequest("answer must be ai, not_ai or not_sure.")
        reason = self._text(reason, "reason", 400)
        self.store.append_event(view.tenant.id, "ai_decision", subject=self._subject(agent), actor=ctx.principal,
                                at=self.inv.clock(), payload={"answer": answer, "reason": reason})
        row = self._ai_row(view, an, agent, self._decisions(view.tenant.id))
        return Page(status="recorded", row=row,
                    says=f"Recorded as {ANSWERS[answer]} by {row['decision']['recorded']['by_says']}. Entered by a "
                         "person, not verified.")

    # -- G-037, G-038, G-057, G-137: everything, and one account of the counts --

    def source_count(self, view) -> dict:
        """One count of sources, for every screen: expected, connected, current, and which are not."""
        cover = view.coverage
        late = [g.boundary for g in cover.gaps if g.scope_id is not None]
        missing = [g.boundary for g in cover.gaps if g.scope_id is None]
        expected, connected, current = cover.boundaries.expected, cover.boundaries.connected, cover.boundaries.fresh
        says = f"{coverage_says(expected, connected, current)}."
        if expected == 0:
            says += " Import a list to add one."
        if missing:
            says += f" Not connected: {_join(missing)}."
        if late:
            says += f" Not current: {_join(late)}."
        if cover.restricted_scopes_omitted:
            says += f" {_n(cover.restricted_scopes_omitted, 'source')} outside your access {_are(cover.restricted_scopes_omitted)} not counted here."
        return {"expected": expected, "connected": connected, "current": current, "not_current": late,
                "not_connected": missing, "says": says.strip()}

    def counts(self, view) -> dict:
        """The figures different screens give for the inventory, and how each was counted."""
        agents = view.agents()
        listed = [a for a in agents if a.lifecycle == "registered"]
        kinds = Counter(a.asset_type for a in listed)
        found = len(agents) - len(listed)
        summary = self.ws._summary(view)
        products = self.ws._visible_products(view)
        deployments = sum(len(view.deployments_of(a)[0]) for a in agents)
        parts = [f"{kinds[k]} {KINDS[k][0].lower() if k != 'tool' else 'AI tool'}{'' if kinds[k] == 1 else 's'}"
                 for k in ("automation", "agent", "tool") if kinds[k]]
        other = len(listed) - kinds["automation"] - kinds["agent"] - kinds["tool"]
        if other:
            parts.append(f"{other} with no type stated")
        # A system is what is on the list (INF-1). What a source found and nobody listed is counted beside, by name.
        systems = f"{_n(len(listed), 'system')} {_are(len(listed))} in this workspace" + (f": {_join(parts)}." if parts else ".")
        if found:
            systems += f" A source also found {found} that nobody has listed: not a system until somebody registers it."
        today_sum = summary.ai_tools + summary.automations + summary.agents
        today = (f"Today shows three figures that count different things. AI tools ({summary.ai_tools}) are AI apps "
                 "named by a computer list or an application summary; they are applications, not systems. "
                 f"Automations ({summary.automations}) and agents ({summary.agents}) are systems on your list.")
        if today_sum != len(listed):
            uncounted = len(listed) - summary.automations - summary.agents
            today += (f" The three add to {today_sum}, which is not the {_n(len(listed), 'system')}: "
                      + ("1 app is not a system" if summary.ai_tools == 1 else
                         f"{summary.ai_tools} apps are not systems")
                      + (f", and {_n(uncounted, 'system')} {_are(uncounted)} neither an automation nor an agent "
                         "on your list" if uncounted else "") + ".")
        rows = len(agents) + len(products)
        others = len(products) - summary.ai_tools       # applications nobody calls AI: in the file, not in the table
        held = [_n(len(listed), "system")] + ([f"{found} found and not registered"] if found else []) + ([_n(summary.ai_tools, "AI app")] if summary.ai_tools else []) \
            + ([_n(others, "other application")] if others > 0 else [])
        download = (f"The inventory download holds {_n(rows, 'row')}: {_join(held)}. "
                    "A row is one system or one application.")
        places = (f"These systems run in {_n(deployments, 'place')}: a system that runs in two places is one "
                  "system, counted in two places.")
        return {
            "systems": len(agents), "on_your_list": len(listed), "found_not_listed": found,
            "by_kind": {"automation": kinds["automation"], "agent": kinds["agent"], "tool": kinds["tool"],
                        "not_stated": other},
            "today": {"ai_tools": summary.ai_tools, "automations": summary.automations, "agents": summary.agents,
                      "sum": today_sum},
            "applications": len(products), "ai_apps": summary.ai_tools, "deployments": deployments,
            "download_rows": rows,
            "says": {"systems": systems, "today": today, "download": download, "deployments": places},
            "statement": " ".join([systems, today, download, places]),
            "kinds": [{"kind": kind, "label": label, "says": says} for kind, (label, says) in KINDS.items()],
            "your_list": "Your list is what you imported as automations and agents you know about, or typed in "
                         "here. A registry export and what a connection reads are separate sources and are "
                         "named as such.",
        }

    def _reviewed(self, an, agent) -> bool:
        """Reviewed has one meaning on every screen: the owner's review is recorded and in date (INF-2)."""
        review = self.ws._review(an, agent.key)
        return (agent.lifecycle == "registered" and review is not None and not review.overdue
                and an.decisions.reviews[agent.key].attested)

    def everything(self, ctx: AuthContext) -> Page:
        view, an = self.ws._open(ctx)
        tenant_id = view.tenant.id
        marks, decisions = self._marks(tenant_id), self._decisions(tenant_id)
        rows = []
        for agent in view.agents():
            slots = {s.role: s for s in an.owner_slots(agent)}
            caps = an.capabilities(agent)
            identities = [i for d in an.deployments(agent) for i in an.identities(d)]
            runs_as = list(dict.fromkeys(i.resource.display_name or i.resource.native.id for i in identities))
            owner = slots["business"]
            rows.append({
                "id": agent.id, "row": "system", "name": agent.display_name or agent.key or "No name recorded",
                "kind": agent.asset_type, "kind_says": KINDS.get(agent.asset_type, KINDS["unclassified"])[0],
                "listed": agent.lifecycle == "registered",
                "listed_says": "On your list" if agent.lifecycle == "registered" else "Found by a source, not listed",
                "lifecycle": agent.declared_lifecycle, "purpose": agent.purpose,
                "owner": {"name": owner.name, "state": owner.roster_status},
                "runs_as": runs_as, "shared_account": any(i.shared for i in identities),
                "reach": {"inside": sum(1 for c in caps if not c.external),
                          "outside": sum(1 for c in caps if c.external),
                          "sensitive": sum(1 for c in caps if c.resource.classification in SENSITIVE)},
                "reviewed": self._reviewed(an, agent), "approval": agent.approval,
                "ai": self._sign(an, agent),
                "ai_answer": (decisions[self._subject(agent)].payload["answer"]
                              if self._subject(agent) in decisions else None),
                "marks": [m["mark"] for m in self.marks_of(tenant_id, agent, marks)],
                "console": f"/#/asset/{agent.id}"})
        owners = self.product_owners(view)
        for product in self.ws._visible_products(view):
            if not product.ai_capable:
                continue
            installs = sum(1 for i in product.installations if i.active and view.node_visible(i.device_id))
            reported = sum(a.device_count for a in product.aggregates)
            if not installs and not reported:
                continue
            rows.append({
                "id": product.id, "row": "app", "name": product.name, "kind": "ai_app",
                "kind_says": KINDS["ai_app"][0], "listed": False, "listed_says": "An app on computers, not a system",
                "lifecycle": None, "purpose": None,
                "owner": {"name": owners[product.id]["name"], "state": owners[product.id]["state"]}
                if product.id in owners else {"name": None, "state": "unassigned"},
                "runs_as": [], "shared_account": False, "reach": None,
                "reviewed": product.approval != "unreviewed", "approval": product.approval,
                "ai": {"code": "ai_app", "says": "An AI app. Installed is not the same as used.", "signals": [],
                       "current": view.fresh(product.scope_keys), "evidence": []},
                "ai_answer": None, "marks": [], "installs": installs, "reported_devices": reported,
                "console": f"/#/product/{product.id}"})
        systems = [r for r in rows if r["row"] == "system"]
        reviewed = sum(1 for r in systems if r["reviewed"])
        counts = self.counts(view)
        return Page(
            rows=rows, counts=counts, sources=self.source_count(view),
            reviewed={"reviewed": reviewed, "not_reviewed": len(systems) - reviewed, "of": len(systems),
                      "says": (f"{reviewed} of {_n(len(systems), 'system')} {'has' if reviewed == 1 else 'have'} been "
                               "reviewed. Reviewed means the owner's review is recorded and in date.")
                      if systems else "No system is in this workspace yet."},
            download={"rows": counts["download_rows"], "systems": counts["systems"],
                      "applications": counts["applications"], "as_of": iso(view.now),
                      "says": counts["says"]["download"]},
            filters=[{"kind": kind, "label": KINDS[kind][0], "count": sum(1 for r in rows if r["kind"] == kind)}
                     for kind in ("automation", "agent", "tool", "unclassified", "ai_app")
                     if any(r["kind"] == kind for r in rows)],
            marks=[{"mark": m, "says": s} for m, s in MARKS.items()], as_of=iso(view.now),
            # Who can be named as an owner from this list, for a sign-in that may name one.
            can_assign=ctx.allows("ownership.assign") and not view.tenant.synthetic,
            people=[choice.model_dump() for choice in self.ws._choices(view, an)])

    # -- G-075: the coverage gap as one number --

    def coverage_summary(self, ctx: AuthContext) -> Page:
        view, an = self.ws._open(ctx)
        agents = view.agents()
        agents = [a for a in agents if a.lifecycle == "registered"]     # the one population: what is registered
        reviewed = sum(1 for a in agents if self._reviewed(an, a))
        assessed = None
        if ctx.allows("compliance.read"):
            try:
                rows = self.ws.obligations._rows(view)
            except Exception:                 # a workspace with no profile or rule set has nothing to assess against
                rows = []
            if rows:
                by_asset: dict[str, list[str]] = {}
                for row in rows:
                    asset = row.asset["id"]
                    by_asset.setdefault(asset, []).append(row.state)
                done = sum(1 for states in by_asset.values() if all(s != "not_assessed" for s in states))
                states = Counter(s for held in by_asset.values() for s in held)
                assessed = {"assessed": done, "not_assessed": len(by_asset) - done, "of": len(by_asset),
                            "states": dict(sorted(states.items()))}
        summary = self.ws._summary(view)
        sources = self.source_count(view)
        left = self._left_out(view)
        if assessed is not None:
            headline = {"measure": "assessed", "done": assessed["assessed"], "of": assessed["of"],
                        "says": f"{assessed['assessed']} of {_n(assessed['of'], 'system')} "
                                f"{'has' if assessed['assessed'] == 1 else 'have'} been assessed against the rule "
                                f"sets in force. {assessed['not_assessed']} {_are(assessed['not_assessed'])} not "
                                "assessed."}
        else:
            headline = {"measure": "reviewed", "done": reviewed, "of": len(agents),
                        "says": (f"{reviewed} of {_n(len(agents), 'system')} {'has' if reviewed == 1 else 'have'} "
                                 f"been reviewed: the owner's review is recorded and in date. {len(agents) - reviewed} "
                                 f"{_are(len(agents) - reviewed)} not reviewed.") if agents else
                        "No system is in this workspace yet, so nothing has been reviewed."}
        unknown = list(NO_SOURCE_FOR)
        gaps = [f"{label}: expected and not connected." for label in sources["not_connected"]]
        gaps += [f"{label}: connected and out of date." for label in sources["not_current"]]
        gaps += [item["says"] for item in left]
        return Page(
            headline=headline, assessed=assessed,
            reviewed={"reviewed": reviewed, "not_reviewed": len(agents) - reviewed, "of": len(agents)},
            devices={"managed": summary.devices_managed, "reporting": summary.devices_reporting,
                     "says": summary.coverage_note or "No computer list has been imported, so no computer is "
                                                      "counted."},
            sources=sources, no_source_for=unknown, gaps=gaps,
            not_covered_says=("No source in this workspace covers: " + " ".join(unknown) + " Nothing here says "
                              "they are clean, and their size is not known."),
            as_of=iso(view.now))

    # -- G-105: how each source's data arrived --

    def sources_account(self, ctx: AuthContext) -> Page:
        from ..connectors import CATALOG

        view, _ = self.ws._open(ctx)
        tenant = view.tenant
        sent = self._latest(tenant.id, "import_by")
        typed = self.store.events(tenant.id, "typed_entry")
        runs = Counter(r.scope_key for r in self.store.runs(tenant.id))
        by_scope = {m.scope["key"]: m for m in CATALOG if m.scope}
        states = self.ws.connectors._states(tenant.id) if not tenant.synthetic else {}
        rows = []
        for cfg in tenant.scopes:
            if not ctx.can_see(cfg.environment):
                continue
            state = view.states[cfg.key]
            label = cfg.label or cfg.key
            if tenant.synthetic:
                how, says, by = "sample", ("Loaded with this sample workspace. Nobody imported a file and no "
                                           "connection was made."), None
            elif tenant.practice_of and not sent.get(cfg.key) and cfg.key != accounts.TYPED_SOURCE["key"] and cfg.key not in by_scope:
                how, says, by = "sample", ("Copied from the sample this practice copy was made of. Nobody imported a "
                                           "file and no connection was made."), None
            elif cfg.key == accounts.TYPED_SOURCE["key"]:
                last = typed[-1] if typed else None
                how, by = "typed", self.base.recorded(tenant.id, last).model_dump() if last else None
                says = f"Typed in by a person, {_n(len(typed), 'entry', 'entries')} so far."
            elif cfg.key in by_scope:
                manifest = by_scope[cfg.key]
                connected = self.ws.connectors._connected(states[manifest.key])
                how, by = "connection", None
                says = (f"Read through the connection {manifest.title}, which is "
                        f"{'connected' if connected else 'not connected now'}. In this build a connection reads a "
                        "scripted stand-in, never a live system.")
            else:
                event = sent.get(cfg.key)
                how, by = "file", self.base.recorded(tenant.id, event).model_dump() if event else None
                says = (f"Imported from a file, {_n(runs[cfg.key], 'time')}."
                        + (f" The latest was sent by {by['by_says']}." if by else ""))
                if not runs[cfg.key]:
                    says = "Nothing has been imported into this source yet."
            rows.append({
                "scope_id": tenant.scope_id(cfg.key), "label": label, "status": state.status.value,
                "status_says": STATUS_SAYS[state.status.value],
                "reasons": [{"code": code, "says": REASON_SAYS.get(code, code.replace("_", " ").capitalize() + ".")}
                            for code in state.reason_codes],
                "arrived": {"how": how, "says": says, "by": by},
                "last_success_at": state.last_success_at, "owner": cfg.owner})
        for boundary in tenant.boundaries:
            rows.append({"scope_id": None, "label": boundary.label, "status": "not_connected",
                         "status_says": STATUS_SAYS["not_connected"], "reasons": [],
                         "arrived": {"how": "none", "says": "Expected and not connected. Nothing has arrived.",
                                     "by": None},
                         "last_success_at": None, "owner": boundary.owner})
        return Page(sources=rows, count=self.source_count(view),
                    says="A source is where a list came from. Current means a complete import arrived inside the "
                         "time that source is expected to refresh. A connection is a separate thing: a source can "
                         "be current from files while no connection exists.")

    # -- G-106: files only, and what is taken --

    def file_only(self, tenant_id: str) -> bool:
        return self.base.setting(tenant_id, "file_only") == "on"

    def refuse_if_file_only(self, tenant_id: str) -> None:
        if self.file_only(tenant_id):
            raise CaseRefused("file_only", "This workspace is set to files only, so no connection can be made or "
                                           "read. Somebody who may change settings can turn that off under Data "
                                           "rules.")

    def data_rules(self, ctx: AuthContext) -> Page:
        from ..connectors import CATALOG

        view, _ = self.ws._open(ctx)
        tenant = view.tenant
        on = self.file_only(tenant.id)
        event = next((e for e in reversed(self.store.events(tenant.id, "setting_set")) if e.subject == "file_only"),
                     None)
        states = self.ws.connectors._states(tenant.id) if not tenant.synthetic else {}
        connected = [m.title for m in CATALOG if states and self.ws.connectors._connected(states[m.key])]
        retention, group = self.signal_rules(tenant.id)
        marked = Counter(mark for held in self._marks(tenant.id).values() for mark in held)
        return Page(
            file_only={
                "on": on, "recorded": self.base.recorded(tenant.id, event).model_dump() if event else None,
                "says": ("Files only. Every connection is refused: none can be made and none can be read."
                         if on else "Connections are allowed where the plan includes them. Nothing connects "
                                    "unless a person connects it."),
                "connected": connected,
                "connected_says": (
                    "No connection is connected." if not connected else
                    f"{_join(connected)} {_are(len(connected))} still connected and cannot read while this is on. "
                    "Disconnect to end it." if on else f"{_join(connected)} {_are(len(connected))} connected.")},
            fields=[{"format": fmt, "label": accounts.SOURCES[fmt]["label"] if fmt in accounts.SOURCES else fmt,
                     "taken": taken} for fmt, taken in FIELDS_TAKEN.items()],
            fields_say="From a file, only the columns listed here are sent to the workspace. Every other column, "
                       "the file's name and the file itself stay in the browser.",
            stored={"where": ("In memory for a sample workspace: nothing is written to disk." if tenant.synthetic
                              else "In memory for a practice copy: nothing is written to disk, and it is gone when "
                                   "DeputyGuard stops or the copy is started again." if tenant.practice_of
                              else "In this workspace's own database on the computer that runs DeputyGuard. "
                                   "Nothing is sent to another system, and no model reads it."),
                    "files": "The file you choose is read in the browser and is not kept. The rows read from it "
                             "are kept as records."},
            signals={"retention_days": retention, "min_group": group,
                     "says": self._signal_rule_says(retention, group)},
            marks={"counts": {mark: marked[mark] for mark in MARKS},
                   "choices": [{"mark": m, "says": s} for m, s in MARKS.items()]},
            can_change=ctx.allows("settings.manage") and not tenant.synthetic)

    # -- G-107: rules for signal data --

    def signal_rules(self, tenant_id: str) -> tuple[int, int]:
        return (int(self.base.setting(tenant_id, "signal_retention_days") or 0),
                int(self.base.setting(tenant_id, "signal_min_group") or 0))

    @staticmethod
    def _signal_rule_says(retention: int, group: int) -> str:
        first = (f"A signal older than {retention} days is left out of every count. It is not deleted."
                 if retention else "No retention rule is set: every signal that was read is counted.")
        second = (f"A count of fewer than {group} computers is shown as fewer than {group}."
                  if group else "No small-group rule is set: a count of one computer is shown as one.")
        return f"{first} {second}"

    def signal_teams(self, tenant_id: str) -> dict[str, dict]:
        return {subject: {"team": event.payload["team"],
                          "recorded": self.base.recorded(tenant_id, event).model_dump()}
                for subject, event in self._latest(tenant_id, "signal_team").items() if event.payload["team"]}

    def signal_team(self, ctx: AuthContext, catalog: str, team: str | None = None) -> Page:
        view, _ = self._own(ctx, "signals.manage")
        if not isinstance(catalog, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}", catalog):
            raise InvalidRequest("catalog is not valid.")
        page = self.ws.connectors.signals(ctx)
        if not any(row["catalog"] == catalog for row in page.rows):
            raise NotFound()
        team = self._text(team, "team", 80, required=False)
        self.store.append_event(view.tenant.id, "signal_team", subject=catalog, actor=ctx.principal,
                                at=self.inv.clock(), payload={"team": team})
        return Page(status="recorded", catalog=catalog, team=team,
                    says=(f"{team} is named as the team that answers for it, by "
                          f"{self.base.who(view.tenant.id, ctx.principal)}. Named by a person, not by the source."
                          if team else "The team named by a person was cleared."))

    # -- G-102: a schedule that runs when asked --

    def _schedule_rows(self, view) -> list[dict]:
        from ..connectors import CATALOG

        tenant = view.tenant
        if tenant.synthetic:
            return []
        chosen = self._latest(tenant.id, "connector_schedule")
        states = self.ws.connectors._states(tenant.id)
        file_only, now = self.file_only(tenant.id), view.now
        rows = []
        for manifest in CATALOG:
            state = states[manifest.key]
            event = chosen.get(manifest.key)
            every = event.payload["every_hours"] if event else 0
            failures = 0
            for run in reversed(state.runs):
                if run["complete"]:
                    break
                failures += 1
            last = state.runs[-1]["at"] if state.runs else None
            next_due = None
            if file_only:
                code, says = "files_only", "Off: this workspace is set to files only."
            elif not self.ws.connectors._connected(state):
                code, says = "not_connected", "Not connected, so there is nothing to read."
            elif not every:
                code, says = "off", "No schedule. It is read only when a person asks."
            elif failures >= STOP_AFTER:
                code, says = "stopped", (f"Stopped after {failures} reads in a row that did not finish. Read it "
                                         "once by hand; a read that finishes starts the schedule again.")
            else:
                wait = min(MAX_BACKOFF_HOURS, 2 ** (failures - 1)) if failures else every
                due = parse_timestamp(last) + timedelta(hours=wait) if last else now
                next_due = iso(due)
                if due <= now:
                    code, says = "due", "Due now."
                elif failures:
                    code, says = "backing_off", (f"Waiting {_n(wait, 'hour')} before trying again, after "
                                                 f"{_n(failures, 'read')} that did not finish.")
                else:
                    code, says = "waiting", f"Read every {_n(every, 'hour')}. Not due yet."
            rows.append({"key": manifest.key, "title": manifest.title, "every_hours": every, "state": code,
                         "says": says, "last_read_at": last, "next_due_at": next_due, "failures": failures,
                         "recorded": self.base.recorded(tenant.id, event).model_dump() if event else None})
        return rows

    def schedules(self, ctx: AuthContext) -> Page:
        view, _ = self.ws._open(ctx)
        rows = self._schedule_rows(view)
        included = entitlements.includes(view.tenant.edition, "connectors")
        return Page(
            schedules=rows, as_of=iso(view.now),
            can_manage=ctx.allows("connectors.manage") and not view.tenant.synthetic and included,
            simulation="A simulation. Nothing in this build runs by itself: a schedule says when a read is due, "
                       "and a read happens when a person asks for what is due. Every read starts from the first "
                       "page; there is no incremental update. A connection reads a scripted stand-in, never a "
                       "live system.",
            rules=f"A read that does not finish is tried again after 1 hour, then 2, then 4, up to "
                  f"{MAX_BACKOFF_HOURS}. After {STOP_AFTER} in a row the schedule stops until a person reads it "
                  "by hand. One connection is read at most once each time.")

    def schedule_set(self, ctx: AuthContext, key: str, every_hours: int) -> Page:
        from ..connectors import BY_KEY

        view, _ = self._own(ctx, "connectors.manage")
        if key not in BY_KEY:
            raise NotFound()
        if isinstance(every_hours, bool) or not isinstance(every_hours, int) or not 0 <= every_hours <= 168:
            raise InvalidRequest("every_hours must be between 1 and 168, or 0 for no schedule.")
        if every_hours:
            self.refuse_if_file_only(view.tenant.id)
        self.store.append_event(view.tenant.id, "connector_schedule", subject=key, actor=ctx.principal,
                                at=self.inv.clock(), payload={"every_hours": every_hours})
        return self.schedules(ctx)

    def schedules_run(self, ctx: AuthContext) -> Page:
        """Read every connection whose schedule says it is due. This stands in for a timer."""
        view, _ = self._own(ctx, "connectors.manage")
        self.refuse_if_file_only(view.tenant.id)
        ran, waiting = [], []
        for row in self._schedule_rows(view):
            if row["state"] != "due":
                if row["every_hours"]:
                    waiting.append({"key": row["key"], "title": row["title"], "state": row["state"],
                                    "says": row["says"], "next_due_at": row["next_due_at"]})
                continue
            result = self.ws.connectors.collect(ctx, row["key"])
            ran.append({"key": row["key"], "title": row["title"], "complete": result.run["complete"],
                        "reasons": result.run["reasons"]})
        self.store.append_event(view.tenant.id, "schedule_run", subject=None, actor=ctx.principal,
                                at=self.inv.clock(), payload={"ran": [r["key"] for r in ran]})
        page = self.schedules(ctx)
        done = sum(1 for r in ran if r["complete"])
        says = ("Nothing was due." if not ran else
                f"{_n(len(ran), 'connection')} {'was' if len(ran) == 1 else 'were'} read: {done} finished and "
                f"{len(ran) - done} did not.")
        return Page(status="ran", ran=ran, waiting=waiting, says=says, **page.model_dump())

    # -- Today and the brief --

    def summary(self, ctx: AuthContext) -> Page:
        view, an = self.ws._open(ctx)
        owners = self.product_owners(view)
        apps = [p for p in self.ws._visible_products(view) if p.ai_capable and (
            any(i.active for i in p.installations) or any(a.device_count for a in p.aggregates))]
        unowned = [{"id": p.id, "name": p.name} for p in apps if p.id not in owners]
        coverage = self.coverage_summary(ctx)
        return Page(left_out=self._left_out(view), counts=self.counts(view), sources=self.source_count(view),
                    coverage={"headline": coverage.headline, "no_source_for": coverage.no_source_for,
                              "not_covered_says": coverage.not_covered_says, "reviewed": coverage.reviewed,
                              "assessed": coverage.assessed},
                    ai_apps_without_owner=unowned,
                    can_assign=ctx.allows("ownership.assign") and not view.tenant.synthetic)


def _call(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


_ASSET = Param("asset_id", "The system, from agents_list.", required=True, in_path=True, max_length=64)
_WRITES_NOTHING_ELSE = " Recorded in this workspace's own log. Nothing is sent and no other system is changed."

OPERATIONS: tuple[Operation, ...] = (
    Operation(name="import_guides", path="/v1/import-guides", permission=None,
              title="Show where each list comes from",
              description="For each list this build imports: who has it, steps for getting it out of a named "
                          "product, a request to send to whoever looks after that system and a sample file. The "
                          "steps were not checked against a live product.",
              call=_call("guides")),
    Operation(name="plans_compare", path="/v1/plans", permission=None, title="Compare the plans",
              description="Every plan side by side: its limits and what it includes. No price, no purchase and no "
                          "trial exists in this build.",
              call=_call("plans")),
    Operation(name="imports_left_out", path="/v1/imports/left-out", permission="inventory.read",
              title="Show what was left out at import",
              description="What the latest import of each list left out because of a plan limit, with the AI apps "
                          "the catalog recognises among what was left out. Left out means not assessed.",
              call=_call("left_out")),
    Operation(name="people_uses", path="/v1/people/uses", permission="inventory.read",
              title="Show who uses what",
              description="The applications on each computer, under the main user a computer list names for it. "
                          "Names are not matched to the staff list, and installed is not the same as used.",
              call=_call("people_uses")),
    Operation(name="inventory_everything", path="/v1/inventory/everything", permission="inventory.read",
              title="List everything in the inventory",
              description="Every system and every AI app in one list, with purpose, owner, the account it runs "
                          "as and what it can reach, and one account of how the counts on other screens relate.",
              call=_call("everything")),
    Operation(name="ai_or_not", path="/v1/ai-or-not", permission="inventory.read",
              title="Show AI or not for every system",
              description="Every system with the sign of AI sources show for it, or that none was seen, and the "
                          "answer a named person recorded. No sign seen is never reported as not AI.",
              call=_call("ai_or_not")),
    Operation(name="coverage_summary", path="/v1/coverage/summary", permission="inventory.read",
              title="Show how much is covered, in one number",
              description="How many systems have been assessed or reviewed, how many have not, and what no source "
                          "covers at all.",
              call=_call("coverage_summary")),
    Operation(name="sources_account", path="/v1/sources/account", permission="inventory.read",
              title="Show how each source's data arrived",
              description="Each source with its state in words and how what it holds arrived: a file and who sent "
                          "it, a scripted connection, a sample, or typed in.",
              call=_call("sources_account")),
    Operation(name="data_rules", path="/v1/data-rules", permission="inventory.read",
              title="Show the workspace's data rules",
              description="Whether this workspace takes files only, which columns are taken from each list, where "
                          "records are kept and the rules for signal data.",
              call=_call("data_rules")),
    Operation(name="schedules_list", path="/v1/schedules", permission="inventory.read",
              title="Show the read schedules",
              description="For each connection: how often it is to be read, when it is next due and whether it is "
                          "waiting after a read that did not finish. A simulation: nothing runs by itself.",
              call=_call("schedules")),
    Operation(name="setup_summary", path="/v1/setup/summary", permission="inventory.read",
              title="Show what set-up left open",
              description="What was left out at import, how the counts relate, one count of sources, the coverage "
                          "headline and the AI apps nobody is named for.",
              call=_call("summary")),
    Operation(name="asset_marks", path="/v1/assets/{asset_id}/marks", permission="inventory.read",
              title="Show the marks on a system",
              description="Whether a person marked this system sensitive, out of scope or operational technology, "
                          "with their reason.",
              call=_call("marks_get"), params=(_ASSET,)),
    Operation(name="typed_tool_add", path="/v1/typed/tools", permission="inventory.import", method="POST",
              title="Add a system by typing it",
              description="Put one tool, automation or agent on the list by typing its name. Its key is worked "
                          "out from the name. The plan's limit applies." + _WRITES_NOTHING_ELSE,
              call=_call("typed_tool"),
              params=(Param("name", "What it is called.", required=True, max_length=120),
                      Param("type", "tool, automation or agent.", max_length=20),
                      Param("purpose", "What it is for.", max_length=300),
                      Param("owner_id", "A person from owners_list.", max_length=64))),
    Operation(name="typed_person_add", path="/v1/typed/people", permission="inventory.import", method="POST",
              title="Add a person by typing their name",
              description="Add one person who is on no staff list yet. They are identified by name; a second "
                          "person with the same name is refused." + _WRITES_NOTHING_ELSE,
              call=_call("typed_person"),
              params=(Param("name", "The person's name.", required=True, max_length=120),
                      Param("team", "Their team.", max_length=80))),
    Operation(name="typed_person_leaving", path="/v1/typed/people/{person_id}/leaving",
              permission="inventory.import", method="POST", title="Record the day a person leaves",
              description="Record a person's last day without importing the staff list again. A newer staff list "
                          "has the last word." + _WRITES_NOTHING_ELSE,
              call=_call("typed_leaving"),
              params=(Param("person_id", "A person from owners_list.", required=True, in_path=True, max_length=64),
                      Param("end_date", "Their last day, as YYYY-MM-DD.", required=True, max_length=10))),
    Operation(name="product_owners_set", path="/v1/products/owners", permission="ownership.assign", method="POST",
              title="Name an owner for applications",
              description="Name one person on the staff list as the owner of one or more applications, or clear "
                          "the owner by naming nobody. The person is not asked." + _WRITES_NOTHING_ELSE,
              call=_call("product_owners_set"),
              params=(Param("products", "Applications, from products_list.", type="strings", required=True,
                            maximum=50),
                      Param("owner_id", "A person from owners_list. Leave out to clear.", max_length=64))),
    Operation(name="ai_decision_record", path="/v1/assets/{asset_id}/ai-decision", permission="ai.classify",
              method="POST", title="Record whether a system is AI",
              description="Record ai, not_ai or not_sure for one system, with the reason. It is a named person's "
                          "answer, never a report from a system." + _WRITES_NOTHING_ELSE,
              call=_call("ai_decision"),
              params=(_ASSET, Param("answer", "ai, not_ai or not_sure.", required=True, max_length=10),
                      Param("reason", "Why.", required=True, max_length=400))),
    Operation(name="asset_mark_set", path="/v1/assets/{asset_id}/marks", permission="scope.mark", method="POST",
              title="Mark a system",
              description="Mark one system sensitive, out of scope or operational technology, or take a mark off. "
                          "A mark changes what is shown here and nothing about the system."
                          + _WRITES_NOTHING_ELSE,
              call=_call("mark_set"),
              params=(_ASSET,
                      Param("mark", "sensitive, out_of_scope or operational_technology.", required=True,
                            max_length=30),
                      Param("on", "on or off.", required=True, max_length=3),
                      Param("reason", "Why. Needed to put a mark on.", max_length=300))),
    Operation(name="signal_team_set", path="/v1/ai-use/signals/team", permission="signals.manage", method="POST",
              title="Name the team that answers for a signal",
              description="Name the team that answers for one row of AI-use signals when its source names none. "
                          "Shown as named by a person." + _WRITES_NOTHING_ELSE,
              call=_call("signal_team"),
              params=(Param("catalog", "The row, from ai_use_signals.", required=True, max_length=64),
                      Param("team", "The team. Leave out to clear.", max_length=80))),
    Operation(name="schedule_set", path="/v1/connectors/{key}/schedule", permission="connectors.manage",
              method="POST", feature="connectors", title="Set how often a connection is read",
              description="Set the hours between reads of one connection, or 0 for no schedule. A simulation: "
                          "nothing runs by itself." + _WRITES_NOTHING_ELSE,
              call=_call("schedule_set"),
              params=(Param("key", "A connector key from connectors_list.", required=True, in_path=True,
                            max_length=40),
                      Param("every_hours", "Hours between reads, 1 to 168, or 0 for none.", type="integer",
                            required=True, minimum=0, maximum=168))),
    Operation(name="schedules_run", path="/v1/schedules/run", permission="connectors.manage", method="POST",
              feature="connectors", title="Read what is due now",
              description="Read every connection whose schedule says it is due. It stands in for a timer, reads "
                          "scripted stand-ins only and reaches no live system." + _WRITES_NOTHING_ELSE,
              call=_call("schedules_run")),
)
