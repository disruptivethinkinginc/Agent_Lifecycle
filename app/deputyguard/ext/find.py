"""Search, pins and the list of saved views.

Next build, package ``find`` (NAV-7, NAV-8, INV-2). One rule runs through all three: the service, and never the
page, decides what a reader is told. Each kind of record is read through the same permission-checked read its own
page uses, as this caller, and only what that read returned is looked through. So no result, count, order or
message tells anybody that a record they may not open exists: words that name one are answered exactly like words
nothing answers to. A matter's title is counsel's. Everybody else finds a hold by the neutral reference its system
already shows them.

What somebody types is text. It is compared by ``textmatch`` and has no other meaning, it arrives in a header and
never in an address, it is not repeated back, and it is not kept: the workspace log says that a search was made,
by whom, and nothing of what was asked.

A pin is a person's own bookmark in one workspace: a page, a saved view or a record. Its name is read again each
time through the same reads. One that no longer opens is left out and nothing says so.

Nothing here reaches another system.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from ..authz import ROLE_PERMISSIONS, AuthContext
from ..domain import iso
from ..errors import Conflict, InvalidRequest, NotFound, ServiceError
from ..groups import MAX_GROUPS, MAX_PRIVATE, NAME_LIMIT, rule_says
from ..opkit import Operation, Param, Setting
from ..textmatch import bare, rank
from .inventory import Page, _n
from .workbench import QUICK

NAME = "find"
# A person keeps their own pins whatever their role, and may save a view of the table they read. A viewer records
# nothing but pins, and a board or committee reader has the brief and nothing else.
GRANTS: dict[str, frozenset[str]] = {
    role: frozenset({"pins.manage"} | ({"groups.manage"} if role != "viewer" else set()))
    for role in ROLE_PERMISSIONS if role != "board"}
SETTINGS: tuple[Setting, ...] = ()

HEADER = "X-DeputyGuard-Search"
SHOWN, WORDS_LIMIT, PIN_LIMIT = 20, 120, 7
READ_ONLY = ("This is a sample workspace and it is read-only. In a practice copy of it, or in a workspace of "
             "your own, you can {does}.")


# --- the pages ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Screen:
    """A page of the console: what its tab is called, its address, and who may open it. See SECTIONS in ext-nav.js."""

    label: str
    path: str
    needs: tuple[str, ...] = ()
    section: str = ""


def _screens() -> tuple[Screen, ...]:
    inventory, compliance = ("inventory.read",), ("compliance.read",)
    listed: tuple[tuple[str, tuple[tuple[str, str, tuple[str, ...]], ...]], ...] = (
        ("", (("Workbench", "/workbench", inventory),)),
        ("Inventory", tuple((label, f"/inventory/{key}", inventory) for key, label in (
            ("systems", "Systems"), ("map", "Map"), ("applications", "Applications"), ("people", "People"),
            ("contracts", "Exit plans"), ("aiuse", "AI use"), ("changes", "What changed"), ("coverage", "Coverage")))),
        ("Cases", (("All cases", "/cases", ()), ("Requests", "/cases/requests", inventory),
                   ("Incidents", "/cases/incidents", ("incidents.read",)),
                   ("Exception cases", "/cases/exceptions", compliance),
                   ("Holds and matters", "/cases/holds", ("matters.read",)),
                   ("Out of service", "/cases/service", inventory), ("Retirement", "/cases/retirement", inventory),
                   ("Disposal", "/cases/disposal", inventory), ("Person offboarding", "/cases/offboarding", inventory))),
        ("Obligations", (("Rule sets", "/obligations", compliance),
                         ("Deadlines", "/obligations/deadlines", ("incidents.read",)),
                         ("Operation rules", "/obligations/rules", inventory))),
        ("Assurance", (("Examinations", "/assurance", compliance), ("Evidence of testing", "/assurance/evidence", compliance),
                       ("Service providers", "/assurance/providers", compliance),
                       ("Audit rooms", "/assurance/rooms", compliance),
                       ("Documents handed over", "/assurance/releases", compliance))),
        ("Reports", (("Downloads", "/reports", inventory), ("Brief", "/reports/brief", ("inventory.read", "brief.read")),
                     ("Board copy", "/reports/board", inventory), ("Previews", "/reports/previews", compliance),
                     ("Trend", "/reports/trend", ("inventory.read", "brief.read")))),
        ("Settings", (("Sources and imports", "/settings", inventory), ("Access", "/settings/access", ()),
                      ("Plan", "/settings/plan", inventory), ("Data rules", "/settings/rules", inventory),
                      ("Notifications", "/settings/notifications", inventory), ("Log", "/settings/log", ("log.read",)),
                      ("Glossary", "/settings/glossary", ()))))
    return tuple(Screen(label, path, needs, section) for section, pages in listed for label, path, needs in pages)


PAGES = _screens()
VIEW_PATH = "/inventory/systems"


# --- one thing that can be found ----------------------------------------------------------------------------------

@dataclass
class Found:
    kind: str
    kind_says: str
    id: str
    name: str
    says: str | Callable[[], str]            # its state in one line, worked out only for a result that is shown
    href: str
    refs: list[str] = field(default_factory=list)      # the first is the one shown
    query: dict[str, str] | None = None
    by_name: bool = True                     # False: found by its reference alone

    def line(self) -> str:
        return " ".join((self.says() if callable(self.says) else self.says).split())[:220]


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _words(code: str) -> str:
    return _cap(code.replace("_", " "))


def _full(text: str) -> str:
    text = text.strip()
    return text if not text or text[-1] in ".?!" else f"{text}."


LISTED = {"approved": "Listed as approved", "restricted": "Listed as restricted", "prohibited": "Listed as prohibited"}
CLOCK_SAYS = {"waiting": "Not started", "not_opened": "Not opened", "running": "Running",
              "precautionary": "Running as a precaution", "overdue": "Overdue", "met": "Met", "late": "Done late",
              "no_notice": "No notice required"}


class Service:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- what this caller may read, kind by kind --

    def _read(self, name: str, ctx: AuthContext, **arguments) -> dict | None:
        """Another part's read, as this caller, under its own permission and plan checks. None where it is refused."""
        return self.ws.ext("people")._read(name, ctx, **arguments)

    def _systems(self, ctx: AuthContext) -> Iterable[Found]:
        try:
            page = self.ws.ext("inventory")._page(ctx)
        except ServiceError:
            return
        agents = {a.id: a for a in page["view"].agents()}
        listed = set()
        for r in page["rows"]:
            listed.add(r["id"])
            owner = "Nobody is named as owner" if not r["owner"]["name"] else f"Owner: {r['owner']['says']}"
            says = f"{_full(r['stage']['says'])} {_full(owner)}" + (" On hold." if r["hold"] else "")
            if r["row"] == "app":
                yield Found("application", "AI app", r["id"], r["name"], says, f"/product/{r['id']}")
                continue
            agent = agents.get(r["id"])
            yield Found("system", r["kind_says"], r["id"], r["name"], says, f"/asset/{r['id']}",
                        [agent.key] if agent and agent.key else [])
            if r["hold"]:
                # By the neutral reference alone, for everybody: the system's own row shows it to each of them.
                yield Found("hold", "Hold", r["hold"], r["name"], "A hold is in force for this system. Nothing about why "
                            "is shown here.", f"/asset/{r['id']}", [r["hold"]], by_name=False)
        products = self._read("products_list", ctx) or {"products": []}
        for p in products["products"]:
            if p["id"] not in listed:
                here = p["installations"]["count"]
                yield Found("application", "Application", p["id"], p["name"], f"{LISTED.get(p['approval']['status'], 'Not reviewed')}. "
                            + (f"On {_n(here, 'computer')}." if here else "Counted by a report that names no computer."),
                            f"/product/{p['id']}")

    def _people(self, ctx: AuthContext) -> Iterable[Found]:
        for p in (self._read("owners_list", ctx) or {"owners": []})["owners"]:
            state = {"departed": "Has left", "not_on_roster": "No longer on the staff list"}.get(
                p["roster_status"], _words(p["roster_status"]))
            yield Found("person", "Person", p["id"], p["display_name"],
                        f"{state}{', ' + p['team'] if p['team'] else ''}. Named as owner of {_n(p['owned_assets'], 'system')}.",
                        f"/owners/{p['id']}", [p["person_id"]] if p["person_id"] else [])

    def _members(self, ctx: AuthContext) -> Iterable[Found]:
        seen = set()
        for p in (self._read("members_list", ctx) or {"people": []})["people"]:
            if p["name"] and (p["name"], p["title"]) not in seen:
                seen.add((p["name"], p["title"]))
                yield Found("member", "Member", p["key"], p["name"], f"{p['title'] or 'No role'} in this workspace.",
                            "/settings/access")

    def _requests(self, ctx: AuthContext) -> Iterable[Found]:
        for r in (self._read("access_requests_list", ctx) or {"requests": []})["requests"]:
            yield Found("request", "Access request", r["id"], f"{r['asset']['name']}: {r['resource']}",
                        f"{_words(r['state'])}. Expires {r['expires_on']}.", f"/requests/{r['id']}")

    def _cases(self, ctx: AuthContext) -> Iterable[Found]:
        for name, kind, says, path in (("quarantines_list", "quarantine", "Out of service", "quarantine"),
                                       ("retirements_list", "retirement", "Retirement", "retirement"),
                                       ("destructions_list", "disposal", "Disposal", "destruction")):
            for c in (self._read(name, ctx) or {"cases": []})["cases"]:
                yield Found(kind, says, c["id"], c["asset"]["name"], _full(c["headline"]), f"/{path}/{c['id']}",
                            [c["number"]] if c.get("number") else [])
        for o in (self._read("offboardings_list", ctx) or {"offboardings": []})["offboardings"]:
            yield Found("offboarding", "Person offboarding", o["id"], o["person"]["name"],
                        f"{_words(o['state'])}. Last day {o['last_day']}.", f"/offboarding/{o['id']}")

    def _incidents(self, ctx: AuthContext) -> Iterable[Found]:
        for i in (self._read("incidents_list", ctx) or {"incidents": []})["incidents"]:
            running = f"{_n(i['open_clocks'], 'legal date')} running." if i["open_clocks"] else "No legal date is running."
            yield Found("incident", "Incident", i["id"], i["title"], f"{_full(i['event_words'])} {running}",
                        f"/incident/{i['id']}", [i["number"]])

    def _exceptions(self, ctx: AuthContext) -> Iterable[Found]:
        for c in (self._read("exceptions_list", ctx) or {"cases": []})["cases"]:
            yield Found("exception", "Exception case", c["id"], c["about"]["text"], f"{_full(_cap(c['gap_says']))} {_full(c['says'])}",
                        f"/exception/{c['id']}", [c["number"]])

    def _exams(self, ctx: AuthContext) -> Iterable[Found]:
        for e in (self._read("exams_list", ctx) or {"exams": []})["exams"]:
            yield Found("examination", "Examination", e["id"], e["title"],
                        f"{e['period_start']} to {e['period_end']}. " + (f"{_n(e['sampled'], 'decision')} sampled."
                                                                         if e["sampled"] else "No decision sampled yet."),
                        f"/exam/{e['id']}", [e["ref"]])

    def _decisions(self, ctx: AuthContext) -> Iterable[Found]:
        """Each decision whose trace this caller can open: the trace's own permission, plan and audit-room checks."""
        if not ctx.allows("compliance.read") or not self.inv.plan_allows(ctx, "compliance"):
            return
        reads, rooms = self.ws.compliance, self.ws.ext("compliance")
        view = self.inv.view(ctx)
        admitted: dict[str, bool] = {}
        for entry in reads._decisions(view).values():
            record = entry["record"]
            day = record.occurred_at[:10]
            if day not in admitted:
                try:
                    rooms.room_admits_decision(view, day)
                    admitted[day] = True
                except ServiceError:
                    admitted[day] = False
            if not admitted[day] or not entry["ref"]:
                continue
            system, _ = reads._issuer(view, record)

            def says(record=record, day=day) -> str:
                missing = sum(1 for link in reads._chain(view, record) if link.state == "missing")
                return f"Decided {day}. " + (f"{_n(missing, 'link')} of its record {'is' if missing == 1 else 'are'} missing."
                                             if missing else "Every link that applies is on record.")
            yield Found("decision", "Decision", entry["id"], f"Decision by {system.display_name}" if system and system.display_name
                        else "Decision by a system not established", says, f"/decision/{entry['id']}", [entry["ref"]],
                        by_name=False)

    def _deadlines(self, ctx: AuthContext) -> Iterable[Found]:
        for c in (self._read("deadlines_list", ctx) or {"clocks": []})["clocks"]:
            due = f" Due {c['legal_due_local']} ({c['zone']})." if c["legal_due_local"] else ""
            yield Found("deadline", "Deadline", c["id"], c["obligation"]["title"],
                        f"{CLOCK_SAYS.get(c['status'], _words(c['status']))}.{due}"
                        + (f" Set by {c['incident']['number']}." if c["incident"] else ""),
                        f"/incident/{c['incident']['id']}" if c["incident"] else "/obligations/deadlines")

    def _matters(self, ctx: AuthContext) -> Iterable[Found]:
        for m in (self._read("matters_list", ctx) or {"matters": []})["matters"]:
            held = sum(1 for hold in m["holds"] if hold["state"] == "in_force")
            yield Found("matter", "Matter", m["id"], m["title"], f"{_n(held, 'hold')} in force." if held else
                        "No hold in force.", f"/matter/{m['id']}", [m["number"]])

    def _views(self, ctx: AuthContext) -> Iterable[Found]:
        if not self.inv.plan_allows(ctx, "groups") or not ctx.allows("inventory.read"):
            return
        held = self.ws.groups.held(ctx)
        rules = ctx.allows("compliance.read") and self.inv.plan_allows(ctx, "compliance")
        for view_id, v in held.items():
            if "not_assessed" in v["table"]["c"] and not rules:
                continue
            yield Found("view", "Saved view", view_id, v["name"], "Shared with everyone here." if v["shared"] else
                        "Yours alone.", VIEW_PATH, query={"v": view_id})

    def _pages(self, ctx: AuthContext) -> Iterable[Found]:
        for page in PAGES:
            if not page.needs or any(ctx.allows(p) for p in page.needs):
                yield Found("page", "Page", page.path, page.label, f"In {page.section}." if page.section else
                            "What needs you.", page.path)

    def _actions(self, ctx: AuthContext, asked: str) -> Iterable[Found]:
        """What this role does, by name. The workbench says which of them can be done now, and where."""
        role = self.ws.ext("inventory")._role(ctx)
        if not any(rank(asked, [], label) is not None for label, _, _ in QUICK.get(role, QUICK["viewer"])):
            return
        for a in (self._read("workbench_get", ctx) or {"quick_actions": []})["quick_actions"]:
            if a["allowed"]:
                yield Found("action", "Action", a["key"], a["label"], "Opens the place where you do this.", a["href"],
                            query=a["query"])

    # The order of kinds breaks a tie between equal answers. "Looks in" names only what this caller can read.
    KINDS = (
        ("Systems and applications", "_systems", "inventory_systems"), ("People", "_people", "owners_list"),
        ("Matters", "_matters", "matters_list"), ("Incidents", "_incidents", "incidents_list"),
        ("Exception cases", "_exceptions", "exceptions_list"), ("Examinations", "_exams", "exams_list"),
        ("Decisions", "_decisions", "decision_trace"), ("Deadlines", "_deadlines", "deadlines_list"),
        ("Access requests", "_requests", "access_requests_list"), ("Other cases", "_cases", "quarantines_list"),
        ("Members", "_members", "members_list"), ("Saved views", "_views", "groups_list"), ("Pages", "_pages", None),
    )

    def _reads(self, ctx: AuthContext, operation: str | None) -> bool:
        from ..operations import OPERATIONS
        if operation is None:
            return True
        op = next(o for o in OPERATIONS if o.name == operation)
        return op.allowed(ctx) and self.inv.plan_allows(ctx, op.feature)

    # -- search (NAV-8) --

    def search(self, ctx: AuthContext, words: str = "") -> Page:
        self.inv.require(ctx, "inventory.read")
        looks_in = [says for says, _, operation in self.KINDS if self._reads(ctx, operation)]
        answers: list[tuple[tuple, Found]] = []
        if words.strip():
            order = 0
            for _, method, _ in self.KINDS:
                order += 1
                for item in getattr(self, method)(ctx):
                    place = rank(words, item.refs, item.name if item.by_name else "")
                    if place is not None:
                        answers.append(((place, order, item.name.casefold(), item.refs[:1], item.id), item))
            for item in self._actions(ctx, words):
                place = rank(words, [], item.name)
                if place is not None:
                    answers.append(((place, order + 1, item.name.casefold(), [], item.id), item))
        answers.sort(key=lambda pair: pair[0])
        return Page(
            as_of=iso(self.inv.clock()), total=len(answers), limit=SHOWN, looks_in=looks_in,
            results=[{"kind": i.kind, "kind_says": i.kind_says, "ref": i.refs[0] if i.refs else None, "name": i.name,
                      "says": i.line(), "href": i.href, "query": i.query} for _, i in answers[:SHOWN]])

    def restricted_terms(self, ctx: AuthContext) -> set[str]:
        """The titles and references this caller may open of the records that not every reader of the inventory may."""
        terms = set()
        for method in (self._matters, self._incidents, self._exceptions, self._exams, self._decisions):
            for item in method(ctx):
                terms.update(bare(r) for r in item.refs)
                if item.by_name:
                    terms.add(bare(item.name))
        return terms - {""}

    # -- pins (NAV-7) --

    RECORDS = {"asset": ("agt", "_systems"), "product": ("prd", "_systems"), "owners": ("per", "_people"),
               "requests": ("req", "_requests"), "quarantine": ("qtn", "_cases"), "retirement": ("ret", "_cases"),
               "destruction": ("dst", "_cases"), "offboarding": ("off", "_cases"), "incident": ("inc", "_incidents"),
               "exception": ("exc", "_exceptions"), "exam": ("exm", "_exams"), "decision": ("dcn", "_decisions"),
               "matter": ("mtr", "_matters")}
    # Kinds that are called by their number in the menu, where a name alone would not say which case it is.
    NUMBERED = {"incident", "exception", "examination", "decision", "matter", "quarantine", "retirement", "disposal"}

    def _resolve(self, ctx: AuthContext, hrefs: list[str]) -> dict[str, dict]:
        """What each address is called for this caller now. One they may not open is simply not in the answer."""
        wanted: dict[str, set[str]] = {}
        for href in hrefs:
            record = re.fullmatch(r"/([a-z]+)/([a-z]{2,4})_[0-9a-f]{20}", href)
            view = re.fullmatch(re.escape(VIEW_PATH) + r"\?v=grp_[0-9a-f]{20}", href)
            if view:
                wanted.setdefault("_views", set()).add(href)
            elif record and self.RECORDS.get(record[1], ("",))[0] == record[2]:
                wanted.setdefault(self.RECORDS[record[1]][1], set()).add(href)
            else:
                wanted.setdefault("_pages", set()).add(href)
        found = {}
        for method, addresses in wanted.items():
            for item in getattr(self, method)(ctx):
                href = f"{item.href}?v={item.id}" if item.kind == "view" else item.href
                if href not in addresses or item.kind == "hold":
                    continue
                ref = item.refs[0] if item.refs and item.kind in self.NUMBERED else None
                found[href] = {"href": href, "path": item.href, "query": item.query, "kind": item.kind, "kind_says": item.kind_says,
                               "label": f"{ref} · {item.name}" if ref and item.kind != "decision" else ref or item.name}
        return found

    def _pinned(self, ctx: AuthContext) -> list[str]:
        held = [e for e in self.inv.store.events(ctx.tenant_id, "person_pins") if e.subject == ctx.principal]
        return list(held[-1].payload["pins"]) if held else []

    def _why_not(self, ctx: AuthContext, permission: str, does: str) -> str | None:
        tenant = self.inv.store.tenant(ctx.tenant_id)
        if tenant.synthetic:
            return READ_ONLY.format(does=does)
        return None if ctx.allows(permission) else f"Your role here does not {does}."

    def pins(self, ctx: AuthContext) -> Page:
        self.inv.require(ctx, "inventory.read")
        kept = self._pinned(ctx)
        named = self._resolve(ctx, kept)
        why = self._why_not(ctx, "pins.manage", "pin a page, a view or a record")
        return Page(pins=[named[href] for href in kept if href in named], limit=PIN_LIMIT, can_pin=why is None, why_not=why,
                    pages=[item.href for item in self._pages(ctx)])

    def pin_put(self, ctx: AuthContext, href: str, place: int | None = None) -> Page:
        """Pin something, or move what is pinned to another place. What no longer opens is dropped as it is written."""
        self.inv.require(ctx, "pins.manage")
        if place is not None and not 1 <= place <= PIN_LIMIT:
            raise InvalidRequest(f"place is a number from 1 to {PIN_LIMIT}.")
        kept = self._pinned(ctx)
        named = self._resolve(ctx, [*kept, href])
        if href not in named:
            raise NotFound()
        shown = [h for h in kept if h in named]
        if href not in shown and len(shown) >= PIN_LIMIT:
            raise Conflict("Up to seven things can be pinned. Remove one first.")
        if href not in shown or place is not None:
            after = [h for h in shown if h != href]
            after.insert(len(after) if place is None else place - 1, href)
            self._keep(ctx, kept, after)
        return self.pins(ctx)

    def pin_remove(self, ctx: AuthContext, href: str) -> Page:
        self.inv.require(ctx, "pins.manage")
        kept = self._pinned(ctx)
        named = self._resolve(ctx, kept)
        if href not in named:
            raise NotFound()
        self._keep(ctx, kept, [h for h in kept if h in named and h != href])
        return self.pins(ctx)

    def _keep(self, ctx: AuthContext, before: list[str], after: list[str]) -> None:
        if after != before:
            self.inv.store.append_event(ctx.tenant_id, "person_pins", subject=ctx.principal, actor=ctx.principal,
                                        at=self.inv.clock(), payload={"pins": after})

    # -- the saved views a reader may open (INV-2) --

    def views(self, ctx: AuthContext) -> Page:
        self.inv.require(ctx, "inventory.read")
        groups, base = self.ws.groups, self.ws.ext("base")
        allowed, says = True, None
        try:
            self.inv.plan_check(ctx, "groups")
        except ServiceError as error:
            allowed, says = False, error.message
        held = groups.held(ctx)
        page = self.ws.ext("inventory")._page(ctx) if held else None
        rows = []
        for view_id, v in held.items():
            opens = allowed and groups.opens(v, page)
            row: dict[str, Any] = {
                "id": view_id, "name": v["name"], "shared": v["shared"], "mine": v["by"] == ctx.principal, "open": opens,
                "by_says": base.who(ctx.tenant_id, v["by"], v["by_name"]),
                "can_remove": allowed and groups.may_remove(ctx, v), "count": None, "table": None, "rule": None}
            if opens:
                table = groups.table_for(ctx, v, page)
                members = groups.members_of(ctx, v, page)
                row.update(count=len(members), table=table)
                if v["subject"]:
                    listed = {r["id"] for r in page["rows"]}
                    row["rule"] = {"says": rule_says(v["subject"], v["all"]),
                                   "members": self._rule_rows(v, page),
                                   "beside": [{"id": m.id, "name": m.name, "href": f"/product/{m.id}"
                                               if m.type == "application" else f"/asset/{m.id}"}
                                              for m in members if m.id not in listed]}
            rows.append(row)
        rows.sort(key=lambda r: (r["name"].casefold(), r["id"]))
        why = self._why_not(ctx, "groups.manage", "save a view")
        return Page(views=rows, can_save=allowed and why is None, why_not=why if allowed or why else says,
                    plan={"allowed": allowed, "says": says}, limits={"shared": MAX_GROUPS, "own": MAX_PRIVATE, "name": NAME_LIMIT})

    def _rule_rows(self, held: dict, page: dict) -> list[str]:
        """The rows of the table an older rule holds now, before the table's own filters."""
        ruled = self.ws.groups._members(page["view"], page["an"], self.ws.findings(page["an"]), held["subject"], held["all"])
        listed = {r["id"] for r in page["rows"]}
        return [m.id for m in ruled if m.id in listed]


_call = lambda method: (lambda service, ctx, **a: getattr(service.workspace.ext("find"), method)(ctx, **a))  # noqa: E731

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="workspace_search", path="/v1/search", permission="inventory.read", title="Search this workspace",
        description="Systems, people, cases, examinations, decisions, saved views and pages this caller may open, by "
                    "name or reference: an exact reference first, then names that start with the words, then names that "
                    "hold them. The words come percent-encoded in a header, are compared as text and are not kept.",
        call=_call("search"),
        params=(Param("words", "What to look for, percent-encoded.", max_length=WORDS_LIMIT, in_header=HEADER),)),
    Operation(
        name="pins_list", path="/v1/pins", permission="inventory.read", title="List your pins",
        description="What this person pinned in this workspace, in their order, as far as they may still open it.",
        call=_call("pins")),
    Operation(
        name="pin_put", path="/v1/pins", permission="pins.manage", method="POST", title="Pin something, or move a pin",
        description="Keep a page, a saved view or a record on this person's own list of up to seven, or move it to "
                    "another place on that list. Only something this person may open can be pinned.",
        call=_call("pin_put"),
        params=(Param("href", "A page, a saved view or a record of the console, as its address.", required=True, max_length=120),
                Param("place", "Its place on the list, counted from 1.", type="integer", minimum=1, maximum=PIN_LIMIT))),
    Operation(
        name="pin_remove", path="/v1/pins/removal", permission="pins.manage", method="POST", title="Remove a pin",
        description="Take one thing off this person's own list. What it pointed to is untouched.",
        call=_call("pin_remove"),
        params=(Param("href", "The address that was pinned.", required=True, max_length=120),)),
    Operation(
        name="views_list", path="/v1/views", permission="inventory.read", title="List saved views",
        description="The saved views of the systems table this caller may open: their own and the shared ones, each with "
                    "how it sets the table and how many rows it holds for this caller now. On a plan without saved "
                    "views the names that are kept are listed with the reason, and nothing else is held back.",
        call=_call("views")),
)
