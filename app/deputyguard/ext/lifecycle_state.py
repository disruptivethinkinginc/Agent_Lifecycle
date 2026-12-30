"""Where one system stands in the lifecycle, worked out from records each time it is read.

Nothing here writes. A stage is never typed: it follows from an intake, a tier, the rule-set decisions, an approval
of one version, a go-live and a review, and from today's evidence rules for the last three stages. A step this
workspace recorded and a state a source reported are told apart on every stage, and a step nobody recorded reads
"Not recorded" and is never shown as passed.
"""
from __future__ import annotations

import json
from datetime import date

from ..domain import iso, parse_timestamp, sha256
from ..findings import material
from ..known import arrived
from ..requests import capability_key
from . import lifecycle_scheme as scheme

# The entries this part of the record is made of. All of them are append-only; the last five are other parts' own
# records, read here and never written a second time.
OWN = ("asset_proposed", "asset_tiered", "asset_evidence_added", "approval_decided", "asset_went_live")
READ = OWN + ("approval_recorded", "version_recorded", "asset_kept", "owner_responded", "contract_recorded")
SETTLED = ("decided", "reviewed")
IN_USE = ("active", "retiring", "retired", "removed")
NOT_RECORDED = "Not recorded"
MARKS = {"recorded": "Recorded", "reported": "Reported by a source", "entered": "Entered by a person"}
NO_ACCESS = "An approval here is a record. It grants no access to anything."


def _join(parts: list[str], last: str = "and") -> str:
    parts = [p for p in parts if p]
    return "".join(parts) if len(parts) < 2 else ", ".join(parts[:-1]) + f" {last} " + parts[-1]


def _latest(stamps) -> str | None:
    held = [s for s in stamps if s]
    return max(held, key=lambda s: parse_timestamp(s if "T" in s else f"{s}T00:00:00Z")) if held else None


class State:
    """The reading half of the lifecycle service. ``ws`` is the workspace service."""

    ws = None

    # -- the log, folded once per view --

    @property
    def record(self):
        return self.ws.ext("record")

    @property
    def base(self):
        return self.ws.ext("base")

    def _log(self, view) -> dict[str, list]:
        held = getattr(view, "_lifecycle_log", None)
        if held is None:
            held = {}
            for event in self.ws.inv.store.events(view.tenant.id):
                if event.kind in READ and event.subject and event.at <= view.now:
                    held.setdefault(event.subject, []).append(event)
            view._lifecycle_log = held
        return held

    def _of(self, view, agent, *kinds: str) -> list:
        return [e for e in self._log(view).get(agent.key, ()) if e.kind in kinds] if agent.key else []

    def _last(self, view, agent, kind: str):
        found = self._of(view, agent, kind)
        return found[-1] if found else None

    def _triaged(self, view) -> dict:
        """The latest outcome of each found item, by the item's identifier."""
        held = getattr(view, "_lifecycle_triage", None)
        if held is None:
            held = {e.subject: e for e in self.ws.inv.store.events(view.tenant.id, "asset_triaged") if e.at <= view.now}
            view._lifecycle_triage = held
        return held

    def _who(self, view, event) -> str:
        return self.base.who(view.tenant.id, event.actor, event.actor_name)

    def _entered(self, view, event) -> dict:
        kept = self.base.recorded(view.tenant.id, event)
        return {"at": kept.at, "by_says": kept.by_says}

    def revision(self, view, an, agent) -> int:
        """One number for what a decision rests on: the entries here, the version, the access and the owner. A decision
        names the one it was made on, so nothing that arrived while the page was open is approved unseen."""
        owner = an.accountable(agent)
        rests_on = [[e.seq for e in self._of(view, agent, *OWN, "version_recorded")], self.version_of(view, agent)["every"],
                    sorted(map(str, self.reaches(an, agent))), owner.person_id if owner is not None else None]
        return int(sha256(json.dumps(rests_on))[:12], 16)      # small enough for a browser to hand back exactly

    # -- the tier --

    def tier_of(self, view, agent) -> dict | None:
        event = self._last(view, agent, "asset_tiered")
        if event is None:
            return None
        worked = scheme.tier_of(event.payload["answers"])
        # What was recorded stands: a later change of the scheme does not rewrite the tier somebody set.
        worked.update(tier=event.payload["tier"], label=scheme.TIERS[event.payload["tier"]],
                      reason=event.payload["reason"], answers=event.payload["answers"], at=iso(event.at),
                      by_says=self._who(view, event),
                      says=[{"label": q["label"], "answer": scheme.ANSWERS[q["key"]][event.payload["answers"][q["key"]]][0]}
                            for q in scheme.QUESTIONS])
        return worked

    # -- the version --

    def version_of(self, view, agent) -> dict:
        """The version in place: what a source reports, else the last one a person entered, else nothing."""
        listed = self.record._versions_in_place(view, agent)
        if listed:
            runs = [d for d in view.deployments_of(agent)[0] if d.revision_label]
            at = _latest(view.p.evidence[e].occurred_at for d in runs for e in d.evidence if e in view.p.evidence)
            return {"version": _join(listed), "every": listed, "from": "source", "at": at,
                    "says": "Reported by a source"}
        for event in reversed(self._of(view, agent, "version_recorded", "asset_proposed")):
            if event.payload.get("version"):
                return {"version": event.payload["version"], "every": [event.payload["version"]], "from": "person",
                        "at": iso(event.at), "says": f"Entered by {self._who(view, event)}, not verified"}
        return {"version": None, "every": [], "from": None, "at": None, "says": "No version is recorded"}

    # -- rule sets, read from the obligations service --

    def rules_of(self, view, agent) -> dict:
        held = getattr(view, "_lifecycle_rules", None)
        if held is None:
            held = {}
            for row in self.ws.obligations._rows(view):
                held.setdefault(row.asset["id"], []).append(row)
            view._lifecycle_rules = held
        rows = held.get(agent.id, [])
        done = [r for r in rows if r.state in SETTLED]
        if not rows:
            says = "No rule set is switched on, so none waits for a decision."
        elif len(done) == len(rows):
            says = "Every active rule set has a decision."
        else:
            says = "A rule-set decision is still open. The compliance officer records it."
        return {"of": len(rows), "decided": len(done), "settled": len(done) == len(rows), "says": says,
                "not_assessed": sum(r.state == "not_assessed" for r in rows),
                "at": _latest(r.decided_at for r in done)}

    # -- evidence, by reference --

    def plan_reference(self, view, agent) -> bool:
        """Whether somebody attached, as evidence, a reference to an exit plan kept elsewhere."""
        return any(e.payload["item"] == "exit_plan" for e in self._of(view, agent, "asset_evidence_added"))

    def evidence_of(self, view, an, agent, tier: dict | None) -> dict:
        held: dict[str, dict] = {}
        for event in self._of(view, agent, "asset_evidence_added"):
            held[event.payload["item"]] = {"reference": event.payload["reference"], "note": event.payload.get("note"),
                                           "version": event.payload.get("version"), **self._entered(view, event)}
        plan = self.ws.contracts.brief(view, an, agent) if self.ws.contracts._contracted(agent) else None
        if "exit_plan" not in held and plan is not None and plan.state == "complete":
            held["exit_plan"] = {"reference": "The exit plan recorded here", "note": None, "version": None, "at": None,
                                 "by_says": None}
        required = [i["item"] for i in tier["evidence"]] if tier else []

        def line(item: str) -> dict:
            label, means = scheme.EVIDENCE[item]
            return {"item": item, "label": label, "means": means, "held": held.get(item)}

        missing = [scheme.EVIDENCE[i][0] for i in required if i not in held]
        return {"required": [line(i) for i in required], "missing": missing,
                "extra": [line(i) for i in held if i not in required],
                "says": ("Set the tier first: it says which evidence is needed." if tier is None else
                         f"{len(required) - len(missing)} of {len(required)} attached by reference")}

    # -- the approval --

    def proposed_here(self, view, agent) -> bool:
        return self._last(view, agent, "asset_proposed") is not None

    def standing_approval(self, view, agent):
        """The approver's decision that counts: the last approval, unless a refusal came after it."""
        standing = None
        for event in self._of(view, agent, "approval_decided"):
            standing = event if event.payload["decision"] == "approve" else None if event.payload["decision"] == "refuse" else standing
        return standing

    @staticmethod
    def reaches(an, agent) -> dict:
        """What it can reach that matters, by path. The same test the material access rule uses."""
        return {capability_key(c): c for c in an.capabilities(agent) if material(c)}

    def approval_of(self, ctx, view, an, agent) -> dict:
        """approved | claimed | out_of_date | none, and what was last decided. Only a decision or an entered record
        makes it approved: a list that says so is a claim."""
        out = {"state": "none", "label": "No approval on record", "approver": None, "at": None, "version": None,
               "conditions": None, "expiry": None, "kept_in": None, "basis": None, "why": [], "since": None,
               "last": None, "asked": None}
        made = self._of(view, agent, "approval_decided")
        last = made[-1] if made else None
        if last is not None:
            out["last"] = {"decision": last.payload["decision"], "note": last.payload.get("note"),
                           "version": last.payload.get("version"), **self._entered(view, last)}
            if last.payload["decision"] == "more" and not any(
                    e.seq > last.seq for e in self._of(view, agent, "asset_evidence_added", "asset_tiered")):
                out["asked"] = out["last"]
        standing = self.standing_approval(view, agent)
        version, tier = self.version_of(view, agent), self.tier_of(view, agent)
        if standing is not None:
            p, why, since = standing.payload, [], []
            out.update(state="approved", label="Approved", approver=self._who(view, standing), at=iso(standing.at),
                       version=p["version"], conditions=p.get("conditions"), expiry=p["expires_on"],
                       kept_in=p["kept_in"], basis="decided")
            if version["every"] and version["every"] != [p["version"]]:
                why.append(f"It names version {p['version']}, and {version['version']} is in place")
                since.append(version["at"])
            if p["expires_on"] < an.today:
                why.append(f"It ran out on {p['expires_on']}")
                since.append(p["expires_on"])
            new = [c for key, c in self.reaches(an, agent).items()
                   if key not in set(p.get("access", ())) and not an.covered(agent, c)]
            if new:
                why.append("It gained access that was not there when it was approved: "
                           + _join(sorted({self.ws._capability_phrase(c) for c in new})[:3]))
                since.append(_latest(c.appeared_at for c in new) or an.today)
            if tier and scheme.RANK[tier["tier"]] > scheme.RANK[p["tier"]]:
                why.append(f"Its tier was {scheme.TIERS[p['tier']].lower()} then and is {tier['label'].lower()} now")
                since.append(tier["at"])
            if why:
                out.update(state="out_of_date", label="Approval out of date", why=why,
                           since=min((s for s in since if s), default=None))
        else:
            typed = self.record._approval(ctx, view, an, agent)
            if typed.state == "on_record":
                out.update(approver=typed.approver, at=typed.at, version=typed.version, kept_in=typed.kept_in, basis="typed")
                entry = self._last(view, agent, "approval_recorded")
                gained = [c for c in self.reaches(an, agent).values() if c.appeared_at and not an.covered(agent, c)
                          and parse_timestamp(c.appeared_at) > entry.at]
                if self.proposed_here(view, agent):
                    # Whoever proposed it could otherwise type their own approval and skip the approver.
                    out.update(state="claimed", label="Approval claimed, no decision",
                               why=["It was typed in. A system proposed here needs the approver's own decision"])
                elif typed.in_place.matches == "no" or gained:
                    out.update(state="out_of_date", label="Approval out of date", since=version["at"], why=[
                        w for w in (typed.in_place.says.rstrip(".") if typed.in_place.matches == "no" else None,
                                    "It gained access after the approval was entered" if gained else None) if w])
                    if gained and typed.in_place.matches != "no":
                        out["since"] = _latest(c.appeared_at for c in gained)
                else:
                    out.update(state="approved", label="Approved")
            elif typed.register_says in ("approved", "restricted"):
                out.update(state="claimed", label="Approval claimed, no record", basis="claimed",
                           why=[f"A list says it is {typed.register_says}. No approval record is kept here"])
        out["says"] = self._approval_says(out)
        return out

    @staticmethod
    def _approval_says(a: dict) -> str:
        if a["state"] == "none":
            last = a["last"]
            if last and last["decision"] == "refuse":
                return f"Refused by {last['by_says']} on {last['at'][:10]}. {last['note'] or ''}".strip()
            return "No approval is on record here."
        if a["basis"] == "claimed":
            return f"{a['why'][0]}."
        text = f"Approved by {a['approver']} on {a['at'][:10]}" + (f", version {a['version']}." if a["version"] else ", with no version recorded.")
        if a["basis"] == "typed":
            text += " Entered by a person, not verified."
        return text + ("".join(f" {w}." for w in a["why"]) if a["why"] else "")

    # -- the review --

    def review_of(self, view, an, agent, tier: dict | None) -> dict:
        """The next review date with what set it, and the last attestation with whose word it is."""
        out = {"next": None, "come": False, "overdue": False, "says": NOT_RECORDED, "last": None,
               "every": scheme.REVIEW_SAYS[tier["tier"]] if tier else None}
        held = self.ws._review(an, agent.key)
        kept = self._last(view, agent, "asset_kept")
        if kept is not None:
            own, name = bool(kept.payload.get("own")), kept.payload.get("name")
            who = self._who(view, kept)
            owner = kept.payload.get("for") or "the owner"
            out["last"] = {"own": own, **self._entered(view, kept), "note": kept.payload.get("note"),
                           "says": (f"Attested by {name or who} under their own sign-in" if own else
                                    f"Entered by {who} for {owner}, not verified")}
        if held is not None:
            live = self._last(view, agent, "asset_went_live")
            from_tier = live is not None and iso(live.at) == held.recorded_at and live.payload["next_review"] == held.next_review
            out.update(next=held.next_review, overdue=held.overdue, come=held.next_review <= an.today,
                       says="Set from its tier when it went live" if from_tier else "Set by a recorded review")
        elif agent.review_due:
            out.update(next=agent.review_due, overdue=agent.review_due < an.today, come=agent.review_due <= an.today,
                       says="From the systems list")
        return out

    # -- the stage --

    def standing(self, ctx, view, an, agent) -> dict:
        """Everything the bar, the tier, the approval and the review say about one system, from one place."""
        cache = getattr(view, "_lifecycle_standing", None)
        if cache is None:
            cache = view._lifecycle_standing = {}
        if agent.id not in cache:
            cache[agent.id] = self._standing(ctx, view, an, agent)
        return cache[agent.id]

    def _standing(self, ctx, view, an, agent) -> dict:
        tier = self.tier_of(view, agent)
        approval = self.approval_of(ctx, view, an, agent)
        review = self.review_of(view, an, agent, tier)
        rules = self.rules_of(view, agent)
        verdict = self.record.verdict_of(view, an, agent)
        rail = {r.key: r for r in verdict.rail}
        intake, live = self._last(view, agent, "asset_proposed"), self._last(view, agent, "asset_went_live")
        declared, listed = agent.declared_lifecycle, agent.lifecycle == "registered"
        lines = {key: {"key": key, "label": label, "state": "none", "mark": NOT_RECORDED, "reached_at": None,
                       "basis": None, "says": NOT_RECORDED, "href": None, "ref": None} for key, label in scheme.STAGES}

        def reach(key: str, at: str | None, says: str, basis: str = "recorded") -> None:
            lines[key].update(state="done", mark=MARKS[basis], reached_at=at, basis=basis, says=says)

        # What the entry on the list is: a source's report, or what a person typed in.
        first = view.p.evidence.get(agent.evidence[0]) if agent.evidence else None
        typed = first is not None and arrived(view.scope_cfg[first.scope_key].connector) == "person"
        listing, gives = ("entered", "Entered by a person as") if typed else ("reported", "A list gives it as")

        if intake is not None:
            reach("proposed", iso(intake.at), f"Proposed by {self._who(view, intake)}")
        elif declared == "proposed":
            reach("proposed", agent.lifecycle_since, f"{gives} proposed", listing)
        # An assessment stands on somebody who answers for the system: a proposal nobody accepted is still a proposal.
        owned = an.accountable(agent) is not None
        if tier is not None and rules["settled"] and owned:
            taken = self.ws._assignments(an).get(agent.key)
            reach("assessed", _latest([tier["at"], rules["at"], taken.recorded_at if taken is not None else None]),
                  f"{tier['label']} tier. {rules['says']}")
        elif tier is not None:
            lines["assessed"].update(state="now", mark="In progress",
                                     says=rules["says"] if owned else "Its proposed owner has not accepted it yet.")
        if approval["state"] == "approved":
            reach("approved", approval["at"], approval["says"])
        elif approval["state"] == "out_of_date":
            lines["approved"].update(state="open", mark="Out of date", reached_at=approval["at"], basis="recorded",
                                     says=approval["says"])
        elif approval["state"] == "claimed":
            lines["approved"].update(mark="Claimed, no record", says=approval["says"])
        elif approval["last"] and approval["last"]["decision"] == "refuse":
            lines["approved"].update(state="open", mark="Refused", says=approval["says"])
        running = live is not None or declared in IN_USE
        if live is not None:
            reach("in_service", live.payload["on"], f"Go-live recorded by {self._who(view, live)}")
        elif declared in ("active", "retiring"):
            reach("in_service", agent.lifecycle_since, f"{gives} in use. No go-live is recorded here", listing)

        reopened = []
        if review["come"]:
            reopened.append((review["next"], f"Its review date came on {review['next']}"))
        if approval["state"] == "out_of_date":
            reopened.append((approval["since"], "Its approval is out of date. " + ". ".join(approval["why"])))

        # The last three stages keep the evidence rules they have. A person's word reaches none of them.
        cases = self.record.cases_of(view, an, agent)
        when = {"out_of_service": next((c.verified_as_of or c.requested_at for c in cases["quarantine"]
                                        if c.state in ("draft", "open")), None),
                "retired": next((c.retired_at or c.requested_at for c in cases["retirement"]
                                 if c.decision != "cancelled"), None)
                or (agent.lifecycle_since if declared in ("retired", "removed", "retiring") else None),
                "disposed": next((c.as_of for c in cases["destruction"] if c.decision != "cancelled"), None)}
        for key in ("out_of_service", "retired", "disposed"):
            held = rail[key]
            lines[key].update(state=held.state, mark=held.mark, says=held.says, href=held.href, ref=held.ref)
            if held.state in ("done", "now", "disputed"):
                lines[key]["reached_at"] = when[key]
                lines[key]["basis"] = "recorded" if held.ref else listing

        if running and verdict.stage not in ("out_of_service", "retired", "disposed") and lines["in_service"]["state"] == "none":
            # The list says it ended and a source still shows it at work: the cautious reading is that it is in service.
            seen = [r.at for r in verdict.disagrees.readings if r.at] if verdict.disagrees is not None else []
            reach("in_service", _latest(seen), "The records disagree, and the more cautious reading is that it still runs", "reported")
        if not listed:
            stage = "found"
        elif verdict.stage in ("out_of_service", "retired", "disposed"):
            stage = verdict.stage
        elif running:
            stage = "under_review" if reopened else "in_service"
        elif approval["state"] == "approved":
            stage = "approved"
        elif lines["assessed"]["state"] == "done":
            stage = "assessed"
        else:
            stage = "proposed"
        if stage == "under_review":
            since = min((at for at, _ in reopened if at), default=None)
            lines["under_review"].update(state="now", mark="Open now", reached_at=since, basis="recorded",
                                         says=". ".join(says for _, says in reopened))
        elif review["next"]:
            lines["under_review"].update(mark="Next review", says=f"Next review on {review['next']}", due=review["next"])
        # A step still ahead is not a gap in the record. A step behind it that nobody recorded is.
        for key, line in lines.items():
            line["current"] = key == stage
            if line["mark"] == NOT_RECORDED and scheme.ORDER[key] > scheme.ORDER[stage]:
                line.update(mark="Not yet", says="Not reached")
        found = self._found(view, agent)
        if stage == "found":
            label, since, says = "Found", found["at"], "A source found it. Nobody has added it to the list"
        else:
            line = lines[stage]
            doing = line["state"] == "now" and stage in scheme.DOING
            label, since, says = scheme.DOING[stage] if doing else line["label"], line["reached_at"], line["says"]
        return {"stage": stage, "label": label, "since": since, "says": says,
                "basis": "reported" if stage == "found" else lines[stage]["basis"], "stages": list(lines.values()),
                "found": found, "tier": tier, "approval": approval, "review": review, "rules": rules,
                "disagrees": verdict.disagrees is not None, "line": verdict.line, "running": running}

    def _found(self, view, agent) -> dict | None:
        """When a source first showed it, for an item nobody has added."""
        if agent.lifecycle == "registered":
            return None
        nodes = [view.p.nodes[d.runtime_id] for d in view.deployments_of(agent)[0]]
        at = min((n.first_observed_at for n in nodes if n.first_observed_at), key=parse_timestamp, default=None)
        sources = sorted({view.scope_cfg[k].label or k for n in nodes for k in n.scope_keys})
        return {"at": at, "sources": sources, "places": len(nodes)}

    def tier_date(self, tier: str, start: str) -> str:
        return scheme.next_review(tier, date.fromisoformat(start))
