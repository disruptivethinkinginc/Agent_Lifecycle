"""What each plan includes, in one table.

A plan is a fact about the workspace record. It is read on the server for every request and is kept
apart from membership, role, authorization, evidence and approvals: none of those is granted by a
plan, and a plan is never read from a request, a header or a tool argument. These are synthetic
plan fixtures. There is no billing here and no price.

What a plan never gates: known risks, source gaps, shared users, exports, earlier evidence, the
change comparison, basic ownership (a proposed owner, their acceptance, a keep decision), the
retirement contract, the quarantine and retirement previews, a case's checklist, a hold, a contradiction and
what is known to remain. The limits
below apply when something new is stored, never when something already stored is read.
"""
from __future__ import annotations

from .domain import EDITIONS
from .errors import LimitExceeded, PlanRequired, SubsetMustKeep

__all__ = ["FEATURES", "LIMITS", "LIMIT_NAMES", "LimitExceeded", "PlanRequired", "SubsetMustKeep", "includes",
           "limit", "limits", "require", "exceeded", "comparison"]

# feature -> the first plan that includes it
FEATURES: dict[str, str] = {
    "groups": "Essentials",                # default and saved groups, refreshed each time they are read
    "digest": "Essentials",                # the weekly digest preview
    "mcp_reads": "Essentials",             # MCP reads of the caller's own workspace; samples answer on every plan
    "approvals": "Professional",           # access requests, their approval, and recorded review of a change
    "guided_release": "Essentials",        # a release plan for a quarantine case, and its review
    "case_tools": "Professional",          # case and preview tools over MCP: quarantine, and retirement reads
    "verified_quarantine": "Professional",  # readings weighed as independent evidence; the records that follow
    "verified_retirement": "Professional",  # receipts weighed as independent evidence; the Retirement Evidence Record
    "compliance": "Professional",          # the compliance workspace: examinations, samples and decision traces
    "routes": "Professional",              # company-chosen notification routes; the in-app queue is on every plan
    "connectors": "Essentials",            # connecting a source and asking it to read; Free keeps one manual source
    "destroy": "Premium",                  # destruction planning, the manifest, recovery tracking and the sample
}
FEATURE_SAYS = {
    "destroy": "Disposal planning, the disposal list, recovery-window tracking and the sample certificate are part "
               "of the Premium plan. What is known to remain is shown on every plan, and a case that is already "
               "open stays readable and can still be reconciled or stopped.",
    "connectors": "Connecting a source and asking it to read are part of the Essentials plan. Importing a file by "
                  "hand works on every plan, everything already read stays visible, and a connector can be "
                  "disconnected on any plan.",
    "groups": "Saved views are part of the Essentials plan. Every item a view would show is on the Workbench on every plan.",
    "digest": "The weekly digest is part of the Essentials plan. The Workbench and What changed show the same items "
              "on every plan.",
    "mcp_reads": "MCP reads of your own workspace are part of the Essentials plan. The sample workspaces answer "
                 "over MCP on every plan.",
    "approvals": "Access requests, approvals and recorded decisions on a change are part of the Professional plan. "
                 "New access is still shown on the Workbench on every plan, and requests already recorded stay readable.",
    "guided_release": "A release plan and its approval are part of the Essentials plan. A case on this plan can still "
                      "be read, extended and closed, and what is known about it stays visible.",
    "case_tools": "Case and preview tools over MCP are part of the Professional plan. Every case stays readable "
                  "in DeputyGuard itself.",
    "routes": "Notification routes are part of the Professional plan. Everything that needs someone stays in the "
              "in-app queue on every plan, and a preservation block applies on every plan.",
    "compliance": "The compliance record (examinations, samples and decision traces) is part of the "
                  "Professional plan. Source gaps, what each source covers and every preservation block stay "
                  "visible on every plan.",
}
LIMIT_NAMES = ("managed_devices", "tracked_agents", "inventory_sources", "technicians")
LIMITS: dict[str, dict[str, int]] = {
    "Free": {"managed_devices": 25, "tracked_agents": 5, "inventory_sources": 1, "technicians": 1},
}


FEATURE_NAMES = {
    "groups": "Saved views", "digest": "Weekly digest preview", "mcp_reads": "Questions from an approved assistant (MCP)",
    "connectors": "Connections that read a source for you", "guided_release": "Guided release from out of service",
    "approvals": "Access requests and approvals", "case_tools": "Case tools for an approved assistant (MCP)",
    "verified_quarantine": "Out-of-service checks accepted as evidence",
    "verified_retirement": "Retirement checks accepted as evidence", "compliance": "Examinations, samples and decision traces",
    "routes": "Notice routes you choose", "destroy": "Disposal planning and the sample record",
}
LIMIT_SAYS = {
    "managed_devices": "Computers kept from a computer list",
    "tracked_agents": "Automations, agents and tools in the inventory",
    "inventory_sources": "Computer lists (an application summary with counts only is not counted)",
    "technicians": "People who run the workspace (approvers and other readers are not counted)",
}
ALWAYS = ("Known risks and warnings", "Gaps in what the sources cover", "Who shares an account or a folder",
          "Earlier imports and the comparison between them", "Every download", "A proposed owner and their answer",
          "The preview of taking something out of service or retiring it", "Holds, and what is known to remain")


def comparison(current: str) -> dict:
    """Every plan side by side: its limits and what it includes. No price is held anywhere in this build."""
    order = list(EDITIONS)
    return {
        "current": current,
        "plans": [{"edition": edition, "current": edition == current,
                   "limits": limits(edition),
                   "includes": {feature: includes(edition, feature) for feature in FEATURES}} for edition in order],
        "limits": [{"name": name, "says": LIMIT_SAYS[name]} for name in LIMIT_NAMES],
        "features": [{"name": feature, "says": FEATURE_NAMES[feature], "from": FEATURES[feature]}
                     for feature in sorted(FEATURES, key=lambda f: (order.index(FEATURES[f]), FEATURE_NAMES[f]))],
        "always": list(ALWAYS),
        "note": "Plans are sample records. Nothing is priced, sold or charged here, there is no "
                "trial, and a plan changes only through a command run on this computer. No plan hides a warning, "
                "a gap in coverage or a download.",
    }


def includes(edition: str, feature: str) -> bool:
    return EDITIONS.index(edition) >= EDITIONS.index(FEATURES[feature])


def limit(edition: str, name: str) -> int | None:
    """The limit, or None where the plan sets none."""
    if name not in LIMIT_NAMES:
        raise KeyError(name)
    return LIMITS.get(edition, {}).get(name)


def limits(edition: str) -> dict[str, int | None]:
    return {name: limit(edition, name) for name in LIMIT_NAMES}


def require(edition: str, feature: str) -> None:
    if not includes(edition, feature):
        raise PlanRequired(FEATURE_SAYS.get(feature), fields={
            "feature": feature, "plan": edition, "included_from": FEATURES[feature]})


def exceeded(edition: str, name: str, message: str, *, cap: int | None = None, **facts) -> LimitExceeded:
    """A refusal that names the limit. ``cap`` is for a limit of this build that no plan lifts."""
    return LimitExceeded(message, details={"limit": {
        "name": name, "plan": edition, "limit": cap if cap is not None else limit(edition, name), **facts}})
