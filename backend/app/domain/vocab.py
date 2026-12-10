"""Shared vocabularies (zones, severities, coverage). Pure functions, no I/O."""

from __future__ import annotations

import re
import unicodedata

SEVERITY_ORDER = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}

# Typical upper bound of a repair amount for an observed severity (EUR). Used by the
# severity_amount_mismatch indicator. Hand-set; see docs/LIMITS.md.
SEVERITY_MAX_AMOUNT = {"none": 500, "minor": 1500, "moderate": 5000, "severe": float("inf")}

_ZONE_MAP = {
    "avant": "front", "front": "front", "arriere": "rear", "rear": "rear", "back": "rear",
    "gauche": "left", "left": "left", "droite": "right", "droit": "right", "right": "right",
    "portiere": "door", "porte": "door", "door": "door", "pare-chocs": "bumper", "parechoc": "bumper",
    "pare-choc": "bumper", "bumper": "bumper", "aile": "wing", "wing": "wing", "fender": "wing",
    "capot": "hood", "hood": "hood", "bonnet": "hood", "coffre": "trunk", "trunk": "trunk",
    "toit": "roof", "roof": "roof", "pare-brise": "windshield", "windshield": "windshield",
    "lateral": "side", "side": "side", "cote": "side", "moteur": "engine", "engine": "engine",
}
SIDES = {"left", "right"}
ENDS = {"front", "rear"}
PARTS = {"door", "bumper", "wing", "hood", "trunk", "roof", "windshield", "engine"}

COVERAGE_MAP = {
    "dommages collision": "collision_damage", "collision": "collision_damage", "collision_damage": "collision_damage",
    "vol": "theft", "theft": "theft", "bris de glace": "glass", "glass": "glass",
    "responsabilite civile": "third_party_liability", "third_party_liability": "third_party_liability",
}

INCIDENT_TO_COVERAGE = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}

# pipeline error codes after which a covered claim goes to human review with an extraction_issue reason (C-03)
DEGRADED_ERROR_CODES = frozenset({"extraction_failed", "llm_unavailable", "low_quality", "needs_human_review",
                                  "invalid_input"})


def fold(text: str) -> str:
    """Lowercase and strip accents."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def zone_tokens(zone: str | None) -> set[str]:
    if not zone:
        return set()
    out = set()
    for w in re.findall(r"[a-z][a-z-]*", fold(zone)):
        if w in _ZONE_MAP:
            out.add(_ZONE_MAP[w])
    return out


def zones_match(a: str | None, b: str | None) -> bool | None:
    """True/False when both zones are known, None when one is unknown."""
    ta, tb = zone_tokens(a), zone_tokens(b)
    if not ta or not tb:
        return None
    if (ta & SIDES) and (tb & SIDES) and not (ta & tb & SIDES):
        return False
    if (ta & ENDS) and (tb & ENDS) and not (ta & tb & ENDS):
        return False
    return bool(ta & tb)


def normalize_coverage(value: str) -> str:
    return COVERAGE_MAP.get(fold(value).strip(), fold(value).strip().replace(" ", "_"))
