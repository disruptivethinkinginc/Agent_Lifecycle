"""The lifecycle's fixed words and tables: eight stages, one example risk scheme, what each tier asks for.

The scheme is an example that ships with DeputyGuard. It is not a rule set, no authority wrote it and it decides
nothing about what the law asks of anyone. It lives in this one module so that a workspace's own scheme could take
its place without touching a screen. Nothing here reads or writes a record.
"""
from __future__ import annotations

from datetime import date, timedelta

SCHEME = {"id": "example-1", "title": "DeputyGuard's example scheme",
          "says": "An example risk scheme that ships with DeputyGuard. No rule set and no authority wrote it."}

# key, what the stage is called. "Found" stands before the eight and is not one of them.
STAGES: tuple[tuple[str, str], ...] = (
    ("proposed", "Proposed"), ("assessed", "Assessed"), ("approved", "Approved"), ("in_service", "In service"),
    ("under_review", "Under review"), ("out_of_service", "Out of service"), ("retired", "Retired"),
    ("disposed", "Disposed"))
LABELS = {"found": "Found", **dict(STAGES)}
ORDER = {key: n for n, key in enumerate(("found", *(key for key, _ in STAGES)))}
# A case under way is named as under way, never as the stage it has not reached.
DOING = {"out_of_service": "Going out of service", "retired": "Being retired", "disposed": "Being disposed of"}

TIERS = {"low": "Low", "medium": "Medium", "high": "High"}
RANK = {"low": 0, "medium": 1, "high": 2}
# How long an attestation stands, by tier. An example interval, in this one table.
REVIEW_DAYS = {"low": 365, "medium": 182, "high": 90}
REVIEW_SAYS = {"low": "once a year", "medium": "every six months", "high": "every 90 days"}

# The questions, in the order they are asked. Every answer carries the tier it calls for on its own and the words
# the reason uses for it. "Not sure" counts as the more cautious answer, and the reason says that it was not known.
QUESTIONS: tuple[dict, ...] = (
    {"key": "affects_people", "label": "Decisions about a person",
     "asks": "Does it make or inform a decision about a person, such as a customer or an employee?",
     "options": (("no", "No", "low", None),
                 ("informs", "It informs a decision somebody makes", "medium", "it informs a decision about a person"),
                 ("decides", "It makes the decision", "high", "it makes a decision about a person"),
                 ("not_sure", "Not sure", "high", "nobody could say whether it decides about a person"))},
    {"key": "data_class", "label": "Most sensitive data",
     "asks": "What is the most sensitive data it touches?",
     "options": (("public", "Public or internal", "low", None),
                 ("confidential", "Confidential business data", "medium", "it touches confidential data"),
                 ("personal", "Personal, health or financial data", "medium", "it touches personal data"),
                 ("not_sure", "Not sure", "medium", "nobody could say what data it touches"))},
    {"key": "autonomy", "label": "Autonomy",
     "asks": "What can it do without a person approving each step?",
     "options": (("suggests", "Nothing: it suggests and a person acts", "low", None),
                 ("approved_steps", "It acts, and a person approves each step", "low", None),
                 ("alone", "It acts on its own", "medium", "it acts without a person approving each step"),
                 ("not_sure", "Not sure", "medium", "nobody could say what it may do on its own"))},
    {"key": "sends_outside", "label": "Outside the company",
     "asks": "Can it send anything outside the company?",
     "options": (("no", "No", "low", None), ("yes", "Yes", "medium", "it can send outside the company"),
                 ("not_sure", "Not sure", "medium", "nobody could say whether it can send outside the company"))},
    {"key": "undo", "label": "Undoing it",
     "asks": "Can what it does be undone?",
     "options": (("yes", "Yes, easily", "low", None),
                 ("hard", "Only with effort", "medium", "what it does is hard to undo"),
                 ("no", "No", "medium", "what it does cannot be undone"),
                 ("not_sure", "Not sure", "medium", "nobody could say whether what it does can be undone"))},
)
ANSWERS = {q["key"]: {value: (label, tier, why) for value, label, tier, why in q["options"]} for q in QUESTIONS}

EVIDENCE = {
    "validation": ("Validation before release", "Who tested it before it was put to use, and what the result was."),
    "outcome_testing": ("Outcome testing", "A check that its results are right and fair for the people they touch."),
    "monitoring": ("Monitoring plan", "What is watched once it runs, by whom, and what would make somebody stop it."),
    "exit_plan": ("Exit plan", "How to turn it off, and what must stay in place when it is."),
    "other": ("Anything else asked for", "What an approver asked for beyond the list, or an answer to their question."),
}
REQUIRED = {"low": ("validation", "exit_plan"), "medium": ("validation", "monitoring", "exit_plan"),
            "high": ("validation", "outcome_testing", "monitoring", "exit_plan")}
# Who approves, by tier. The service holds the rule; a screen only repeats it.
APPROVERS = {"low": ("reviewer", "risk"), "medium": ("reviewer", "risk"), "high": ("risk",)}
APPROVER_SAYS = {
    "low": "An approver who did not propose it and does not own it",
    "medium": "An approver who did not propose it and does not own it",
    "high": "The risk owner, who did not propose it and does not own it",
}
CONFIRMS = (("purpose", "Its purpose is still what the record says"), ("owner", "I am still the right owner"),
            ("deputy", "The deputy is still right"), ("access", "What it can reach is what it needs"),
            ("needed", "It is still needed"))
OUTCOMES = {
    "add": ("Add to the list", "Added to the list"),
    "not_ai": ("Not AI", "Not AI"),
    "duplicate": ("Duplicate of a named record", "Duplicate"),
    "not_allowed": ("Not allowed", "Not allowed"),
}
TYPES = {"agent": "Agent", "automation": "Automation", "tool": "AI tool"}


def tier_of(answers: dict[str, str]) -> dict:
    """The tier a full set of answers gives, with the reason in one sentence. The same answers give the same tier."""
    called = {key: ANSWERS[key][answers[key]] for key in ANSWERS}
    whys = {key: why for key, (_, _, why) in called.items() if why}
    tier = max((t for _, t, _ in called.values()), key=RANK.__getitem__)
    lead = [whys[key] for key in called if called[key][1] == tier and key in whys]
    # Acting alone on something that leaves the company or cannot be taken back is the scheme's one combination.
    alone = answers["autonomy"] in ("alone", "not_sure")
    if tier != "high" and alone and (answers["sends_outside"] != "no" or answers["undo"] in ("no", "not_sure")):
        tier = "high"
        lead = [whys["autonomy"]] + [whys[key] for key in ("sends_outside", "undo")
                                     if key in whys and answers[key] != "hard"]
    if not lead:
        reason = ("Low, because it decides nothing about a person, touches no sensitive data, does not act on its own, "
                  "sends nothing outside and can be undone.")
    else:
        reason = f"{TIERS[tier]}, because {_join(lead)}."
    return {"tier": tier, "label": TIERS[tier], "reason": reason, "basis": SCHEME["title"],
            "evidence": [{"item": item, "label": EVIDENCE[item][0], "means": EVIDENCE[item][1]}
                         for item in REQUIRED[tier]],
            "approver": APPROVER_SAYS[tier], "review": f"Reviewed {REVIEW_SAYS[tier]}", "review_days": REVIEW_DAYS[tier]}


def next_review(tier: str, start: date) -> str:
    return (start + timedelta(days=REVIEW_DAYS[tier])).isoformat()


def questions() -> list[dict]:
    """The questions as a form asks them. What an answer calls for is not told: the tier says it."""
    return [{"key": q["key"], "label": q["label"], "asks": q["asks"],
             "options": [{"value": value, "label": label} for value, label, _, _ in q["options"]]} for q in QUESTIONS]


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
