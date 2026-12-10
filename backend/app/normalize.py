"""Normalisation layer between the repo's data files and the pipeline models.

- claim IDs: the kit's claim IDs are only *sample* IDs (labels for the demo menu); every run gets its own
  VC-… claim_id, and no pipeline stage ever reads the sample ID
- policies: looked up in policies.json; a policy that is missing there but embedded in the claim file
  (the kit's sample-claim) is used from the claim file and a normalisation note is logged
- coverage: "dommages collision" ↔ collision_damage (domain/vocab.py)
- attachment paths in claims.json are relative to database/synthetic-dataset/ (../sample-claim/...)
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from .config import get_settings
from .domain import ClaimForm, Policy, SampleInfo
from .domain.vocab import fold, normalize_coverage

INCIDENT_TYPE_MAP = {
    "collision": "collision", "dommages collision": "collision", "choc": "collision",
    "mechanical_failure": "mechanical_failure", "panne mecanique": "mechanical_failure", "mechanical": "mechanical_failure",
    "theft": "theft", "vol": "theft", "glass": "glass", "bris de glace": "glass",
}


def normalize_incident_type(value: str | None) -> str:
    return INCIDENT_TYPE_MAP.get(fold(value or "").strip(), "other")


class SampleCase(BaseModel):
    sample_id: str
    form: ClaimForm
    attachments: list[Path]
    inline_policy: Policy | None = None
    info: SampleInfo
    notes: list[str] = []


def _data() -> Path:
    return get_settings().data_path


@lru_cache
def load_policies() -> dict[str, Policy]:
    raw = json.loads((_data() / "synthetic-dataset" / "policies.json").read_text())
    return {
        p["policy_id"]: Policy(
            policy_id=p["policy_id"], product=p.get("product", ""), effective_from=p.get("effective_from"),
            effective_to=p.get("effective_to"), coverage=[normalize_coverage(c) for c in p.get("coverage", [])],
            deductible_eur=float(p.get("deductible_eur", 0)), source_ref=f"policies.json#{p['policy_id']}",
        )
        for p in raw
    }


def resolve_policy(policy_id: str, inline: Policy | None = None) -> tuple[Policy | None, list[str]]:
    pol = load_policies().get(policy_id.strip().upper())
    if pol:
        return pol, []
    if inline:
        return inline, [f"Policy {policy_id} is not in policies.json; using the policy embedded in the claim file."]
    return None, [f"Policy {policy_id} not found."]


def _title(form: ClaimForm, n_attachments: int) -> str:
    """Neutral menu label built from the claim data (never from the sample ID, never hinting the outcome)."""
    kind = form.incident_type.replace("_", " ")
    lang = " (French)" if form.language == "fr" else ""
    return f"{kind.capitalize()} claim, {n_attachments} attachment{'s' if n_attachments != 1 else ''}{lang}"


@lru_cache
def load_samples() -> dict[str, SampleCase]:
    base = _data() / "synthetic-dataset"
    claims = json.loads((base / "claims.json").read_text())
    out: dict[str, SampleCase] = {}
    for c in claims:
        form = ClaimForm(
            policy_id=c["policy_id"], incident_date=c["incident"]["date"],
            incident_type=normalize_incident_type(c["incident"]["type"]), description=c["incident"]["description"],
            claimed_amount_eur=c.get("estimated_amount_eur"), language="en",
        )
        out[c["claim_id"]] = SampleCase(
            sample_id=c["claim_id"], form=form,
            attachments=[(base / a).resolve() for a in c["attachments"]],
            info=SampleInfo(sample_id=c["claim_id"], title=_title(form, len(c["attachments"])),
                            description=c["incident"]["description"]),
        )
    # the kit's demo claim (French, embedded policy, 3 photos)
    sc = _data() / "sample-claim"
    d = json.loads((sc / "claim.json").read_text())
    pol = d["policy"]
    inline = Policy(policy_id=pol["policy_id"], coverage=[normalize_coverage(pol["coverage"])],
                    deductible_eur=float(pol["deductible_eur"]), source_ref=f"claim.json#/policy ({pol['policy_id']})")
    form = ClaimForm(
        policy_id=pol["policy_id"], incident_date=d["incident"]["date"],
        incident_type=normalize_incident_type(pol["coverage"]), description=d["incident"]["description"],
        claimed_amount_eur=d["incident"].get("estimated_amount_eur"), declared_at=d.get("declared_at"),
        location=d["incident"].get("location"), language="fr",
    )
    out[d["claim_id"]] = SampleCase(
        sample_id=d["claim_id"], form=form, attachments=[sc / a["path"] for a in d["attachments"]],
        inline_policy=inline,
        info=SampleInfo(sample_id=d["claim_id"], title=_title(form, len(d["attachments"])),
                        description=d["incident"]["description"]),
        notes=["Incident type derived from the policy coverage 'dommages collision' -> collision."],
    )
    return out
