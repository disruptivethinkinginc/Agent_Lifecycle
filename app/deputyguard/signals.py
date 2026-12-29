"""What an endpoint or runtime signal may be read as, and what it may not.

This is the kit's standalone contract fixture (``endpoint-fixtures.mjs``, kept unchanged at the repository
root) as a function of the service. It classifies events and removes duplicates within a scope. It says
nothing about how accurate a sensor is, who a producer is, or which platforms report.

Installed, configured, launched, attempted and completed are separate facts. Only a final, successful
response with a positive whole count, a logical identifier, a scope and a tenant is a completed generation,
and one logical call counts once however often it is reported. Whether an event is trusted is decided before
it arrives here, by who produced it. It is never a field a producer can set on its own event.
"""
from __future__ import annotations

from typing import Iterable, Mapping

RULES = {
    "inventory": "present", "config": "configured", "launch": "running",
    "sdk_dependency": "present", "ci_callsite": "potential", "discovery": "discovery",
    "provider_attempt": "attempt", "blocked": "blocked", "explicit_prompt": "interaction",
    "tool_call": "tool_attempt", "tool_success": "tool_completed",
}
LABELS = ("present", "configured", "running", "potential", "discovery", "attempt", "blocked", "interaction",
          "tool_attempt", "tool_completed", "generation", "unresolved", "unverified", "unknown")
SAYS = {
    "present": "Installed or declared. That is not use.",
    "configured": "Switched on in a tool. That is not use.",
    "running": "The program was started. Nothing shows a request was sent.",
    "potential": "A build names a model call. Nothing shows it ran.",
    "discovery": "A list of tools was read. No tool was called.",
    "attempt": "A request was attempted. Nothing shows a response.",
    "blocked": "A request was refused or blocked.",
    "interaction": "A person submitted a request, as the vendor counts it.",
    "tool_attempt": "A tool call was attempted.",
    "tool_completed": "A tool call completed. That is not a model response.",
    "generation": "A completed response, counted once for each logical call.",
    "unresolved": "A response was reported without what is needed to count it.",
    "unverified": "Reported by a producer nobody approved. It counts for nothing.",
    "unknown": "A kind of event this version does not recognise.",
}
MAX_COUNT = 2 ** 53 - 1


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= MAX_COUNT


def completion(event: Mapping) -> tuple | None:
    """The key of a completed generation, or None. A count is a whole number, never a truth value."""
    if (event.get("final") is True and event.get("success") is True and _whole(event.get("tokens"))
            and event["tokens"] > 0 and event.get("logical_id") and event.get("scope") and event.get("tenant")):
        return event["tenant"], event["scope"], event["logical_id"]
    return None


def reduce(events: Iterable[Mapping]) -> tuple[list[str], int]:
    """Labels in the order they were first seen, and how many distinct completed generations there were."""
    observations: list[str] = []
    completed: set[tuple] = set()

    def note(label: str) -> None:
        if label not in observations:
            observations.append(label)

    for event in events:
        if event.get("trusted") is not True:
            note("unverified")
            continue
        if event.get("kind") == "response":
            key = completion(event)
            if key is None:
                note("unresolved")
            else:
                completed.add(key)
                note("generation")
        else:
            note(RULES.get(event.get("kind"), "unknown"))
    return observations, len(completed)
