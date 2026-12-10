"""Guard: decisions come from rules, never from case IDs or values copied from the kit's cases.

The app code (backend/app) must not contain the kit's claim IDs, policy IDs, expected amounts or incident dates.
Sample IDs live in the data files only; expected answers live in database/ and tests/ only.
"""

from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN = re.compile(r"CLM-SYN|CLM-DEMO|SYN-00|POL-SYN|\b1550\b|\b1850\b|\b9800\b|2026-11-")


def test_app_has_no_hardcoded_case_values():
    hits = [
        f"{p.relative_to(APP.parent)}:{i}: {line.strip()}"
        for p in sorted(APP.rglob("*")) if p.is_file() and p.suffix in {".py", ".json", ".md", ".txt", ".yaml", ".yml"}
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if FORBIDDEN.search(line)
    ]
    assert not hits, "case-specific values in app code:\n" + "\n".join(hits)


async def test_sample_api_exposes_no_answer_key(client):
    r = await client.get("/api/samples")
    assert r.status_code == 200
    for s in r.json():
        assert set(s) == {"sample_id", "title", "description"}
        assert not re.search(r"covered|exclu|contradict|fraud|risk|missing", s["title"], re.I), s["title"]
