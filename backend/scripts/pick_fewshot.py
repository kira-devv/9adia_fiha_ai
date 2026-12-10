"""Pick 4 labelled VehiDE TRAIN images as few-shot examples for the ImageAgent (never from validation).

VehiDE labels damage types (no zones, no undamaged photos). We map types to our severity scale:
  tray_son (scratch) -> minor; mop_lom (dent), rach (tear), vo_kinh (broken glass), be_den (broken lamp)
  -> moderate; thung (puncture), mat_bo_phan (missing part) -> severe.
Writes backend/app/agents/fewshot/vehide_examples.json (paths relative to database/vehide).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VEHIDE = ROOT / "database" / "vehide"
OUT = ROOT / "backend" / "app" / "agents" / "fewshot" / "vehide_examples.json"
TYPE_EN = {"tray_son": "scratch", "mop_lom": "dent", "rach": "tear", "vo_kinh": "broken glass",
           "be_den": "broken lamp", "thung": "puncture", "mat_bo_phan": "missing part"}
SEVERITY = {"tray_son": "minor", "mop_lom": "moderate", "rach": "moderate", "vo_kinh": "moderate",
            "be_den": "moderate", "thung": "severe", "mat_bo_phan": "severe"}
ORDER = ["none", "minor", "moderate", "severe"]
WANTED = ["tray_son", "mop_lom", "vo_kinh", "mat_bo_phan"]  # one minor, two moderate, one severe


def main() -> None:
    ann = json.loads((VEHIDE / "0Train_via_annos.json").read_text())
    rng = random.Random(42)
    names = sorted(ann)
    rng.shuffle(names)
    picked = []
    for want in WANTED:
        for n in names:
            classes = {r["class"] for r in ann[n]["regions"]}
            p = VEHIDE / "image" / "image" / n
            if classes == {want} and p.exists() and p.stat().st_size < 400_000 and n not in [x["name"] for x in picked]:
                picked.append({"name": n, "path": f"image/image/{n}", "split": "train",
                               "label": {"damage": True, "damage_types": [TYPE_EN[want]],
                                         "severity": SEVERITY[want]}})
                break
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(picked, indent=2) + "\n")
    print(f"picked {len(picked)} train examples -> {OUT.relative_to(ROOT)}")
    for p in picked:
        print(" ", p["name"], p["label"])


if __name__ == "__main__":
    main()
