"""Import history, the comparison of two imports, and the weekly digest preview.

All three are reads. A comparison is made only between two complete imports of the same source
that covered the same thing; anything else is reported as not comparable, with the reason. A row
that one import listed and the next did not is reported as "not listed", never as removed. The
digest is a preview: it is worked out when asked for, and nothing is sent or recorded.
"""
from __future__ import annotations

from datetime import timedelta

from pydantic import BaseModel

from . import csvio
from .analysis import Analysis
from .authz import AuthContext
from .domain import OBSERVATION, Capability, iso, make_id, parse_timestamp
from .errors import NotFound
from .findings import Finding, Subject, evaluate
from .ingest import snapshot_item
from .service import SourceRef, View, valid_id
from .store import StoredRun
from .workspace import Context, SourceHealth

RESOLVED_BECAUSE = ("Open a week ago and not open now. A source reported a change, or somebody recorded an owner, "
                    "an answer or a decision. The record is on its page.")
DIGEST_DAYS = 7
DIGEST_NOTE = "Preview only. Nothing is sent."
NOT_LISTED = ("Listed in the earlier import and not listed in the later one. That is an observation, not "
              "confirmation that it is gone.")
REGISTER_NOT_LISTED = ("Not listed in the later file. It is still on the systems list: a missing row is an observation, "
                       "not a retirement.")
REGISTER_FIELDS = (("display_name", "name"), ("asset_type", "type"), ("purpose", "purpose"),
                   ("business_owner_ref", "owner"), ("business_owner", "owner"), ("deputy_ref", "deputy"),
                   ("deputy", "deputy"), ("lifecycle", "status"), ("risk_class", "risk"), ("approval", "approval"))
NOUN = {"devices": "devices", "assets": "assets"}


class CoverageRef(BaseModel):
    measure: str
    in_file: int
    kept: int


class ImportView(BaseModel):
    id: str
    collected_at: str
    received_at: str
    complete: bool
    reason_codes: list[str]
    rows: int
    baseline: bool                   # the first complete import of its source: nothing in it is "new"
    coverage: CoverageRef | None     # how much of the file is in the workspace, where the format counts it


class SourceImports(BaseModel):
    source: SourceRef
    format: str | None
    imports: list[ImportView]


class ImportsPage(BaseModel):
    context: Context
    sources: list[SourceImports]


class ChangeItem(BaseModel):
    kind: str                        # device | installation | application | person | asset | record | link
    name: str
    detail: str


class Comparison(BaseModel):
    context: Context
    source: SourceRef
    base: ImportView | None
    target: ImportView | None
    comparable: bool
    reasons: list[str]               # why not, when not
    added: list[ChangeItem]
    removed: list[ChangeItem]        # listed before and not listed now; never a claim that it is gone
    changed: list[ChangeItem]
    unchanged: int                   # repeat sightings, collapsed into a count
    notes: list[str]


class DigestItem(BaseModel):
    id: str
    title: str
    subject: Subject
    first_seen: str | None
    because: str | None = None       # for a resolved item: why it is no longer counted, and where its record is
    console: str | None = None


class Digest(BaseModel):
    context: Context
    period: dict[str, str]
    counts: dict[str, int]
    new: list[DigestItem]
    unresolved: list[DigestItem]
    resolved: list[DigestItem]
    unknown: list[DigestItem]
    sources_not_current: list[SourceHealth]
    text: str
    note: str
    reconciles: list[str] = []       # how these counts sit beside Today and "What changed"


def _format_of(connector: str) -> str | None:
    return next((fmt for fmt, name in csvio.CONNECTOR.items() if name == connector), None)


class History:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- imports --

    def _runs(self, view: View) -> dict[str, list[StoredRun]]:
        """Runs of each source the caller can see, oldest source time first."""
        runs: dict[str, list[StoredRun]] = {}
        for run in self.inv.store.runs(view.tenant.id):
            cfg = view.scope_cfg.get(run.scope_key)
            if cfg is not None and view.ctx.can_see(cfg.environment):
                runs.setdefault(run.scope_key, []).append(run)
        for listed in runs.values():
            listed.sort(key=lambda r: (r.ended_at, r.run_id))
        return runs

    def _import(self, view: View, run: StoredRun, first_complete: StoredRun | None, coverage: dict) -> ImportView:
        held = coverage.get((run.scope_key, run.run_id))
        return ImportView(
            id=make_id("imp", view.tenant.id, run.scope_key, run.run_id), collected_at=iso(run.ended_at),
            received_at=iso(run.received_at), complete=run.complete, reason_codes=list(run.reason_codes),
            rows=run.rows_received, baseline=first_complete is not None and first_complete.run_id == run.run_id,
            coverage=CoverageRef(measure=held["measure"], in_file=held["in_file"], kept=held["kept"]) if held else None)

    def _views(self, view: View, runs: list[StoredRun]) -> dict[str, ImportView]:
        first = next((r for r in runs if r.complete), None)
        coverage = self.ws._coverage_events(view.tenant.id)
        return {r.run_id: self._import(view, r, first, coverage) for r in runs}

    def imports_list(self, ctx: AuthContext) -> ImportsPage:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        sources = []
        for scope_key, runs in self._runs(view).items():
            views = self._views(view, runs)
            sources.append(SourceImports(
                source=view.source(scope_key), format=_format_of(view.scope_cfg[scope_key].connector),
                imports=[views[r.run_id] for r in reversed(runs)]))
        sources.sort(key=lambda s: (s.source.label or "", s.source.scope_id))
        unknowns = ["Imports are listed by the time the source says they were collected, not by when they arrived."]
        return ImportsPage(context=self.ws._context(view, "/#/sources", unknowns), sources=sources)

    # -- comparison --

    def change_compare(self, ctx: AuthContext, source: str, base: str | None = None,
                       target: str | None = None) -> Comparison:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        by_id = {view.tenant.scope_id(key): key for key, cfg in view.scope_cfg.items()
                 if view.ctx.can_see(cfg.environment)}
        scope_key = by_id.get(source) if valid_id(source, "scp") else None
        if scope_key is None:
            raise NotFound()
        runs = self._runs(view).get(scope_key, [])
        views = self._views(view, runs)
        named = {views[r.run_id].id: r for r in runs}
        for wanted in (base, target):
            if wanted is not None and (not valid_id(wanted, "imp") or wanted not in named):
                raise NotFound()          # missing, malformed or an import of another source: all the same
        complete = [r for r in runs if r.complete]
        later = named[target] if target else (complete[-1] if complete else None)
        if base:
            earlier = named[base]
        else:
            before = [r for r in complete if later is not None and (r.ended_at, r.run_id) < (later.ended_at, later.run_id)]
            earlier = before[-1] if before else None
        if earlier is not None and later is not None and (earlier.ended_at, earlier.run_id) > (later.ended_at, later.run_id):
            earlier, later = later, earlier

        cfg = view.scope_cfg[scope_key]
        register = cfg.mode == "incremental" and cfg.has(Capability.REGISTRY)
        reasons: list[str] = []
        if later is None:
            reasons.append("This source has no complete import yet. A comparison needs two.")
        elif earlier is None:
            reasons.append("This source has one complete import so far. A comparison needs two.")
        elif earlier.run_id == later.run_id:
            reasons.append("The base and the target are the same import.")
        else:
            for run in (earlier, later):
                if not run.complete:
                    reasons.append(f"The import collected {iso(run.ended_at)} was incomplete "
                                   f"({', '.join(run.reason_codes) or 'no reason recorded'}). Nothing is concluded "
                                   "from what it did not list.")
            if cfg.mode == "incremental" and not register:
                reasons.append("This source reports events as they happen, not a list of what exists. Its imports "
                               "are not snapshots and are not compared.")
            a, b = views[earlier.run_id].coverage, views[later.run_id].coverage
            if (a is not None and a.kept < a.in_file) != (b is not None and b.kept < b.in_file):
                noun = NOUN[(a or b).measure]
                said = lambda c, run: (f"{c.kept} of {c.in_file}" if c else "all")      # noqa: E731
                reasons.append(f"The earlier import covered {said(a, earlier)} {noun} and the later covered "
                               f"{said(b, later)}. A difference in what was covered is not a change in the estate.")
        added: list[ChangeItem] = []
        removed: list[ChangeItem] = []
        changed: list[ChangeItem] = []
        unchanged = 0
        if not reasons:
            diff = self._register_diff if register else self._snapshot_diff
            added, removed, changed, unchanged = diff(view, cfg, earlier, later)
        order = lambda item: (item.kind, item.name)                                   # noqa: E731
        notes = ["Repeat sightings are counted as unchanged, not listed.",
                 "Only what this one source lists is compared. Other sources may say something different."]
        return Comparison(
            context=self.ws._context(view, "/#/inventory/changes"), source=view.source(scope_key),
            base=views[earlier.run_id] if earlier else None, target=views[later.run_id] if later else None,
            comparable=not reasons, reasons=reasons, added=sorted(added, key=order), removed=sorted(removed, key=order),
            changed=sorted(changed, key=order), unchanged=unchanged, notes=notes)

    def _snapshot_diff(self, view: View, cfg, earlier: StoredRun, later: StoredRun):
        tenant_id = view.tenant.id
        listed: dict[str, set[str]] = {earlier.run_id: set(), later.run_id: set()}
        for scope_key, run_id, item in self.inv.store.run_items(tenant_id):
            if scope_key == cfg.key and run_id in listed:
                listed[run_id].add(item)
        # What each item is called, and what each import said about it, from the rows the source sent.
        label: dict[str, tuple[str, str]] = {}
        said: dict[str, list[tuple]] = {}
        for stored in self.inv.store.observations(tenant_id):
            if stored.scope_key != cfg.key:
                continue
            model = OBSERVATION.validate_python(stored.payload)
            item = snapshot_item(tenant_id, cfg, model)
            if item is None:
                continue
            kind = model.kind
            if kind == "object_seen":
                label[item] = ("device" if model.resource_kind.value == "endpoint" else "record", model.subject.id)
                facts = {"state": model.state}
            elif kind == "installation_seen":
                label[item] = ("installation", f"{model.product_name} on {model.subject.id}")
                facts = {"version": model.version}
            elif kind == "software_reported":
                label[item] = ("application", model.product_name)
                facts = {"device count": model.device_count, "version": model.version}
            elif kind == "person_listed":
                label[item] = ("person", model.display_name)
                facts = {"status": model.status, "end date": model.end_date}
            else:
                label[item] = ("link", f"{model.subject.id} {model.predicate.value.lower()} {model.object.id}")
                facts = {}
            said.setdefault(item, []).append((stored.occurred_at, facts))

        def at(item: str, run: StoredRun) -> dict:
            known = [facts for when, facts in said.get(item, []) if when <= run.ended_at]
            return known[-1] if known else {}

        added, removed, changed, unchanged = [], [], [], 0
        for item in listed[later.run_id] - listed[earlier.run_id]:
            kind, name = label.get(item, ("record", "unnamed"))
            added.append(ChangeItem(kind=kind, name=name, detail="Listed in the later import and not in the earlier one."))
        for item in listed[earlier.run_id] - listed[later.run_id]:
            kind, name = label.get(item, ("record", "unnamed"))
            removed.append(ChangeItem(kind=kind, name=name, detail=NOT_LISTED))
        for item in listed[earlier.run_id] & listed[later.run_id]:
            was, now = at(item, earlier), at(item, later)
            differs = [f"{name} {was.get(name) or 'not stated'} in the earlier import, {now.get(name) or 'not stated'} "
                       "in the later" for name in now if was.get(name) != now.get(name)]
            if differs:
                kind, name = label.get(item, ("record", "unnamed"))
                changed.append(ChangeItem(kind=kind, name=name, detail=cap("; ".join(differs)) + "."))
            else:
                unchanged += 1
        return added, removed, changed, unchanged

    def _register_diff(self, view: View, cfg, earlier: StoredRun, later: StoredRun):
        declared: dict[str, dict[str, dict]] = {earlier.run_id: {}, later.run_id: {}}
        for stored in self.inv.store.observations(view.tenant.id):
            if stored.scope_key == cfg.key and stored.run_id in declared and stored.kind == "agent_declared":
                declared[stored.run_id][stored.payload["agent_key"]] = stored.payload
        was, now = declared[earlier.run_id], declared[later.run_id]
        name = lambda row: row.get("display_name") or row["agent_key"]                # noqa: E731
        added = [ChangeItem(kind="asset", name=name(now[key]), detail="Listed in the later file and not in the earlier one.")
                 for key in now.keys() - was.keys()]
        removed = [ChangeItem(kind="asset", name=name(was[key]), detail=REGISTER_NOT_LISTED)
                   for key in was.keys() - now.keys()]
        changed, unchanged = [], 0
        for key in was.keys() & now.keys():
            fields = list(dict.fromkeys(said for field, said in REGISTER_FIELDS if was[key].get(field) != now[key].get(field)))
            if fields:
                changed.append(ChangeItem(kind="asset", name=name(now[key]), detail=f"Changed: {', '.join(fields)}."))
            else:
                unchanged += 1
        return added, removed, changed, unchanged

    # -- weekly digest preview --

    def digest_preview(self, ctx: AuthContext) -> Digest:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        start = view.now - timedelta(days=DIGEST_DAYS)
        now = self.ws.findings(self.ws.analysis(view))
        # The week before is read with what had been recorded by then, and nothing recorded since.
        then = self.ws.findings(self.ws.analysis(self.inv.view(ctx, as_of=start)))
        before, still = {f.id for f in then}, {f.id for f in now}

        item = lambda f: DigestItem(id=f.id, title=f.title, subject=f.subject, first_seen=f.first_seen)   # noqa: E731
        new, unresolved, unknown = [], [], []
        for finding in now:
            if finding.status == "cannot_recheck" or finding.confidence == "unknown":
                unknown.append(item(finding))       # an item that cannot be rechecked is not counted as still true
            elif not finding.baseline and (finding.id not in before or self._since(finding, start)):
                new.append(item(finding))
            else:
                unresolved.append(item(finding))
        # An item leaves only when evidence confirms it: a source that went quiet keeps it open as unknown.
        resolved = [item(f).model_copy(update={"because": RESOLVED_BECAUSE, "console": _console(f.subject)})
                    for f in then if f.id not in still]
        context = self.ws._context(view, "/#/reports")
        stale = [s for s in context.sources if s.status != "fresh"]
        counts = {"new": len(new), "unresolved": len(unresolved), "resolved": len(resolved), "unknown": len(unknown)}
        period = {"from": iso(start), "to": iso(view.now)}

        lines = ["DeputyGuard weekly digest (preview)", context.workspace.label,
                 f"{period['from'][:10]} to {period['to'][:10]}", "",
                 f"New: {counts['new']}", f"Unresolved: {counts['unresolved']}", f"Resolved: {counts['resolved']}",
                 f"Unknown: {counts['unknown']}"]
        for heading, items in (("New this week", new), ("Still open", unresolved), ("Resolved this week", resolved),
                               ("Could not be rechecked", unknown)):
            if items:
                lines += ["", heading] + [f"- {i.title}" for i in items]
        if stale:
            lines += ["", "Sources out of date"] + [
                f"- {s.label}: {s.status.replace('_', ' ')}"
                + (f", covers up to {s.last_observed_at[:10]}" if s.last_observed_at else "") for s in stale]
        for statement in self.ws._partial_coverage(view):
            lines += ["", statement]
        reconciles = self._reconciles(ctx, counts)
        lines += ["", "How this fits with the Workbench and What changed"] + [f"- {sentence}" for sentence in reconciles]
        lines += ["", DIGEST_NOTE]
        return Digest(context=context, period=period, counts=counts, new=new, unresolved=unresolved,
                      resolved=resolved, unknown=unknown, sources_not_current=stale, text="\n".join(lines),
                      note=DIGEST_NOTE, reconciles=reconciles)

    def _reconciles(self, ctx: AuthContext, counts: dict[str, int]) -> list[str]:
        """One account of three screens that count different things, so that none of them contradicts another."""
        today = self.ws.findings_list(ctx)
        open_findings = counts["new"] + counts["unresolved"] + counts["unknown"]
        others = [(len(today.access_requests), "access request", "access requests"),
                  (len(today.quarantines) + len(today.retirements) + len(today.destructions), "case", "cases"),
                  (len(today.reviews_due), "review that is due", "reviews that are due"),
                  (len(today.source_tasks), "source task", "source tasks"),
                  (len(today.waiting_for_evidence), "source that is out of date", "sources that are out of date")]
        named = [f"{n} {one if n == 1 else many}" for n, one, many in others if n]
        sentences = [
            f"This digest counts findings only: {open_findings} open now "
            f"({counts['new']} new, {counts['unresolved']} still open, {counts['unknown']} that could not be "
            "rechecked)."]
        sentences.append(
            "The Workbench also lists " + (", ".join(named[:-1]) + " and " + named[-1] if len(named) > 1 else named[0])
            + ", which are not findings and are not counted here." if named else
            "The Workbench lists nothing beyond these findings just now.")
        if counts["resolved"]:
            sentences.append(
                f"{counts['resolved']} finding{' was' if counts['resolved'] == 1 else 's were'} open a week ago and "
                f"{'is' if counts['resolved'] == 1 else 'are'} not open now. A finding closes when a source reports "
                "a change or when somebody records an owner, an answer or a decision here. \"What changed\" lists "
                "only what sources reported, so it can stay the same while a finding is resolved; what a person "
                "recorded is on the page of the system it is about.")
        else:
            sentences.append("\"What changed\" lists what sources reported since each one's first import. It does "
                             "not list what people recorded here.")
        return sentences

    def changes_note(self, ctx: AuthContext, view: View, listed: int) -> str:
        """Said on "What changed": what that list is, and why the digest can count something it does not show."""
        start = view.now - timedelta(days=DIGEST_DAYS)
        still = {f.id for f in self.ws.findings(self.ws.analysis(view))}
        then = self.ws.findings(self.ws.analysis(self.inv.view(ctx, as_of=start)))
        resolved = sum(1 for f in then if f.id not in still)
        text = ("This list holds what the sources reported since each one's first import"
                + (f": {listed} change{'' if listed == 1 else 's'}." if listed else ", and none has reported a change."))
        text += (" What people recorded here (an owner, an answer, a decision) is not a source change. It is on the "
                 "page of the system it is about.")
        if resolved:
            text += (f" That is why the weekly digest counts {resolved} finding{'' if resolved == 1 else 's'} "
                     "resolved this week while this list may show nothing new.")
        return text

    @staticmethod
    def _since(finding: Finding, start) -> bool:
        return bool(finding.first_seen) and parse_timestamp(finding.first_seen) >= start


def _console(subject: Subject) -> str | None:
    route = {"asset": "asset", "product": "product", "person": "owners"}.get(subject.type)
    return f"/#/{route}/{subject.id}" if route and subject.id else None


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]
