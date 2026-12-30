"""Out-of-service, retirement and disposal cases, access requests, and what records a system leaves.

Gap package ``cases``. What joins the three kinds of case, and what a person working one needs beside the model's
answer: a desk of what waits on them and what they have cleared, a named person on a hand-off, a report for an
auditor, a bundle whose entries are linked by a hash, guidance for IT while a preservation hold stands with the
question put to counsel and counsel's answer, holds on neighbouring systems, a case for one deployment, rules at
the level of one operation, and a reviewer's refusal of new access.

Everything here is a record of this workspace or a read of one. Nothing is sent, preserved, deleted, switched
off or put in place by it, no value a caller sends becomes a proof, and no sentence is a legal conclusion.
"""
from __future__ import annotations

import re
from datetime import timedelta

from pydantic import BaseModel, ConfigDict

from ..authz import ROLE_TITLES, AuthContext
from ..domain import canonical_json, iso, make_id, sha256
from ..errors import InvalidRequest, NotFound, NotPending, StaleRevision
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from ..service import valid_id

NAME = "cases"
# A question to counsel is IT's or the security lead's to ask and counsel's alone to answer. A rule about one
# operation is set by the people who run the workspace or its compliance record.
GRANTS: dict[str, frozenset[str]] = {
    "technician": frozenset({"hold_questions.ask", "operation_rules.manage"}),
    "security": frozenset({"hold_questions.ask", "operation_rules.manage"}),
    "compliance": frozenset({"operation_rules.manage"}),
    "legal": frozenset({"hold_questions.answer"}),
}
SETTINGS: tuple[Setting, ...] = ()

SIMULATION = ("Simulation. DeputyGuard changed nothing in any other system, sent nothing and preserved or deleted "
              "nothing: this is a record of what people decided and what each system reported.")
ANSWERS = {"may_proceed": "This may go ahead", "capture_first": "Capture first, then this may go ahead",
           "do_not_proceed": "Do not start this"}
VENDOR_WARNING = ("A vendor may delete a workspace, its history and its logs when an account, a seat or a "
                  "subscription is switched off or cancelled. Ask the vendor in writing what a shutdown deletes, "
                  "and capture it first.")
GUIDANCE_SAYS = ("Guidance for IT, not a legal conclusion. Counsel decides what has to be preserved and answers the "
                 "question below. DeputyGuard preserves and deletes nothing itself: it records who asked, what was "
                 "answered and when.")
OPERATIONS_RULED = ("read", "write", "delete", "send")
# How one kind of operation counts as use. Fixed rules of this build, applied to fixture signals.
FIXED_RULES = (
    {"operation": "embeddings",
     "counts_when": "The provider reports the request completed and a positive count of items embedded.",
     "says": "An embeddings call counts as use only on an authoritative completion with a positive item count. A "
             "request that was sent, or one with no count, is not evidence that anything was embedded."},
    {"operation": "cache_hit",
     "counts_when": "Never as fresh computation.",
     "says": "A cache hit is a response that was served again. It is not counted as a new run of the model, and it "
             "is kept apart from one."},
)
BUNDLE_SAYS = ("Each entry carries the hash of the one before it. The chain is worked out from this workspace's log "
               "each time it is read: it shows that these entries are in this order and say what they said when "
               "they were stored on this computer. It is not a signature, and it proves nothing about any other "
               "system.")
PROOF = re.compile(r"[a-z]{2,4}_[0-9a-f]{20}")
CASE_KINDS = {"qtn": ("quarantine", "quarantine_", "Out of service (quarantine)"),
              "ret": ("retirement", "retirement_", "Retirement"),
              "dst": ("destruction", "destruction_", "Disposal")}
# What the most cautious reading of a system's cases is, most cautious first.
STAGE_WORDS = {"in_service": "In service", "out_of_service": "Out of service (quarantine)", "retiring": "Being retired",
               "retired": "Retired", "disposal": "Disposal under way"}


class Answer(BaseModel):
    """One answer of this package. Its fields are those the method that made it sets."""

    model_config = ConfigDict(extra="allow")


def operation_use(events) -> dict:
    """What a run of signals may be read as, with two rules the signal reader does not have.

    An embeddings call counts once for each logical call, and only on a final, successful report with a positive
    whole count of items, a logical identifier, a scope and a tenant. A response served from a cache is a cache
    hit: it is counted apart and never as a completed generation. Whether an event is trusted is decided before
    it arrives here; an event that is not trusted counts for nothing."""
    from .. import signals

    seen: list[str] = []
    generations, embeddings, cache_hits = set(), set(), set()

    def note(label: str) -> None:
        if label not in seen:
            seen.append(label)

    for event in events:
        if event.get("trusted") is not True:
            note("unverified")
            continue
        kind = event.get("kind")
        key = ((event["tenant"], event["scope"], event["logical_id"])
               if event.get("tenant") and event.get("scope") and event.get("logical_id") else None)
        done = event.get("final") is True and event.get("success") is True and key is not None
        if kind == "embedding":
            if done and signals._whole(event.get("items")) and event["items"] > 0:     # noqa: SLF001
                embeddings.add(key)
                note("embedding")
            else:
                note("unresolved")
        elif kind == "response" and event.get("cache_hit") is True:
            if done:
                cache_hits.add(key)
                note("cache_hit")
            else:
                note("unresolved")
        elif kind == "response":
            found = signals.completion(event)
            if found is None:
                note("unresolved")
            else:
                generations.add(found)
                note("generation")
        else:
            note(signals.RULES.get(kind, "unknown"))
    # One logical call is one thing: a call first served fresh and later from a cache is still one generation.
    cache_only = cache_hits - generations
    return {"observations": seen, "generations": len(generations), "embeddings": len(embeddings),
            "cache_hits": len(cache_only),
            "says": (f"{len(generations)} completed generation{'' if len(generations) == 1 else 's'}, "
                     f"{len(embeddings)} completed embeddings call{'' if len(embeddings) == 1 else 's'}, "
                     f"{len(cache_only)} served from a cache. A cache hit is not a fresh computation and is never "
                     "counted as one.")}


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks

    # -- shared --

    def _says(self, tenant_id: str):
        base = self.ws.ext("base")
        known = base._known(tenant_id)                                      # noqa: SLF001  (one read per answer)
        return lambda key, name=None: base.person(tenant_id, key, name=name, known=known).says

    @staticmethod
    def _name(agent) -> str:
        return agent.display_name or agent.key or "Unnamed system"

    def _asset(self, agent) -> dict:
        return {"id": agent.id, "name": self._name(agent)}

    # -- G-062: what IT may do to a system under hold, with the question to counsel and counsel's answer --

    def _questions(self, tenant_id: str, asset_id: str | None = None) -> list[dict]:
        says = self._says(tenant_id)
        found: dict[str, dict] = {}
        for event in self.inv.store.events(tenant_id):
            p = event.payload
            if event.kind == "counsel_question_asked":
                found[event.subject] = {
                    "id": event.subject, "asset_id": p["asset_id"], "question": p["question"],
                    "proposed": p.get("proposed"), "asked_by": event.actor,
                    "asked_by_says": says(event.actor, event.actor_name), "asked_at": iso(event.at),
                    "recorded_at": iso(event.recorded_at) if event.recorded_at else None, "answers": [],
                    "answer": None}
            elif event.kind == "counsel_question_answered" and event.subject in found:
                answer = {"decision": p["decision"], "decision_says": ANSWERS[p["decision"]], "text": p["text"],
                          "by": event.actor, "by_says": says(event.actor, event.actor_name), "at": iso(event.at),
                          "recorded_at": iso(event.recorded_at) if event.recorded_at else None}
                found[event.subject]["answers"].append(answer)
                found[event.subject]["answer"] = answer
        return [q for q in found.values() if asset_id is None or q["asset_id"] == asset_id]

    def counsel_answer(self, tenant_id: str, asset_id: str) -> dict | None:
        """Counsel's latest answer about this system, with the question it answers. None until one is recorded."""
        answered = [q for q in self._questions(tenant_id, asset_id) if q["answer"]]
        if not answered:
            return None
        latest = max(answered, key=lambda q: q["answer"]["at"])
        return {**{k: latest["answer"][k] for k in ("decision", "decision_says", "text", "by_says", "at")},
                "question": latest["question"]}

    def hold_guidance(self, ctx: AuthContext, asset_id: str) -> Answer:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        hold = self.ws.quarantines._hold(view, agent.id)                   # noqa: SLF001
        name = self._name(agent)
        capture: list[str] = []
        if hold["held"]:
            plan = an.exit_plan(agent)
            capture = [f"{name}'s configuration and the definitions of what starts it, exported as they stand now.",
                       "Run history, logs and outputs kept by the platform it runs on, before an account or a "
                       "subscription is switched off."]
            capture += [f"{d.resource.display_name or d.resource.native.id}: what it holds, before access to it is "
                        "denied, moved or removed." for d in plan.data_remaining]
            capture += [f"{p.resource.display_name or p.resource.native.id}: the listing that shows what {name} "
                        "could reach there, before its access is taken away. The resource itself stays in place."
                        for p in plan.preserve]
            capture.append("Which credential references it used. Never copy a credential's value.")
        questions = self._questions(view.tenant.id, agent.id)
        return Answer(
            asset=self._asset(agent), as_of=iso(view.now), held=hold["held"], reference=hold["reference"],
            capture_first=list(dict.fromkeys(capture)), vendor_warning=VENDOR_WARNING if hold["held"] else None,
            steps_note=("While the hold stands, every step that switches something off or takes access away is "
                        "marked on the case and in each message for an administrator, with counsel's answer once "
                        "there is one. The mark refuses nothing: a person decides." if hold["held"] else None),
            questions=questions, answer=hold["answer"],
            can={"ask": hold["held"] and ctx.allows("hold_questions.ask") and not view.tenant.synthetic,
                 "answer": ctx.allows("hold_questions.answer") and not view.tenant.synthetic},
            says=GUIDANCE_SAYS if hold["held"] else
            "No preservation hold is recorded on this system. That is what this workspace has been told, not proof "
            "that none exists.")

    def hold_question_ask(self, ctx: AuthContext, asset_id: str, question: str, proposed: str | None = None) -> Answer:
        """Record IT's question to counsel about a held system. Nothing is sent: counsel reads it here."""
        view, _ = self.ws._open(ctx, "hold_questions.ask")
        agent = self.ws._agent(view, asset_id)
        asked = self.ws.typed_text(question, "question", 400)
        plan = self.ws.typed_text(proposed, "proposed", 400, required=False)
        if not self.ws.quarantines._hold(view, agent.id)["held"]:          # noqa: SLF001
            raise NotPending("No preservation hold is recorded on this system, so there is nothing to ask counsel "
                             "about here.")
        number = len(self.inv.store.events(view.tenant.id, "counsel_question_asked")) + 1
        self.inv.store.append_event(
            view.tenant.id, "counsel_question_asked", subject=make_id("hqn", view.tenant.id, agent.id, str(number)),
            actor=ctx.principal, at=self.inv.clock(),
            payload={"asset_id": agent.id, "question": asked, **({"proposed": plan} if plan else {})})
        return self.hold_guidance(ctx, asset_id)

    def hold_question_answer(self, ctx: AuthContext, question_id: str, decision: str, text: str) -> Answer:
        """Counsel's answer to one question. A later answer stands over an earlier one; both are kept."""
        view, _ = self.ws._open(ctx, "hold_questions.answer")
        found = next((q for q in self._questions(view.tenant.id) if q["id"] == question_id), None) \
            if _own_id(question_id, "hqn") else None
        if found is None:
            raise NotFound()
        if decision not in ANSWERS:
            raise InvalidRequest("decision must be may_proceed, capture_first or do_not_proceed.")
        said = self.ws.typed_text(text, "text", 600)
        self.inv.store.append_event(view.tenant.id, "counsel_question_answered", subject=question_id,
                                    actor=ctx.principal, at=self.inv.clock(),
                                    payload={"decision": decision, "text": said})
        return self.hold_guidance(ctx, found["asset_id"])

    # -- G-063: holds on systems that share an account or a folder --

    def _shares(self, an, agent) -> dict[str, str]:
        """What this system uses that another could share: the account it runs as, and what it can reach."""
        shared: dict[str, str] = {}
        answers = (an.decisions.contracts.get(agent.key) if an.decisions and agent.key else None) or {}
        if answers.get("runs_as"):
            shared[answers["runs_as"].strip().casefold()] = answers["runs_as"].strip()
        for step in an.exit_plan(agent).steps:
            if step.kind == "detach_binding" and step.name:
                shared[step.name.casefold()] = step.name
        for capability in an.capabilities(agent):
            if capability.certainty == "unknown":
                continue
            name = capability.resource.display_name or capability.resource.native.id
            shared[name.casefold()] = name
        return shared

    def holds_near(self, ctx: AuthContext, asset_id: str) -> Answer:
        """Holds on this system and on systems that share an account or a folder with it.

        One line for each system however many matters hold it, with a routing reference, when the first hold
        still standing was placed and by whom. Never a matter's title, number or count."""
        from .. import preservation

        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        held = preservation.in_force(self.inv.store, view.tenant.id, view.now)
        says = self._says(view.tenant.id)

        def line(found) -> dict:
            first = min(held[found.id], key=lambda h: h["at"])
            return {"asset": self._asset(found), "reference": preservation.reference(view.tenant.id, found.id),
                    "placed_at": iso(first["at"]), "placed_by_says": says(first["by"])}

        mine = self._shares(an, agent)
        near = []
        for other in view.p.agents.values():
            if other.id == agent.id or other.id not in held or not view.agent_visible(other):
                continue
            theirs = self._shares(an, other)
            common = sorted(mine[key] for key in mine if key in theirs)
            if common:
                near.append({**line(other), "shares": common,
                             "says": f"{self._name(other)} is under a preservation hold and shares {_names(common)} "
                                     "with this system. A change to what they share can reach what is held."})
        near.sort(key=lambda n: n["asset"]["name"])
        return Answer(
            asset=self._asset(agent), as_of=iso(view.now), own=line(agent) if agent.id in held else None, near=near,
            says=("Preservation is required on what is listed here. Ask Legal with the reference; the matter itself "
                  "is counsel's and is not shown." if near or agent.id in held else
                  "No hold is recorded on this system or on a system that shares an account or a folder with it. "
                  "That is what this workspace has been told, not proof that none exists."))

    # -- G-021, G-091, G-034, G-104: hand-offs and reports on an out-of-service case --

    def quarantine_assign(self, ctx: AuthContext, case_id: str, control: str, person_id: str,
                          due_on: str | None = None):
        return self.ws.quarantines.assign(ctx, case_id, control, person_id, due_on)

    def quarantine_tasks_all(self, ctx: AuthContext, case_id: str, operation_key: str):
        return self.ws.quarantines.tasks_all(ctx, case_id, operation_key)

    def quarantine_reports(self, ctx: AuthContext, case_id: str, collected_at: str, rows: list, file_name: str):
        """Reports from a file a person chose, kept with the file's name and who brought it in."""
        return self.ws.quarantines.readings(ctx, case_id, collected_at, rows, file_name=file_name)

    def quarantine_recheck_read(self, ctx: AuthContext, case_id: str) -> Answer:
        """Ask for fresh reports of every open check, then read the connected sources that govern one.

        A recheck is recorded as asked whether or not a source is connected. What a source reports goes through
        the case's own import, so the same rules decide what is accepted. After a release plan is approved the
        same read brings in what the connected sources report since the approval."""
        from ..connectors import NotEnrolled

        q = self.ws.quarantines
        self.inv.require(ctx, "quarantine.manage")
        before = q.status(ctx, case_id)
        open_refs = [k["ref"] for k in before.checks if k["state"] not in ("verified", "reported")]
        if before.state != "open":
            raise NotPending("Fresh reports are asked for on an open case.")
        asked = q.recheck(ctx, case_id).asked_for if open_refs else None
        connected, read, new, sources, missing = True, 0, 0, [], []
        try:
            got = self.ws.connectors.collect_for(ctx, q, case_id, "quarantine.manage")
            sources = [{"title": s["title"], "read": s["rows"]} for s in got.source]
            read, new = sum(s["rows"] for s in got.source), got.accepted
            missing = [n["title"] for n in got.not_connected]
        except NotEnrolled:
            connected = False
        after = q.status(ctx, case_id)
        still = [k["ref"] for k in after.checks if k["state"] not in ("verified", "reported")]
        answered = [ref for ref in open_refs if ref not in still]
        if not connected:
            says = ("No connected source governs a check of this case, so nothing was read. The list of who to ask "
                    "for what stands.")
        else:
            says = (f"Read {_count(read, 'report')} from {_names(s['title'] for s in sources) or 'no source'}. "
                    + (f"{_count(new, 'report')} {'was' if new == 1 else 'were'} new to this case."
                       if new else "Nothing new: all of it was already on this case.")
                    + (f" Not connected: {_names(missing)}." if missing else ""))
        # After a release plan is approved, what the connected sources report from then on is listed beside the
        # release checks. It is not one of them: those come from the people who own what was restored.
        release = None
        if after.release:
            approved = [line["at"] for line in after.history if line["type"] == "quarantine_release_decided"
                        and after.release["state"] in ("approved", "released", "failed")]
            since = approved[-1] if approved else None
            reports = [{"check": r["check"], "label": r["label"], "source": r["source"], "result": r["result"],
                        "occurred_at": r["occurred_at"], "collected_at": r["collected_at"],
                        "says": f"{r['source']} reports {r['result']} at {r['occurred_at']}."}
                       for r in after.readings if r["via"] and since and r["collected_at"] > since]
            release = {"state": after.release["state"], "checks": after.release["checks"], "since": since,
                       "reports": reports,
                       "says": ("What the connected sources report since the release plan was approved. A release is "
                                "checked by its own three checks, which come from the people who own what was "
                                "restored. No connected source governs one of them.")}
        return Answer(case=after, asked=asked["items"] if asked else [], connected=connected, read=read, new=new,
                      sources=sources, not_connected=missing, answered=answered, still_open=still,
                      release=release, says=says)

    # -- G-109: a case for one deployment --

    def asset_deployments(self, ctx: AuthContext, asset_id: str) -> Answer:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        q = self.ws.quarantines
        whole = len(q._scope(view, an, agent)["controls"])                 # noqa: SLF001
        rows = []
        for deployment in an.deployments(agent):
            scope = q._scope(view, an, agent, deployment)                  # noqa: SLF001
            rows.append({"id": deployment.id, "label": q.deployment_label(view, deployment),
                         "environment": deployment.environment, "revision": deployment.revision_label,
                         "checks": len(scope["controls"]),
                         "told_apart_by": _names(sorted({view.scope_cfg[k].label or k for k in
                                                         view.p.nodes[deployment.runtime_id].scope_keys
                                                         if k in view.scope_cfg})) or "its source"})
        rows.sort(key=lambda r: r["label"])
        cases = [{"number": row.number, "id": row.id, "deployment": row.deployment, "state": row.state,
                  "headline": row.headline} for row in q.cases_list(ctx).cases
                 if row.asset.id == agent.id and row.deployment]
        several = len(rows) > 1
        return Answer(
            asset=self._asset(agent), deployments=rows, checks_for_whole_system=whole, cases=cases,
            can_scope=several and ctx.allows("quarantine.manage") and agent.lifecycle == "registered"
            and bool(agent.key) and not view.tenant.synthetic,
            says=("A source tells the places this system runs apart, so a case can cover one of them. The others stay "
                  "outside that case and are named on it." if several else
                  "No source read here tells apart more than one place this system runs, so a case covers the "
                  "system as a whole."))

    def deployment_case(self, ctx: AuthContext, asset_id: str, deployment_id: str, **raw):
        """Draft an out-of-service case that covers one deployment. The same draft as any other, with a narrower list."""
        return self.ws.quarantines.request(ctx, asset_id=asset_id, deployment_id=deployment_id, **raw)

    # -- G-110: named review cadences --

    def cases_templates(self, ctx: AuthContext) -> Answer:
        from ..quarantines import TEMPLATES

        self.inv.require(ctx, "inventory.read")
        today = self.inv.clock().date()
        return Answer(templates=[{**t, "review_on": (today + timedelta(days=t["review_after_days"])).isoformat()}
                                 for t in TEMPLATES],
                      says="A template fills in a check-back date and how often fresh reports are asked for. It decides "
                           "nothing: no timer acts when a date passes, and a person checks the case.")

    # -- G-053: one report of an out-of-service case, for an auditor --

    def quarantine_report(self, ctx: AuthContext, case_id: str) -> Answer:
        v = self.ws.quarantines.status(ctx, case_id)
        tenant = self.inv.view(ctx).tenant
        says = self._says(tenant.id)
        word = "Confirmed" if v.verification["in_plan"] else "Reported"
        checks = [{"ref": k["ref"], "label": k["label"], "group": k["group"], "confirmed_by": k["authority"],
                   "state": k["state"], "state_says": word if k["state"] in ("verified", "reported") else
                   {"open": "Open", "stale": "Out of date", "unknown": "Cannot be read",
                    "contradicted": "Contradicted"}.get(k["state"], k["state"]),
                   "reason": k["reason"], "basis": k["basis"], "who": k["who_says"]} for k in v.checks]
        evidence = [{"id": r["id"], "check": r["check"], "label": r["label"], "source": r["source"],
                     "result": r["result"], "occurred_at": r["occurred_at"], "collected_at": r["collected_at"],
                     "how": r["how"], "how_says": r["how_says"], "brought_by_says": r["brought_by_says"],
                     "file": r["file"], "accepted": r["accepted"], "accepted_says": r["accepted_says"],
                     "why": r["why"]} for r in v.readings]
        decided = [{"at": line["at"], "what": line["text"], "who": line["by_says"], "why": line["why"]}
                   for line in v.history if line["type"] not in ("quarantine_readings", "quarantine_task",
                                                                 "quarantine_assigned", "quarantine_recheck")]
        exposed = [v.still_exposed] + [f"{c['label']}: {c['why']}" for c in v.cannot_verify_yet]
        limits = [v.simulation,
                  "A check is confirmed only by a report from the system named for it. A request, an acknowledgment "
                  "and a person's own word are never counted.",
                  "A report brought in from a file rests on the file and on the person who brought it in. Only a "
                  "report read by a connected source came from the governing system without a person in between.",
                  "This report is a statement of this workspace's records. It is not a certificate."]
        if v.verification["note"]:
            limits.append(v.verification["note"])
        scope = {"asset": v.asset.name, "mode": v.mode, "reason": v.reason,
                 "deployment": v.deployment["label"] if v.deployment else None,
                 "outside": v.deployment["outside"] if v.deployment else [],
                 "revision": v.scope["revision"], "plan": v.scope["approval"], "kept": v.preserve,
                 "other_services": v.other_services_affected, "hold": v.hold["says"]}
        lines = [f"OUT-OF-SERVICE (QUARANTINE) REPORT    Case {v.number}",
                 f"{v.asset.name}    {v.headline}",
                 f"As of {v.as_of}. Prepared from this workspace's records for {says(ctx.principal)}.", "",
                 "SCOPE", f"  Reason: {v.reason}", f"  Mode: {v.mode}. Plan: {v.scope['approval'].replace('_', ' ')}."]
        if v.deployment:
            lines.append(f"  Covers one place it runs: {v.deployment['label']}. Outside it: "
                         f"{_names(v.deployment['outside']) or 'none listed'}.")
        if v.hold["held"]:
            lines.append(f"  A preservation hold is in force on this system (reference {v.hold['reference']}).")
        lines += ["", "CHECKS", f"  {v.count_says}"]
        how = {"system": "read from {source} by a connected source", "file": "from an uploaded file, "
               "reporting for {source}"}
        lines += [f"  {k['ref']}  {k['label']}: {k['state_says']}"
                  + (f" ({how[k['basis']['basis']].format(source=k['basis']['source'])}; collected "
                     f"{k['basis']['at']})" if k["basis"]["source"] else f". {k['reason'] or ''}".rstrip())
                  for k in checks]
        lines += ["", "EVIDENCE"]
        lines += [f"  {e['check'] or 'case'}  {e['source']} reports {e['result']} at {e['occurred_at']}; collected "
                  f"{e['collected_at']}. {e['how_says']} {e['accepted_says']}." for e in evidence] or ["  None."]
        lines += ["", "STILL EXPOSED", *[f"  {line}" for line in exposed], "", "WHO DECIDED"]
        lines += [f"  {d['at']}  {d['what']} By {d['who']}." for d in decided]
        lines += ["", "LIMITS", *[f"  {line}" for line in limits]]
        return Answer(
            id=v.id, number=v.number, title=f"Out-of-service (quarantine) report: {v.asset.name}", asset=v.asset,
            as_of=v.as_of, headline=v.headline, prepared_for=says(ctx.principal), scope=scope, checks=checks,
            answers=v.answers, count_says=v.count_says, evidence=evidence, still_exposed=exposed, decided=decided,
            waits_on=v.waits_on, review=v.review, limits=limits, simulation=v.simulation,
            sections=[{"title": t} for t in ("Scope", "Checks", "Evidence", "Still exposed", "Who decided", "Limits")],
            text="\n".join(lines))

    # -- G-055: a bundle with linked entries, and one proof by its identifier --

    def _case(self, ctx: AuthContext, case_id):
        """The case with this identifier as its own service reads it, so that what cannot be opened cannot be bundled."""
        prefix = case_id[:3] if isinstance(case_id, str) else ""
        if prefix not in CASE_KINDS or not valid_id(case_id, prefix):
            raise NotFound()
        service = {"qtn": self.ws.quarantines, "ret": self.ws.retirements, "dst": self.ws.destructions}[prefix]
        return CASE_KINDS[prefix], service.status(ctx, case_id)

    def _chain(self, tenant_id: str, case_id: str, prefix: str) -> list[dict]:
        says = self._says(tenant_id)
        entries, prev = [], None
        for event in self.inv.store.events(tenant_id):
            if event.subject != case_id or not event.kind.startswith(prefix):
                continue
            digest = "sha256:" + sha256(canonical_json(event.payload))
            link = {"n": len(entries) + 1, "prev": prev, "kind": event.kind, "at": iso(event.at), "by": event.actor,
                    "payload_digest": digest}
            entry = {**link, "hash": "sha256:" + sha256(canonical_json(link)),
                     "by_says": says(event.actor, event.actor_name),
                     "recorded_at": iso(event.recorded_at) if event.recorded_at else None, "payload": event.payload}
            entries.append(entry)
            prev = entry["hash"]
        return entries

    def case_bundle(self, ctx: AuthContext, case_id: str) -> Answer:
        (kind, prefix, title), v = self._case(ctx, case_id)
        tenant = self.inv.view(ctx).tenant
        entries = self._chain(tenant.id, case_id, prefix)
        return Answer(
            case={"id": v.id, "number": v.number, "kind": kind, "kind_says": title, "asset": v.asset,
                  "headline": v.headline, "as_of": v.as_of},
            workspace={"id": tenant.id, "label": tenant.label, "synthetic": tenant.synthetic},
            generated_at=iso(self.inv.clock()), algorithm="sha256", entries=entries,
            head=entries[-1]["hash"] if entries else None, status_report=v.status_report,
            hashed="Each hash is over n, prev, kind, at, by and payload_digest, written as canonical JSON.",
            says=BUNDLE_SAYS, simulation=SIMULATION)

    def proof_get(self, ctx: AuthContext, proof_id: str) -> Answer:
        """One report or proof by its identifier, with the entry of its case that holds it. A read, and only a read."""
        view, _ = self.ws._open(ctx)
        if not isinstance(proof_id, str) or not PROOF.fullmatch(proof_id):
            raise NotFound()
        for event in self.inv.store.events(view.tenant.id):
            rows = event.payload.get("rows") if isinstance(event.payload, dict) else None
            prefix = (event.subject or "")[:3]
            if not isinstance(rows, list) or prefix not in CASE_KINDS or not event.kind.startswith(CASE_KINDS[prefix][1]):
                continue
            row = next((r for r in rows if isinstance(r, dict) and r.get("id") == proof_id), None)
            if row is None:
                continue
            (kind, start, title), v = self._case(ctx, event.subject)
            entry = next(e for e in self._chain(view.tenant.id, event.subject, start)
                         if e["kind"] == event.kind and e["at"] == iso(event.at)
                         and any(isinstance(r, dict) and r.get("id") == proof_id for r in e["payload"].get("rows", [])))
            shown = next((r for r in getattr(v, "readings", None) or getattr(v, "receipts", []) or []
                          if r.get("id") == proof_id), {})
            return Answer(
                id=proof_id, case={"id": v.id, "number": v.number, "kind": kind, "kind_says": title, "asset": v.asset},
                check=shown.get("check"), label=shown.get("label"), source=row.get("source"), kind=row.get("kind"),
                result=row.get("result"), item=row.get("item"), occurred_at=row.get("occurred_at"),
                collected_at=event.payload.get("collected_at"), how=shown.get("how"), how_says=shown.get("how_says"),
                brought_by_says=shown.get("brought_by_says") or entry["by_says"], file=event.payload.get("file"),
                accepted=shown.get("accepted", shown.get("counted")), accepted_says=shown.get("accepted_says"),
                why=shown.get("why"),
                entry={k: entry[k] for k in ("n", "prev", "hash", "kind", "at", "by_says", "recorded_at")},
                says="What this workspace recorded when the report was brought in. It says what its source reported "
                     "then; it is not a statement about that system now. " + BUNDLE_SAYS)
        raise NotFound()

    # -- G-111: the three kinds of case on one system, read together --

    def cases_joined(self, ctx: AuthContext, asset_id: str) -> Answer:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        q, r, d = self.ws.quarantines, self.ws.retirements, self.ws.destructions
        says = self._says(view.tenant.id)
        rows: list[dict] = []
        q_cases, q_plans = q._log(view.tenant.id)                          # noqa: SLF001
        q_views = []
        for record in sorted(q_cases.values(), key=lambda c: c.seq):
            if record.body["asset_key"] != agent.key:
                continue
            v = q._view(ctx, view, an, record, q._replay(view, record, q_plans, view.now))   # noqa: SLF001
            q_views.append((record, v))
            rows.append({"kind": "quarantine", "kind_says": CASE_KINDS["qtn"][2], "id": v.id, "number": v.number,
                         "state": v.state, "headline": v.headline, "opened_at": v.requested_at,
                         "open": v.state in ("draft", "open"), "href": f"/#/quarantine/{v.id}",
                         "deployment": v.deployment["label"] if v.deployment else None})
        r_views = [v for v in r._rows(ctx, view, an) if v.asset.id == agent.id]                  # noqa: SLF001
        for v in r_views:
            rows.append({"kind": "retirement", "kind_says": CASE_KINDS["ret"][2], "id": v.id, "number": v.number,
                         "state": v.decision, "headline": v.headline, "opened_at": v.requested_at,
                         "open": v.decision in ("draft", "incomplete", "observing", "checklist_complete", "reopened"),
                         "href": f"/#/retirement/{v.id}",
                         "deployment": None})
        d_views = [v for v in d._rows(ctx, view, an) if v.asset.id == agent.id]                  # noqa: SLF001
        for v in d_views:
            rows.append({"kind": "destruction", "kind_says": CASE_KINDS["dst"][2], "id": v.id, "number": v.number,
                         "state": v.decision, "headline": v.headline, "opened_at": v.requested_at,
                         "open": v.decision not in ("cancelled", "certified_sample", "partial_disposal"),
                         "href": f"/#/destruction/{v.id}", "deployment": None})
        rows.sort(key=lambda row: (row["opened_at"], row["number"]))
        live_ret = next((v for v in r_views if v.decision != "cancelled"), None)
        for row in rows:
            later = live_ret if row["kind"] == "quarantine" and row["open"] else None
            row["superseded_by"] = later.number if later is not None and later.requested_at >= row["opened_at"] else None
            row["says"] = (f"{later.number} now decides what happens to this system. {row['number']} is still open: "
                           "close it, or keep it as the record of what was stopped." if row["superseded_by"] else None)

        # The checkpoint: whether an open out-of-service case reads stopped and cut off now, and whether it did at
        # each clearance given since.
        open_q = [(record, v) for record, v in q_views if v.state == "open"]
        if open_q:
            record, v = open_q[-1]
            holds = v.operating_state == "quarantined" and v.assurance == "verified_in_scope"
            checkpoint = {"state": "holds" if holds else "not_met", "case": v.number, "as_of": v.as_of,
                          "says": (f"{v.number} reads stopped and cut off within its checked scope as of {v.as_of}. "
                                   "Nothing was restarted to check it." if holds else
                                   f"{v.number} does not read stopped and cut off now: {v.headline}. "
                                   + v.still_exposed)}
        else:
            record, checkpoint = None, {"state": "none", "case": None, "as_of": iso(view.now),
                                        "says": "No out-of-service case is open on this system, so nothing shows "
                                                "that it was stopped and cut off before it is retired."}
        clearances = []
        for v in r_views:
            a = v.plan.get("approval") or {}
            if a.get("at"):
                clearances.append({"case": v.number, "kind": "retirement_approval", "what": "Retirement plan approved",
                                   "at": a["at"], "by_says": says(a["by"]), "state": a["state"]})
        for v in d_views:
            a = v.approval or {}
            if a.get("at"):
                clearances.append({"case": v.number, "kind": "disposal_clearance", "what": "Disposal list cleared",
                                   "at": a["at"], "by_says": says(a["by"]), "state": a["state"]})
        for c in clearances:
            then = None
            for rec, _ in q_views:
                at = parse(c["at"])
                if rec.at > at:
                    continue
                run = q._replay(view, rec, q_plans, at)                    # noqa: SLF001
                if q._state(run) == "open":                               # noqa: SLF001
                    s = run.sim.status(run.case)
                    then = "held" if (s["operating_state"] == "quarantined"
                                      and s["assurance"] == "verified_in_scope") else "not_met"
            c["checkpoint_then"] = then or "no_case"
            c["says"] = {"held": "The out-of-service checks held when this was given.",
                         "not_met": "The out-of-service checks did not hold when this was given.",
                         "no_case": "No out-of-service case was open when this was given."}[c["checkpoint_then"]]
        clearances.sort(key=lambda c: c["at"])

        # What an out-of-service case records as held or still recoverable, and whether the retirement declares it.
        carried = []
        waiting = {(h.get("item") or "").casefold() for v in r_views for h in v.recorded_in_quarantine}
        for _, v in q_views:
            for item in [*({**h, "kind": "hold"} for h in v.holds), *({**x, "kind": "recoverable"} for x in v.residuals)]:
                key = item["item"].casefold()
                on = live_ret.number if live_ret is not None and key not in waiting else None
                carried.append({"item": item["item"], "kind": item["kind"], "custodian": item["custodian"],
                                "from": v.number, "declared_on": on,
                                "says": (f"Recorded on {v.number} and declared on {on}." if on else
                                         f"Recorded on {v.number}. " + (f"Not yet declared on {live_ret.number}."
                                                                        if live_ret is not None else
                                                                        "No retirement case carries it yet."))})
        proofs_back = []
        for v in d_views:
            for receipt in v.receipts:
                if receipt.get("counted", True) is False:
                    continue
                proofs_back.append({"from": v.number, "to": live_ret.number if live_ret is not None else None,
                                    "id": receipt.get("id"), "item": receipt.get("label") or receipt.get("item"),
                                    "source": receipt.get("source"), "result": receipt.get("result"),
                                    "occurred_at": receipt.get("occurred_at")})

        # Where the cases disagree, the more cautious reading governs.
        disagreements = []
        newest_q = q_views[-1][1] if q_views else None
        if newest_q is not None and live_ret is not None and newest_q.state == "open":
            q_ok = newest_q.operating_state == "quarantined" and newest_q.assurance == "verified_in_scope"
            r_stopped = ((live_ret.verdicts.get("execution") or {}).get("state") == "stopped_in_scope"
                         and (live_ret.verdicts.get("access") or {}).get("state") == "blocked_in_scope")
            retired = live_ret.decision in ("retired_verified_in_scope", "retired_with_obligations")
            if q_ok and not (r_stopped or retired):
                disagreements.append({
                    "between": [newest_q.number, live_ret.number],
                    "says": f"The two cases do not say the same. {newest_q.number} reads stopped and cut off; "
                            f"{live_ret.number} has not confirmed the same yet ({live_ret.headline}).",
                    "governs": f"The more cautious one governs: it is not shown as retired. Bring the reports "
                               f"to {live_ret.number} from each system; nothing is carried across by assumption."})
            elif retired and not q_ok:
                disagreements.append({
                    "between": [newest_q.number, live_ret.number],
                    "says": f"The two cases do not say the same. {live_ret.number} reads retired; "
                            f"{newest_q.number} does not read stopped and cut off now ({newest_q.headline}).",
                    "governs": "The more cautious one governs: treat it as not shown stopped until each system "
                               f"reports again on {newest_q.number}, or close that case."})
        if any(v.decision not in ("cancelled",) for v in d_views):
            stage = "disposal"
        elif live_ret is not None and live_ret.decision in ("retired_verified_in_scope", "retired_with_obligations") \
                and not disagreements:
            stage = "retired"
        elif live_ret is not None:
            stage = "retiring"
        elif any(v.state == "open" for _, v in q_views):
            stage = "out_of_service"
        else:
            stage = "in_service"
        return Answer(
            asset=self._asset(agent), as_of=iso(view.now), cases=rows, stage=stage, stage_says=STAGE_WORDS[stage],
            checkpoint=checkpoint, clearances=clearances, carried=carried, proofs_back=proofs_back,
            disagreements=disagreements,
            says=("Read together from the three kinds of case on this system. DeputyGuard does not refuse a "
                  "retirement that has no out-of-service checks confirmed, and does not close one case when another is "
                  "opened: this says where they stand beside each other, and a person decides."))

    # -- G-024, G-128: what waits on this caller, what they have cleared, and what still exists --

    def cases_desk(self, ctx: AuthContext) -> Answer:
        view, an = self.ws._open(ctx)
        ws, me = self.ws, ctx.principal
        says = self._says(view.tenant.id)
        waiting, given, copies, handoffs = [], [], [], []
        account = self.inv.store.account_by_key(me)
        my_name = (account.name if account else None) or ""
        today = view.now.date().isoformat()

        def wait(kind, title, detail, href, action, asset, since=None, number=None):
            waiting.append({"kind": kind, "title": title, "detail": detail, "href": href, "action": action,
                            "asset": asset.model_dump() if hasattr(asset, "model_dump") else asset, "since": since,
                            "number": number})

        def gave(kind, title, at, lapses_on, state, href, asset, number=None):
            given.append({"kind": kind, "title": title, "at": at, "lapses_on": lapses_on, "state": state, "href": href,
                          "asset": asset.model_dump() if hasattr(asset, "model_dump") else asset, "number": number,
                          "lapsed": bool(lapses_on) and lapses_on[:10] < today})

        # Access requests.
        for record in an.decisions.requests.values():
            v = ws.requests._view(ctx, view, an, record)                   # noqa: SLF001
            href, what = f"/#/requests/{v.id}", f"{_names(v.requested.operations)} on {v.resource.name}"
            if v.can.decide:
                wait("access_request", f"Decide the request for {v.asset.name}: {what}",
                     f"Asked by {says(v.requested.by)}. Someone other than the person who asked decides it.",
                     href, "Decide the request", v.asset, v.requested.at)
            elif v.can.submit and v.requested.by == me:
                wait("access_draft", f"Your draft for {v.asset.name} has not been sent for approval: {what}",
                     v.asks["says"], href, "Send for approval", v.asset, v.requested.at)
            if v.approved and v.approved.by == me:
                gave("access_approval", f"Access for {v.asset.name}: {_names(v.approved.operations)} on "
                                        f"{v.resource.name}", v.approved.at, v.approved.until,
                     "stands" if v.state == "approved" else v.state, href, v.asset)
        # Out-of-service cases.
        for _, v in ws.quarantines._rows(ctx, view, an):                   # noqa: SLF001
            href = f"/#/quarantine/{v.id}"
            if "decide_release" in v.offers:
                wait("release_plan", f"{v.number}: decide on the release plan for {v.asset.name}",
                     "Someone who did not draft it has to decide on it. Approving lifts nothing by itself.", href,
                     "Decide on the release plan", v.asset, number=v.number)
            if "confirm" in v.offers:
                wait("draft_case", f"{v.number}: confirm the plan for {v.asset.name}", v.still_exposed, href,
                     "Confirm the plan", v.asset, v.requested_at, v.number)
            elif v.can["manage"] and v.state == "open" and v.clocks["business"]["state"] == "overdue":
                wait("overdue_review", f"{v.number}: the check-back on {v.asset.name} is overdue", v.review["says"], href,
                     "Extend, draft a release or close the case", v.asset, number=v.number)
            if v.can["manage"] and v.state == "open" and v.watch.get("state") == "changed":
                wait("case_changed", f"{v.number}: the sources show something this case does not cover",
                     " ".join(p["says"] for p in v.watch["new_paths"] + v.watch["changed"]), href,
                     "Decide on what is new", v.asset, number=v.number)
            release = v.release or {}
            if release.get("approver") == me:
                gave("release_approval", f"{v.number}: release plan for {v.asset.name}", None, None,
                     release["state"], href, v.asset, v.number)
            if v.state in ("draft", "open"):
                for item in [*({**h, "kind": "hold", "until": h.get("review_on")} for h in v.holds),
                             *({**x, "kind": "recoverable", "until": x.get("next_recheck")} for x in v.residuals)]:
                    copies.append({"asset": v.asset.model_dump(), "item": item["item"], "holder": item["custodian"],
                                   "kind": item["kind"], "until": item["until"], "case": v.number, "href": href})
                for k in v.checks:
                    if k["state"] in ("verified", "reported") or v.state != "open":
                        continue
                    named = k["person"]
                    handoffs.append({"case": v.id, "number": v.number, "check": k["ref"], "label": k["label"],
                                     "who": named, "who_says": k["who_says"], "named": named is not None,
                                     "since": (k["who"] or k["asked"] or {}).get("since") or (k["asked"] or {}).get("at"),
                                     "due_on": k["who"]["due_on"] if k["who"] else None, "href": href,
                                     "mine": bool(named) and named.casefold() == my_name.casefold()})
        # Retirement cases.
        for v in ws.retirements._rows(ctx, view, an):                      # noqa: SLF001
            href, approval = f"/#/retirement/{v.id}", v.plan.get("approval") or {}
            if "approve" in v.offers:
                wait("retirement_plan", f"{v.number}: approve the retirement plan for {v.asset.name}",
                     "The plan is approved by someone who did not ask for it, on the exact list it shows.", href,
                     "Decide on the plan", v.asset, v.requested_at, v.number)
            if "sign" in v.offers:
                wait("retirement_sign", f"{v.number}: sign off the retirement of {v.asset.name}", v.headline, href,
                     "Read the record and sign", v.asset, number=v.number)
            if approval.get("by") == me and approval.get("at"):
                gave("retirement_approval", f"{v.number}: retirement plan for {v.asset.name}", approval["at"],
                     approval.get("expires_at"), "stands" if approval.get("state") == "current" else approval["state"],
                     href, v.asset, v.number)
        # Disposal cases.
        for v in ws.destructions._rows(ctx, view, an):                     # noqa: SLF001
            href, approval = f"/#/destruction/{v.id}", v.approval or {}
            if "clear" in v.offers:
                wait("disposal_clearance", f"{v.number}: clear the disposal list for {v.asset.name}",
                     "A clearance is given on the exact list, by someone who did not ask for it. It lapses, and a "
                     "changed list needs a new one.", href, "Read the list and decide", v.asset, v.requested_at,
                     v.number)
            if "sign" in v.offers:
                wait("disposal_sign", f"{v.number}: sign off the disposal for {v.asset.name}", v.headline, href,
                     "Compare the list with every proof and sign", v.asset, number=v.number)
            if approval.get("by") == me and approval.get("at"):
                gave("disposal_clearance", f"{v.number}: disposal list for {v.asset.name}", approval["at"],
                     approval.get("expires_at"), "stands" if approval.get("state") == "current" else approval["state"],
                     href, v.asset, v.number)
            if v.decision not in ("cancelled",):
                for x in v.recovery:
                    copies.append({"asset": v.asset.model_dump(), "item": x["item"], "holder": x["custodian"],
                                   "kind": "recoverable", "until": x["until"], "case": v.number, "href": href})
        # Questions to counsel about held systems.
        for q in self._questions(view.tenant.id):
            agent = view.p.agents.get(q["asset_id"])
            if agent is None:
                continue
            if q["answer"] is None and ctx.allows("hold_questions.answer"):
                wait("hold_question", f"A question about {self._name(agent)}, which is under a hold",
                     f"{q['asked_by_says']} asks: {q['question']}", f"/#/asset/{agent.id}", "Answer the question",
                     self._asset(agent), q["asked_at"])
        waiting.sort(key=lambda w: (w["since"] or "~", w["title"]))
        given.sort(key=lambda g: (g["at"] or "", g["title"]), reverse=True)
        copies.sort(key=lambda c: (c["until"] or "~", c["item"]))
        handoffs.sort(key=lambda x: (not x["mine"], not x["named"], x["number"], x["check"]))
        role = ROLE_TITLES.get(ctx.role) if ctx.role else None
        return Answer(
            who={"key": me, "says": says(me), "role": ctx.role, "title": role}, as_of=iso(view.now),
            waiting=waiting, given=given, copies=copies, handoffs=handoffs,
            counts={"waiting": len(waiting), "given": len(given), "copies": len(copies),
                    "handoffs_named": sum(1 for x in handoffs if x["named"]),
                    "handoffs_unnamed": sum(1 for x in handoffs if not x["named"])},
            says=("What your role can act on now, what it has cleared with the date each clearance lapses, and "
                  "copies that still exist. A hand-off is yours when the person named on it has the name you gave "
                  "for yourself: a match of names, not a verified identity."))

    # -- G-025, G-044: a reviewer refuses new access; what was already asked is said in place --

    def access_review(self, ctx: AuthContext, asset_id: str) -> Answer:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        says = self._says(view.tenant.id)
        finding = next((f for f in self.ws.findings(an) if f.rule == "material_access_change"
                        and f.subject.id == agent.id), None)
        routed = an.decisions.routed.get(agent.key) if an.decisions and agent.key else None
        asked = None
        if routed is not None:
            person = an.people_by_ref.get(routed.get("refer_to") or "")
            current = finding is not None and routed["revision"] == finding.revision
            refused = bool(routed.get("refused"))
            who = says(routed["by"])
            asked = {"decision": routed["decision"], "refused": refused, "at": routed["at"], "by": routed["by"],
                     "by_says": who, "note": routed.get("note"), "refer_to": person.display_name if person else None,
                     "current": current,
                     "says": ((f"Refused by {who} on {routed['at'][:10]}, and removal asked for."
                               if refused else f"Removal was asked for by {who} on {routed['at'][:10]}."
                               if routed["decision"] == "ask_removal" else
                               f"Referred to {person.display_name if person else 'someone'} by {who} on "
                               f"{routed['at'][:10]}.")
                              + (" It stays open until a source shows the access gone." if current else
                                 " The access has changed since, so this no longer covers it."))}
        accepted = [{"until": a["until"], "by_says": says(a["by"]), "at": a["at"], "paths": a.get("says", []),
                     "note": a.get("note")} for a in (an.decisions.change_approvals.get(agent.key, [])
                                                     if an.decisions and agent.key else [])]
        plan = self.inv.plan_allows(ctx, "approvals")
        return Answer(
            asset=self._asset(agent), as_of=iso(view.now),
            open={"finding_id": finding.id, "revision": finding.revision, "title": finding.title,
                  "status": finding.status, "detail": finding.detail} if finding is not None else None,
            asked=asked, accepted=accepted,
            can={"refuse": finding is not None and plan and ctx.allows("requests.decide")
                 and not view.tenant.synthetic and not (asked and asked["current"] and asked["refused"])},
            says="Refusing records a decision and asks for removal. It removes nothing: the item stays open until a "
                 "source shows the access gone.")

    def change_refuse(self, ctx: AuthContext, finding_id: str, expected: str, note: str) -> Answer:
        """A reviewer refuses access that a source already lists, and asks for its removal. Nothing is removed by it."""
        view, an = self.ws._open(ctx, "requests.decide")
        said = self.ws.typed_text(note, "note", 300)
        finding, agent, _ = self.ws.requests._change(view, an, finding_id)        # noqa: SLF001
        if expected != finding.revision:
            raise StaleRevision("The access this item is about has changed. Read it again.")
        self.inv.store.append_event(
            view.tenant.id, "change_routed", subject=agent.key, actor=ctx.principal, at=self.inv.clock(),
            payload={"decision": "ask_removal", "revision": finding.revision, "refused": True,
                     "note": f"Refused by an approver: {said}" + ("" if said[-1] in ".!?" else ".")})
        return self.access_review(ctx, agent.id)

    # -- G-115: rules at the level of one operation --

    def _rules(self, tenant_id: str) -> list[dict]:
        says = self._says(tenant_id)
        rules: dict[str, dict] = {}
        for event in self.inv.store.events(tenant_id):
            p = event.payload
            if event.kind == "operation_rule_set":
                rules[event.subject] = {"id": event.subject, "operation": p["operation"], "resource": p.get("resource"),
                                        "outside_only": bool(p.get("outside_only")), "note": p["note"],
                                        "state": "in_force", "set_by_says": says(event.actor, event.actor_name),
                                        "set_at": iso(event.at), "withdrawn": None}
            elif event.kind == "operation_rule_withdrawn" and event.subject in rules:
                rules[event.subject].update(state="withdrawn", withdrawn={
                    "by_says": says(event.actor, event.actor_name), "at": iso(event.at), "note": p["note"]})
        for rule in rules.values():
            where = (f"on {rule['resource']}" if rule["resource"] else "outside the company" if rule["outside_only"]
                     else "anywhere")
            rule["says"] = f"No system may {rule['operation']} {where}."
        return list(rules.values())

    @staticmethod
    def _breaks(rule: dict, capability) -> bool:
        if rule["state"] != "in_force" or capability.action != rule["operation"] or capability.certainty == "unknown":
            return False
        if rule["resource"]:
            names = {capability.resource.native.id.casefold(), (capability.resource.display_name or "").casefold()}
            return rule["resource"].casefold() in names
        return capability.external if rule["outside_only"] else True

    def prohibited(self, view, an, agent, operations, resource: str) -> list[dict]:
        """The rules in force that one requested operation on one resource would break."""
        from ..domain import ResourceKind

        external = any(n.native.id == resource and n.kind is ResourceKind.EXTERNAL_PARTY
                       for n in view.p.nodes.values())
        names = {resource.casefold()} | {(n.display_name or "").casefold() for n in view.p.nodes.values()
                                         if n.native.id == resource}
        found = []
        rules = view.__dict__.get("_operation_rules")
        if rules is None:
            rules = view.__dict__["_operation_rules"] = self._rules(view.tenant.id)     # one read for the page
        for rule in rules:
            if rule["state"] != "in_force" or rule["operation"] not in operations:
                continue
            if (rule["resource"] and rule["resource"].casefold() in names) or (
                    not rule["resource"] and (external or not rule["outside_only"])):
                found.append(rule)
        return found

    def operation_rules(self, ctx: AuthContext) -> Answer:
        view, an = self.ws._open(ctx)
        rules = self._rules(view.tenant.id)
        violations = []
        for agent in view.p.agents.values():
            if not view.agent_visible(agent):
                continue
            for capability in an.capabilities(agent):
                for rule in rules:
                    if not self._breaks(rule, capability):
                        continue
                    resource = capability.resource.display_name or capability.resource.native.id
                    seen = capability.observed
                    violations.append({
                        "rule_id": rule["id"], "asset": self._asset(agent), "operation": capability.action,
                        "resource": resource, "state": "policy_violation" if seen else "could_do_not_seen_doing",
                        "state_says": "Policy violation" if seen else "Could do, not seen doing",
                        "evidence": capability.evidence[:10],
                        "says": (f"{self._name(agent)} was seen to {capability.action} {resource}, which a rule in "
                                 "force prohibits." if seen else
                                 f"{self._name(agent)} is listed as able to {capability.action} {resource}, which a "
                                 "rule in force prohibits. No use is on record, so this is not a violation on this "
                                 "evidence: ask for the access to be removed.")})
        violations.sort(key=lambda x: (x["state"] != "policy_violation", x["asset"]["name"], x["resource"]))
        base = {"trusted": True, "tenant": "example", "scope": "example", "final": True, "success": True}
        examples = [
            {"signal": "An embeddings call reported complete, with 12 items",
             **operation_use([{**base, "kind": "embedding", "logical_id": "e-1", "items": 12}])},
            {"signal": "An embeddings call that was sent, with no completion",
             **operation_use([{**base, "kind": "embedding", "logical_id": "e-2", "final": False}])},
            {"signal": "A response served from a cache",
             **operation_use([{**base, "kind": "response", "logical_id": "r-1", "tokens": 40, "cache_hit": True}])},
        ]
        return Answer(
            as_of=iso(view.now), rules=rules, violations=violations, fixed=[dict(r) for r in FIXED_RULES],
            examples=examples, operations=list(OPERATIONS_RULED),
            can={"manage": ctx.allows("operation_rules.manage") and not view.tenant.synthetic},
            says="A rule prohibits one operation on one resource, outside the company or anywhere. It is a "
                 "violation only when a source shows the operation in use. Listed and not seen doing is reported "
                 "apart, and nothing here blocks anything in another system.")

    def operation_rule_set(self, ctx: AuthContext, operation: str, note: str, resource: str | None = None,
                           where: str | None = None) -> Answer:
        self.inv.require(ctx, "operation_rules.manage")
        if operation not in OPERATIONS_RULED:
            raise InvalidRequest("operation must be read, write, delete or send.")
        if where not in (None, "anywhere", "outside"):
            raise InvalidRequest("where must be anywhere or outside.")
        said = self.ws.typed_text(note, "note", 300)
        on = self.ws.typed_text(resource, "resource", 128, required=False)
        if on and where == "outside":
            raise InvalidRequest("Name a resource, or say outside the company. Not both.")
        rule_id = make_id("opr", ctx.tenant_id, operation, (on or "").casefold(), where or "anywhere")
        if any(r["id"] == rule_id and r["state"] == "in_force" for r in self._rules(ctx.tenant_id)):
            return self.operation_rules(ctx)                     # the same rule again: nothing new to record
        self.inv.store.append_event(
            ctx.tenant_id, "operation_rule_set", subject=rule_id, actor=ctx.principal, at=self.inv.clock(),
            payload={"operation": operation, "note": said, **({"resource": on} if on else {}),
                     "outside_only": where == "outside"})
        return self.operation_rules(ctx)

    def operation_rule_withdraw(self, ctx: AuthContext, rule_id: str, note: str) -> Answer:
        self.inv.require(ctx, "operation_rules.manage")
        rule = next((r for r in self._rules(ctx.tenant_id) if r["id"] == rule_id), None) \
            if _own_id(rule_id, "opr") else None
        if rule is None:
            raise NotFound()
        if rule["state"] != "in_force":
            raise NotPending("This rule was already withdrawn.")
        said = self.ws.typed_text(note, "note", 300)
        self.inv.store.append_event(ctx.tenant_id, "operation_rule_withdrawn", subject=rule_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"note": said})
        return self.operation_rules(ctx)


def parse(value: str):
    from ..domain import parse_timestamp

    return parse_timestamp(value)


def _own_id(value, prefix: str) -> bool:
    """An identifier this package makes for its own records: a question to counsel, a rule about one operation."""
    return isinstance(value, str) and re.fullmatch(prefix + r"_[0-9a-f]{20}", value) is not None


def _names(items) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _op(name: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext("cases"), name)(ctx, **a)


_CASE = Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64)
_ASSET = Param("asset_id", "System identifier from agents_list.", required=True, in_path=True, max_length=64)
_REQUEST = Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    # reads
    Operation(
        name="cases_desk", path="/v1/cases/desk", permission="inventory.read", title="Show what waits on you",
        description="What this caller can act on now across access requests and the three kinds of case, the "
                    "clearances they have given with the date each lapses, copies that still exist, and hand-offs "
                    "with and without a named person.",
        call=_op("cases_desk")),
    Operation(
        name="cases_joined", path="/v1/assets/{asset_id}/cases", permission="inventory.read",
        title="Read the cases on one system together",
        description="The out-of-service, retirement and disposal cases on one system in order: which is superseded, "
                    "whether the out-of-service checks hold now and held at each clearance, what was carried "
                    "from one case to the next, and where they disagree. The more cautious one governs.",
        call=_op("cases_joined"), params=(_ASSET,)),
    Operation(
        name="case_bundle", path="/v1/cases/{case_id}/bundle", permission="inventory.read",
        title="Download a case as one bundle",
        description="Every recorded step of one case in order, each carrying the hash of the one before it. The "
                    "chain is worked out from the workspace's log on each read; it is not a signature.",
        call=_op("case_bundle"), params=(_CASE,)),
    Operation(
        name="proof_get", path="/v1/proofs/{proof_id}", permission="inventory.read", title="Open one report or proof",
        description="One report or proof by its identifier, with the entry of its case that holds it. A read: "
                    "nothing a caller sends becomes a proof.",
        call=_op("proof_get"),
        params=(Param("proof_id", "Identifier of a report or proof from a case.", required=True, in_path=True,
                      max_length=64),)),
    Operation(
        name="quarantine_report", path="/v1/quarantines/{case_id}/report", permission="inventory.read",
        title="Assemble a report of an out-of-service case",
        description="One document for an approver or an auditor: scope, checks with how each is known, evidence "
                    "with source and time, what remains exposed, who decided and the limits. Not a certificate.",
        call=_op("quarantine_report"), params=(_CASE,)),
    Operation(
        name="holds_near", path="/v1/assets/{asset_id}/holds-near", permission="inventory.read",
        title="Show holds on this system and its neighbours",
        description="Preservation holds on this system and on systems that share an account or a folder with it: "
                    "a routing reference, when the hold was placed and by whom. Never a matter's title or count.",
        call=_op("holds_near"), params=(_ASSET,)),
    Operation(
        name="hold_guidance", path="/v1/assets/{asset_id}/hold-guidance", permission="inventory.read",
        title="Show what IT may do to a system under hold",
        description="While a preservation hold stands: what to capture first, the warning that a vendor may delete "
                    "on shutdown, and the questions IT put to counsel with counsel's answers. Guidance, not a legal "
                    "conclusion.",
        call=_op("hold_guidance"), params=(_ASSET,)),
    Operation(
        name="asset_deployments", path="/v1/assets/{asset_id}/deployments", permission="inventory.read",
        title="List the deployments a case could cover",
        description="The deployments of one system that a source tells apart, with how many checks a case for "
                    "each would carry.",
        call=_op("asset_deployments"), params=(_ASSET,)),
    Operation(
        name="cases_templates", path="/v1/cases/templates", permission="inventory.read",
        title="List the named check-back cadences",
        description="Named check-back cadences for an out-of-service case: when to check back and how often to ask for "
                    "fresh reports. A template decides nothing.",
        call=_op("cases_templates")),
    Operation(
        name="operation_rules", path="/v1/operation-rules", permission="inventory.read",
        title="Show the rules about single operations",
        description="Rules that prohibit one operation, what breaks them, and the fixed rules for how an embeddings "
                    "call and a cache hit count. A violation needs evidence of use; listed and not seen doing is "
                    "reported apart.",
        call=_op("operation_rules")),
    Operation(
        name="access_review", path="/v1/assets/{asset_id}/access-review", permission="inventory.read",
        title="Show the decision on new access on one system",
        description="The open item about new access on one system, what was already asked and by whom, and what a "
                    "approver accepted until when.",
        call=_op("access_review"), params=(_ASSET,)),
    # writes: each a record of this workspace and nothing else
    Operation(
        name="quarantine_assign", path="/v1/quarantines/{case_id}/assignments", permission="quarantine.manage",
        method="POST", title="Name the person a hand-off is with",
        description="Record the person a check's hand-off is with, and when it is due. Nothing is sent and nothing "
                    "is confirmed by it.",
        call=_op("quarantine_assign"),
        params=(_CASE, Param("control", "The check: its reference, such as C2.", required=True, max_length=200),
                Param("person_id", "A person on the current roster, from owners_list.", required=True, max_length=64),
                Param("due_on", "YYYY-MM-DD, after today and within a year.", max_length=10))),
    Operation(
        name="quarantine_tasks_all", path="/v1/quarantines/{case_id}/tasks/all", permission="quarantine.manage",
        method="POST", title="Record every open hand-off as asked",
        description="Record every hand-off not yet made as asked, in one step. Nothing is sent by DeputyGuard, and "
                    "a check is still confirmed only by a report from its own system.",
        call=_op("quarantine_tasks_all"),
        params=(_CASE, Param("operation_key", "Your own identifier for this step, so a retry records nothing twice.",
                             required=True, max_length=56))),
    Operation(
        name="quarantine_reports", path="/v1/quarantines/{case_id}/reports", permission="quarantine.manage",
        method="POST", title="Import reports from a named file",
        description="Import what the governing systems reported, from a file a person chose. The file's name and "
                    "who brought it in are kept with each report. The same rules decide what is accepted.",
        call=_op("quarantine_reports"),
        params=(_CASE,
                Param("collected_at", "ISO 8601 timestamp with timezone: when these reports were taken.",
                      required=True, max_length=40),
                Param("rows", "Reports, each {control, source, kind, result, occurred_at, covers_through, until, "
                              "attributed, item}.", type="list", required=True, maximum=500),
                Param("file_name", "The name of the file they came from. No path.", required=True, max_length=120))),
    Operation(
        name="quarantine_recheck_read", path="/v1/quarantines/{case_id}/rechecks/sources",
        permission="quarantine.manage", method="POST", feature="connectors",
        title="Ask for fresh reports and read the connected sources",
        description="Record that fresh reports were asked for on every open check, then read each connected source "
                    "that governs one. A caller supplies no row, no source and no time.",
        call=_op("quarantine_recheck_read"), params=(_CASE,)),
    Operation(
        name="hold_question_ask", path="/v1/assets/{asset_id}/hold-questions", permission="hold_questions.ask",
        method="POST", title="Ask counsel about a system under hold",
        description="Record IT's question to counsel about a held system, with what IT proposes to do. Nothing is "
                    "sent: counsel reads it in the workspace.",
        call=_op("hold_question_ask"),
        params=(_ASSET, Param("question", "The question, in a sentence or two.", required=True, max_length=600),
                Param("proposed", "What IT proposes to do, and what it would leave alone.", max_length=600))),
    Operation(
        name="hold_question_answer", path="/v1/hold-questions/{question_id}/answer",
        permission="hold_questions.answer", method="POST", title="Answer a question about a system under hold",
        description="Counsel's answer to one question: may_proceed, capture_first or do_not_proceed, with the "
                    "answer in words. A record of the answer; it preserves and releases nothing.",
        call=_op("hold_question_answer"),
        params=(Param("question_id", "Question identifier.", required=True, in_path=True, max_length=64),
                Param("decision", "may_proceed, capture_first or do_not_proceed.", required=True, max_length=20),
                Param("text", "The answer, in a sentence or two.", required=True, max_length=800))),
    Operation(
        name="change_refuse", path="/v1/findings/{finding_id}/refusal", permission="requests.decide", method="POST",
        feature="approvals", title="Refuse new access and ask for its removal",
        description="An approver refuses access that a source already lists and asks for its removal, with the "
                    "reason. A record of a decision: nothing is removed by it, and the item stays open until a "
                    "source shows the access gone.",
        call=_op("change_refuse"),
        params=(Param("finding_id", "Finding identifier from findings_list.", required=True, in_path=True,
                      max_length=64),
                Param("expected", "The revision of the item that was read.", required=True, max_length=64),
                Param("note", "Why it is refused.", required=True, max_length=400))),
    Operation(
        name="deployment_case", path="/v1/assets/{asset_id}/deployment-cases", permission="quarantine.manage",
        method="POST", title="Draft an out-of-service case for one deployment",
        description="Record a draft case that covers one deployment of a system, where a source tells its "
                    "deployments apart. The others are named on the case as outside it.",
        call=_op("deployment_case"),
        params=(_ASSET,
                Param("deployment_id", "Deployment identifier from asset_deployments.", required=True, max_length=64),
                Param("operation_key", "Your own identifier for this draft, so a retry does not create a second one.",
                      required=True, max_length=64),
                Param("mode", "planned or emergency.", required=True, max_length=20),
                Param("reason", "Why it is being taken out of service, in a sentence or two.", required=True,
                      max_length=600),
                Param("decision_owner_id", "Who decides what happens to it, from owners_list.", max_length=64),
                Param("review_on", "YYYY-MM-DD, after today and within a year. Planned cases only.", max_length=10),
                Param("retrospective_reviewer_id", "Emergency cases: who checks it afterwards.", max_length=64),
                Param("expected_cycle", "The business cycle that would show whether it is still needed.",
                      max_length=200))),
    Operation(
        name="operation_rule_set", path="/v1/operation-rules", permission="operation_rules.manage", method="POST",
        title="Prohibit one operation",
        description="Record a rule that prohibits one operation on a named resource, outside the company or "
                    "anywhere. It blocks nothing in another system: what breaks it is reported.",
        call=_op("operation_rule_set"),
        params=(Param("operation", "read, write, delete or send.", required=True, max_length=20),
                Param("note", "Why, in a sentence.", required=True, max_length=400),
                Param("resource", "The resource it applies to, by its name or its identifier.", max_length=128),
                Param("where", "anywhere or outside. Leave out when a resource is named.", max_length=20))),
    Operation(
        name="operation_rule_withdraw", path="/v1/operation-rules/{rule_id}/withdrawal",
        permission="operation_rules.manage", method="POST", title="Withdraw a rule about one operation",
        description="Record that a rule no longer applies, with the reason. The rule and who set it stay on record.",
        call=_op("operation_rule_withdraw"),
        params=(Param("rule_id", "Rule identifier.", required=True, in_path=True, max_length=64),
                Param("note", "Why it is withdrawn.", required=True, max_length=400))),
    Operation(
        name="access_in_place", path="/v1/access-requests/{request_id}/put-in-place", permission="requests.propose",
        method="POST", feature="approvals", title="Record that an administrator says the access is in place",
        description="Record a person's word that the administrator put approved access in place. Entered by a "
                    "person, not verified: only a source's own listing shows that it is in place.",
        call=lambda service, ctx, **a: service.workspace.requests.in_place(ctx, **a),
        params=(_REQUEST, Param("administrator", "Who said it was done.", required=True, max_length=120),
                Param("note", "What they said, in a sentence.", max_length=400))),
    Operation(
        name="access_renew", path="/v1/access-requests/{request_id}/renewal", permission="requests.propose",
        method="POST", feature="approvals", title="Draft a renewal of an access request",
        description="Record a new draft that asks for the same access again until a later date, linked to the "
                    "original and compared with it. A draft: it asks nobody for anything until it is sent for approval.",
        call=lambda service, ctx, **a: service.workspace.requests.renew(ctx, **a),
        params=(_REQUEST,
                Param("operation_key", "Your own identifier for this draft.", required=True, max_length=64),
                Param("expires_on", "YYYY-MM-DD, after today and within a year.", required=True, max_length=10),
                Param("purpose", "Why it is still needed. Default: the original purpose.", max_length=600))),
)
