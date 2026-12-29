"""Example rule-set material this package adds for a kind of organisation. Synthetic, like every rule set here.

The catalogue of example rule sets lives in :mod:`deputyguard.obligations`. This module adds to it, at import,
one further version of the healthcare example: the same federal example clocks, and two *state* example clocks
beside them, so that a healthcare incident can show both. The state rule is invented. It names no state, copies
no statute and carries no link, and its citation says so. Nobody's lawyer has reviewed any of it, a version is
in force in a workspace only after counsel switches it on, and nothing here is legal advice.
"""
from __future__ import annotations

from . import obligations as ob

STATE_CITATION = "State breach notification law (an invented example: it is no state's actual rule)"
STATE_VERSION = "2026.2"


def _state_rules() -> list[dict]:
    return [
        ob._ob("state-resident-notice", "Example state clock: notice to affected residents of the state",   # noqa: SLF001
               "conditional_rule", "notice", STATE_CITATION, "Affected residents of that state",
               trigger="discovered", method={"kind": "calendar_days", "days": 45}, lead={"days": 10},
               note="An invented state rule, shown beside the federal example so that both clocks can be seen. "
                    "Check the rule of each state your patients live in with counsel."),
        ob._ob("state-regulator-notice", "Example state clock: notice to the state's regulator, 250 or more "   # noqa: SLF001
               "residents of one state", "conditional_rule", "formal_submission", STATE_CITATION,
               "The state's regulator", trigger="discovered", method={"kind": "calendar_days", "days": 45},
               lead={"days": 10}, condition={"measure": "people_max_state", "op": ">=", "value": 250},
               note="An invented state rule. The line of 250 residents is an example, not any state's threshold."),
    ]


def install() -> None:
    """Add the version once. Importing this module again changes nothing."""
    versions = ob.CATALOGUE["clinic-example"]["versions"]
    if STATE_VERSION in versions:
        return
    first = versions["2026.1"]
    versions[STATE_VERSION] = {
        "effective_from": "2026-07-01", "review_by": "2027-12-31",
        "note": "A synthetic revision that adds two invented state example clocks beside the federal example. "
                "The federal example is unchanged.",
        "obligations": [*first["obligations"], *_state_rules()]}


install()
