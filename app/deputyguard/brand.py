"""The DeputyGuard brand contract, in one place, so the product and its tests read the same values.

The name is provisional. Nothing here claims a trademark, a registered name or a domain.
"""
from __future__ import annotations

NAME = "DeputyGuard"                      # one word, capital D and G, everywhere in the product
IDENTIFIER = "deputyguard"                # packages, entry points, environment variables
TAGLINE = "Every agent needs supervision."
CATEGORY = "AI agent management for IT generalists."
PITCH = "Find the AI your business uses. See what it can do. Turn it off safely when the work is done."
SAMPLE_CASE = "DG-1042"                   # the shape of a sample case number

# Local system fonts only; the console requests nothing from another origin.
TOKENS = {
    "ink": "#10243B",
    "action": "#1455CA",
    "safety": "#F59A39",                  # a restrained highlight with dark text; never the destructive colour
    "canvas": "#F4F7FA",
    "surface": "#FFFFFF",
    "success": "#13684C",
    "danger": "#B42318",                  # always with status text beside it
}

# Words the product does not use about its own results.
FORBIDDEN_CLAIMS = ("100% safe", "all traces erased", "fully compliant")
