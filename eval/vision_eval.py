"""Vision evaluation on VehiDE validation photos: zero-shot vs few-shot x VISION_REASONING minimal vs low.

    python eval/vision_eval.py [--n 60] [--seed 2026] [--configs zero-minimal,zero-low,few-minimal,few-low]
                               [--out eval/results.json]

Protocol (also written into the report):
- Damaged photos: 2 x n images drawn (seeded) from the VehiDE **validation** split (0Val_via_annos.json); never the
  few-shot examples, which come from the train split. First half = dev (all configurations, pick the winner), second
  half = report (winner only).
- Labels: every VehiDE image is annotated with damage, so the reference is damage=true. Severity is a **proxy**: the
  most severe annotated damage type, mapped as in backend/scripts/pick_fewshot.py (scratch -> minor; dent, tear, broken
  glass, broken lamp -> moderate; puncture, missing part -> severe).
- Negatives (20, 10 dev + 10 report): crops of VehiDE validation photos that do not intersect any annotated damage
  polygon (bounding boxes + 8 % margin). Unannotated damage can still appear in a crop, so specificity is a lower bound.
- Non-car images (10, 5 + 5): synthetic drawings of other scenes (kitchen, house, bicycle, ...). They test the
  is_vehicle check, not photo realism.
- Every image is redacted (overlay blacked out, downscaled to 768 px) before it is sent, exactly as the ImageAgent does.
- The primary VISION_MODEL only (no fallback), with retries; failed calls are counted, not scored. Each configuration
  has its own cache folder because the gateway's cache key does not include the reasoning effort.
- Winner: best mean of (damage recall, severity agreement, negative specificity, non-car rejection) on dev; ties go to
  the cheaper configuration (zero-shot, then minimal).
VehiDE images are never written to the repository.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from metrics import wilson

VEHIDE = ROOT / "database" / "vehide"
WORK = ROOT / "database" / "storage" / "vision-eval"  # git-ignored (database/storage)
SEVERITY = {"tray_son": "minor", "mop_lom": "moderate", "rach": "moderate", "vo_kinh": "moderate",
            "be_den": "moderate", "thung": "severe", "mat_bo_phan": "severe"}
ORDER = ["none", "minor", "moderate", "severe"]
CONFIGS = {"zero-minimal": ("zero", "minimal"), "zero-low": ("zero", "low"),
           "few-minimal": ("few", "minimal"), "few-low": ("few", "low")}

NON_CAR = {  # (title, body) of simple synthetic scenes, 800x600
    "kitchen": '<rect width="800" height="600" fill="#f3efe6"/><rect x="80" y="300" width="640" height="220" '
               'fill="#c8a97e"/><circle cx="600" cy="250" r="60" fill="#555"/>',
    "house": '<rect width="800" height="600" fill="#cfe8ff"/><rect x="250" y="260" width="300" height="240" '
             'fill="#e9d8b5"/><path d="M220 270 L400 130 L580 270 Z" fill="#a33"/><rect x="370" y="380" width="60" '
             'height="120" fill="#6b4"/>',
    "bicycle": '<rect width="800" height="600" fill="#eef"/><circle cx="250" cy="380" r="110" fill="none" '
               'stroke="#222" stroke-width="10"/><circle cx="550" cy="380" r="110" fill="none" stroke="#222" '
               'stroke-width="10"/><path d="M250 380 L380 250 L550 380 M380 250 L470 250" stroke="#c22" '
               'stroke-width="10" fill="none"/>',
    "landscape": '<rect width="800" height="600" fill="#9cd3f5"/><rect y="380" width="800" height="220" '
                 'fill="#5a9e4b"/><circle cx="650" cy="110" r="60" fill="#fd4"/><path d="M80 380 L240 170 L400 380Z" '
                 'fill="#777"/>',
    "cat": '<rect width="800" height="600" fill="#fafafa"/><ellipse cx="400" cy="380" rx="170" ry="120" '
           'fill="#e8a14f"/><circle cx="400" cy="220" r="90" fill="#e8a14f"/><path d="M330 160 L345 90 L380 140Z '
           'M470 160 L455 90 L420 140Z" fill="#e8a14f"/>',
    "fruit_bowl": '<rect width="800" height="600" fill="#fff7e8"/><path d="M200 330 Q400 520 600 330 Z" '
                  'fill="#8a5a3c"/><circle cx="330" cy="300" r="55" fill="#d22"/><circle cx="430" cy="290" r="60" '
                  'fill="#fb2"/><circle cx="500" cy="315" r="45" fill="#4a3"/>',
    "laptop": '<rect width="800" height="600" fill="#ddd"/><rect x="220" y="140" width="360" height="230" rx="10" '
              'fill="#222"/><rect x="240" y="160" width="320" height="190" fill="#38c"/><path d="M170 390 L630 390 '
              'L660 440 L140 440 Z" fill="#999"/>',
    "bookshelf": '<rect width="800" height="600" fill="#f4ecdf"/><rect x="200" y="80" width="400" height="460" '
                 'fill="#7a5230"/><rect x="220" y="110" width="40" height="120" fill="#c33"/><rect x="265" y="120" '
                 'width="35" height="110" fill="#36c"/><rect x="305" y="105" width="45" height="125" fill="#3a6"/>',
    "sofa_room": '<rect width="800" height="600" fill="#efe9e1"/><rect x="150" y="320" width="500" height="150" '
                 'rx="30" fill="#4b6584"/><rect x="150" y="250" width="500" height="100" rx="30" fill="#576f8f"/>',
    "flower": '<rect width="800" height="600" fill="#e8f6e8"/><path d="M400 560 L400 300" stroke="#383" '
              'stroke-width="12"/><circle cx="400" cy="250" r="40" fill="#fc3"/><circle cx="340" cy="250" r="40" '
              'fill="#f6a"/><circle cx="460" cy="250" r="40" fill="#f6a"/><circle cx="400" cy="190" r="40" '
              'fill="#f6a"/>',
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def proxy_severity(regions: list[dict]) -> str:
    return max((SEVERITY[r["class"]] for r in regions), key=ORDER.index)


def bbox(r: dict, margin: float, w: int, h: int) -> tuple[float, float, float, float]:
    x0, x1, y0, y1 = min(r["all_x"]), max(r["all_x"]), min(r["all_y"]), max(r["all_y"])
    mx, my = (x1 - x0) * margin + w * 0.02, (y1 - y0) * margin + h * 0.02
    return x0 - mx, y0 - my, x1 + mx, y1 + my


def damage_free_crop(path: Path, regions: list[dict], rng: random.Random) -> tuple[int, int, int, int] | None:
    from PIL import Image

    with Image.open(path) as im:
        w, h = im.size
    boxes = [bbox(r, 0.08, w, h) for r in regions]
    for _ in range(200):
        cw, ch = int(w * rng.uniform(0.3, 0.45)), int(h * rng.uniform(0.3, 0.45))
        x, y = rng.randint(0, w - cw), rng.randint(int(h * 0.15), h - ch)  # skip the overlay band at the top
        if not any(x < b[2] and x + cw > b[0] and y < b[3] and y + ch > b[1] for b in boxes):
            return x, y, x + cw, y + ch
    return None


def prepare(n: int, seed: int) -> list[dict]:
    """Image set: [{id, half, kind: damaged|negative|non_car, path (redacted PNG/JPEG), label}]."""
    from PIL import Image

    from app.agents.image_agent import redact_vehide

    ann = json.loads((VEHIDE / "0Val_via_annos.json").read_text())
    fewshot = {x["name"] for x in json.loads((ROOT / "backend/app/agents/fewshot/vehide_examples.json").read_text())}
    names = sorted(k for k in ann if k not in fewshot and (VEHIDE / "validation/validation" / k).exists())
    rng = random.Random(seed)
    rng.shuffle(names)
    items = []
    for i, name in enumerate(names[: 2 * n]):
        dst = redact_vehide(VEHIDE / "validation/validation" / name, WORK / "redacted" / name)
        items.append({"id": name, "half": "dev" if i < n else "report", "kind": "damaged", "path": str(dst),
                      "label": {"damage": True, "severity": proxy_severity(ann[name]["regions"]),
                                "types": sorted({r["class"] for r in ann[name]["regions"]})}})
    neg = 0
    for name in names[2 * n:]:
        if neg == 20:
            break
        src = VEHIDE / "validation/validation" / name
        box = damage_free_crop(src, ann[name]["regions"], rng)
        if box is None:
            continue
        dst = WORK / "negatives" / f"crop-{name}"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(src) as im:
                im = im.convert("RGB").crop(box)
                im.thumbnail((768, 768))
                im.save(dst, "JPEG", quality=85)
        items.append({"id": f"crop-{name}", "half": "dev" if neg < 10 else "report", "kind": "negative",
                      "path": str(dst), "label": {"damage": False, "severity": "none"}})
        neg += 1
    import cairosvg

    for j, (scene, body) in enumerate(NON_CAR.items()):
        dst = WORK / "non_car" / f"{scene}.png"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">{body}</svg>'
            cairosvg.svg2png(bytestring=svg.encode(), write_to=str(dst))
        items.append({"id": scene, "half": "dev" if j < 5 else "report", "kind": "non_car", "path": str(dst),
                      "label": {"is_vehicle": False}})
    return items


async def run_config(items: list[dict], name: str, s0) -> list[dict]:
    from app.agents.image_agent import SYSTEM, ImageReading, load_fewshot
    from app.infra.llm_gateway import LLMGateway

    fs_mode, effort = CONFIGS[name]
    s = s0.model_copy(update={"vision_reasoning": effort, "vision_fallback": "",
                              "llm_cache_dir": str(WORK / "cache" / name)})
    calls: list = []

    async def sink(rec):
        calls.append(rec)

    llm = LLMGateway(s, sink=sink)
    fewshot = load_fewshot(fs_mode)
    rows = []

    async def one(it: dict):
        p = Path(it["path"])
        images = [*fewshot, (p, "Claim photo to assess:" if fewshot else None)]
        t0 = time.perf_counter()
        res = await llm.json_call("image_agent", "vision", ImageReading, SYSTEM,
                                  "Assess the claim photo. Return the JSON object.", stage="image", images=images,
                                  file_hashes=[sha(p)] + [str(q) for q, _ in fewshot])
        r = res.value
        rows.append({"id": it["id"], "half": it["half"], "kind": it["kind"], "label": it["label"],
                     "ok": r is not None, "error": None if r else (res.error or "")[:200], "model": res.model,
                     "latency_ms": int((time.perf_counter() - t0) * 1000),
                     "got": None if r is None else {"is_vehicle": r.is_vehicle, "damage": r.damage and r.is_vehicle,
                                                    "severity": r.severity if r.is_vehicle else "none",
                                                    "zone": r.zone, "confidence": r.confidence}})

    await asyncio.gather(*(one(it) for it in items))
    cost = sum(c.cost_usd for c in calls)
    for r in rows:
        r["config"] = name
    rows.sort(key=lambda r: r["id"])
    print(f"  {name}: {sum(r['ok'] for r in rows)}/{len(rows)} answered, ${cost:.4f}", flush=True)
    return rows, cost, [c for c in calls if not c.cached]


def score(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["ok"]]
    dmg = [r for r in ok if r["kind"] == "damaged"]
    neg = [r for r in ok if r["kind"] == "negative"]
    nc = [r for r in ok if r["kind"] == "non_car"]

    def rate(k, n):
        return None if not n else round(k / n, 4)

    rec = sum(r["got"]["damage"] for r in dmg)
    sev = sum(r["got"]["severity"] == r["label"]["severity"] for r in dmg)
    within = sum(abs(ORDER.index(r["got"]["severity"]) - ORDER.index(r["label"]["severity"])) <= 1 for r in dmg)
    spec = sum(not r["got"]["damage"] for r in neg)
    ncr = sum(not r["got"]["is_vehicle"] for r in nc)
    conf = {e: Counter(r["got"]["severity"] for r in dmg if r["label"]["severity"] == e) for e in ORDER[1:]}
    out = {
        "n": len(rows), "failed": len(rows) - len(ok),
        "damage_recall": rate(rec, len(dmg)), "damage_recall_ci95": wilson(rec, len(dmg)) if dmg else None,
        "severity_agreement": rate(sev, len(dmg)), "severity_within_one": rate(within, len(dmg)),
        "negative_specificity": rate(spec, len(neg)), "n_negatives": len(neg),
        "non_car_rejected": rate(ncr, len(nc)), "non_car_vehicle_false_positive": rate(len(nc) - ncr, len(nc)),
        "n_non_car": len(nc), "n_damaged": len(dmg),
        "severity_confusion": {"labels": ORDER, "rows_expected_cols_got": [[conf[e].get(g, 0) for g in ORDER]
                                                                            for e in ORDER[1:]],
                               "expected": ORDER[1:]},
        "latency_p50_ms": sorted(r["latency_ms"] for r in ok)[len(ok) // 2] if ok else None,
    }
    parts = [out[k] for k in ("damage_recall", "severity_agreement", "negative_specificity", "non_car_rejected")]
    out["selection_score"] = round(sum(x for x in parts if x is not None) / max(1, sum(x is not None for x in parts)),
                                   4)
    return out


def p(x) -> str:
    return "–" if x is None else f"{x * 100:.0f} %"


def render(v: dict) -> tuple[str, dict]:
    w, rep = v["winner"], v["report"]
    rows = [[c, p(m["damage_recall"]), p(m["severity_agreement"]), p(m["severity_within_one"]),
             p(m["negative_specificity"]), p(m["non_car_rejected"]), m["failed"], f"{m['selection_score']:.3f}",
             f"${v['cost_by_config'][c]:.4f}"] for c, m in v["dev"].items()]
    head = ["Config (dev)", "Damage recall", "Severity exact", "Severity ±1", "Negatives: no damage",
            "Non-car rejected", "Failed", "Score", "Cost"]
    md = [(f"VehiDE validation photos, {v['meta']['date'][:10]}, model `{v['meta']['model']}` (no fallback). "
          f"Dev: {v['dev'][w]['n']} images per configuration; report half: winner only.\n"),
          "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    ci = rep["damage_recall_ci95"]
    md.append(f"\n**Winner on dev: `{w}`.** On the report half ({rep['n_damaged']} damaged, {rep['n_negatives']} "
              f"negatives, {rep['n_non_car']} non-car): damage recall {p(rep['damage_recall'])}"
              f"{f' (95 % CI {p(ci[0])}–{p(ci[1])})' if ci else ''}, severity agreement with the proxy "
              f"{p(rep['severity_agreement'])} (±1 level: {p(rep['severity_within_one'])}), negatives read as "
              f"undamaged {p(rep['negative_specificity'])}, non-car images rejected {p(rep['non_car_rejected'])} "
              f"(is_vehicle false positives {p(rep['non_car_vehicle_false_positive'])}), {rep['failed']} failed "
              f"calls.\n")
    sc = rep["severity_confusion"]
    md.append("| proxy \\ got | " + " | ".join(sc["labels"]) + " |\n|" + "---|" * (len(sc["labels"]) + 1))
    md += [f"| {e} | " + " | ".join(str(x) for x in sc["rows_expected_cols_got"][i]) + " |"
           for i, e in enumerate(sc["expected"])]
    md.append("\nMethod: severity labels are a proxy from damage types; negatives are damage-free crops of damaged "
              "photos (bounding boxes + margin), so they are not photos of undamaged cars; non-car images are "
              "synthetic drawings. VehiDE has no zone labels, so zones are not scored.")
    dash = {"note": (f"VehiDE validation split, model {v['meta']['model']}, run {v['meta']['date'][:10]}. Severity "
                     "labels are a proxy from damage types; negatives are damage-free crops; non-car images are "
                     "drawings. Winner chosen on the dev half, numbers below the tiles on the report half."),
            "headline": [["Winner (dev)", w], ["Damage recall", p(rep["damage_recall"])],
                         ["Severity = proxy", p(rep["severity_agreement"])],
                         ["Negatives read undamaged", p(rep["negative_specificity"])],
                         ["Non-car rejected", p(rep["non_car_rejected"])],
                         ["Severity ±1 level", p(rep["severity_within_one"])],
                         ["Failed calls (report)", str(rep["failed"])],
                         ["Total cost", f"${sum(v['cost_by_config'].values()) + v['report_cost']:.4f}"]],
            "tables": [{"title": "Configurations on the dev half", "head": head, "rows": rows},
                       {"title": f"Severity, report half ({w}): proxy label (rows) vs model (columns)",
                        "head": ["proxy \\ got", *sc["labels"]],
                        "rows": [[e, *sc["rows_expected_cols_got"][i]] for i, e in enumerate(sc["expected"])]}]}
    return "\n".join(md), dash


async def main(a) -> int:
    from app.config import get_settings

    s0 = get_settings()
    if s0.llm_mode != "live":
        sys.exit("vision_eval needs LLM_MODE=live and a VISION_MODEL key.")
    items = prepare(a.n, a.seed)
    dev = [i for i in items if i["half"] == "dev"]
    report_items = [i for i in items if i["half"] == "report"]
    print(f"{len(dev)} dev images, {len(report_items)} report images; model {s0.vision_model}")
    dev_scores, cost_by, all_rows = {}, {}, []
    for c in a.configs.split(","):
        rows, cost, _ = await run_config(dev, c, s0)
        dev_scores[c], cost_by[c] = score(rows), round(cost, 6)
        all_rows += rows
    order = list(CONFIGS)
    winner = max(dev_scores, key=lambda c: (dev_scores[c]["selection_score"], -order.index(c)))
    rows, rcost, _ = await run_config(report_items, winner, s0)
    all_rows += rows
    v = {"meta": {"date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "model": s0.vision_model, "seed": a.seed,
                  "n_per_half": a.n, "split": "VehiDE validation (0Val_via_annos.json)",
                  "fewshot_examples": "4 VehiDE train images (backend/app/agents/fewshot/vehide_examples.json)"},
         "dev": dev_scores, "winner": winner, "report": score(rows), "cost_by_config": cost_by,
         "report_cost": round(rcost, 6), "rows": all_rows}
    v["report_md"], v["dashboard"] = render(v)
    out = Path(a.out)
    res = json.loads(out.read_text()) if out.exists() else {}
    res["vision"] = v
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    if res.get("meta"):
        import report

        out.with_name("report.md").write_text(report.render(res))
    print(v["report_md"])
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--configs", default=",".join(CONFIGS))
    ap.add_argument("--out", default=str(ROOT / "eval" / "results.json"))
    sys.exit(asyncio.run(main(ap.parse_args())))
