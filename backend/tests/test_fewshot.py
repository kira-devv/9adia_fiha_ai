"""Few-shot examples come from the VehiDE TRAIN split and are redacted before leaving the machine."""

from __future__ import annotations

import json

from PIL import Image

from app.agents.image_agent import FEWSHOT_FILE, redact_vehide


def test_fewshot_examples_are_train_split_only():
    if not FEWSHOT_FILE.exists():
        return
    ex = json.loads(FEWSHOT_FILE.read_text())
    assert 3 <= len(ex) <= 5
    assert all(e["split"] == "train" and e["path"].startswith("image/") for e in ex)
    val = {e for e in ("validation/",)}
    assert not any(e["path"].startswith(tuple(val)) for e in ex)


def test_redaction_blacks_out_overlay_corner(tmp_path):
    src = tmp_path / "in.jpg"
    Image.new("RGB", (800, 600), (250, 250, 250)).save(src)
    out = redact_vehide(src, tmp_path / "out.jpg")
    with Image.open(out) as im:
        assert max(im.size) <= 768
        r, g, b = im.getpixel((10, 10))
        assert r + g + b < 30  # overlay area is black
        assert sum(im.getpixel((im.size[0] - 5, im.size[1] - 5))) > 600  # rest untouched
