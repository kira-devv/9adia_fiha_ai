"""Upload security: limits, allowlist, magic bytes, SVG attacks, path traversal, corrupt files, serving."""

from __future__ import annotations

import io

import httpx
import pytest
from PIL import Image

from app.main import create_app
from tests.conftest import DATA, make_settings

FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "description": "Lateral impact while parking.", "claimed_amount_eur": "1850"}
EST = (DATA / "sample-claim/repair-estimate.txt").read_bytes()
SVG = (DATA / "sample-claim/damage-left-side.svg").read_bytes()


def png_bytes(size=(200, 120), exif=False) -> bytes:
    im = Image.new("RGB", size, (40, 90, 200))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SecretCam"  # Make
        im.save(buf, "JPEG", exif=ex.tobytes())
    else:
        im.save(buf, "PNG")
    return buf.getvalue()


async def post(client, files, form=FORM):
    return await client.post("/api/claims", data=form, files=[("files", f) for f in files])


async def test_valid_upload_converts_svg_and_runs(client):
    r = await post(client, [("left.svg", SVG, "image/svg+xml"), ("est.txt", EST, "text/plain")])
    assert r.status_code == 202, r.text
    body = r.json()
    img = next(f for f in body["files"] if f["kind"] == "image")
    assert img["content_type"] == "image/png"
    served = await client.get(img["url"])
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.content.startswith(b"\x89PNG")  # never the raw SVG
    c = (await client.get(f"/api/claims/{body['claim_id']}")).json()
    assert c["pipeline_state"] == "done" and c["decision"]["decision"] == "covered"


async def test_oversized_file_rejected(tmp_path):
    app = create_app(make_settings(tmp_path, max_file_mb=1))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            big = b"A" * (1024 * 1024 + 10)
            r = await post(c, [("big.txt", big, "text/plain")])
            assert r.status_code == 413 and r.json()["code"] == "file_too_large"
            assert list((tmp_path / "up").iterdir()) == []  # nothing stored


async def test_total_body_limit(tmp_path):
    app = create_app(make_settings(tmp_path, max_total_mb=1, max_file_mb=1))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await post(c, [(f"f{i}.txt", b"B" * 900_000, "text/plain") for i in range(3)])
            assert r.status_code == 413


async def test_exe_renamed_png_rejected(client):
    r = await post(client, [("photo.png", b"MZ\x90\x00\x03" + b"\x00" * 200, "image/png")])
    assert r.status_code == 415 and r.json()["code"] == "invalid_input"
    assert "does not match" in r.json()["details"][0]["message"]


async def test_disallowed_extension(client):
    r = await post(client, [("run.exe", b"MZ" + b"\x00" * 50, "application/octet-stream")])
    assert r.status_code == 415


@pytest.mark.parametrize("payload,needle", [
    (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "script"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><rect onload="alert(1)" width="10" height="10"/></svg>', "event handler"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div>x</div></foreignObject></svg>', "foreignobject"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
     b'<image xlink:href="http://evil.example/x.png" width="10" height="10"/></svg>', "external"),
    (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
     b'<svg xmlns="http://www.w3.org/2000/svg"><text>&xxe;</text></svg>', "DTD"),
    (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>'
     b'<svg xmlns="http://www.w3.org/2000/svg"><text>&lol2;</text></svg>', "DTD"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(http://evil.example/a.css);</style></svg>',
     "external"),
])
async def test_svg_attacks_rejected(client, payload, needle):
    r = await post(client, [("x.svg", payload, "image/svg+xml")])
    assert r.status_code == 400, r.text
    assert needle.lower() in r.json()["details"][0]["message"].lower()


async def test_path_traversal_filename_is_neutralised(client, svc):
    r = await post(client, [("../../../../etc/passwd.txt", EST, "text/plain")])
    assert r.status_code == 202
    f = r.json()["files"][0]
    assert f["original_name"] == "passwd.txt"
    inp = await svc.db.get_input(r.json()["claim_id"])
    stored = inp.files[0].path
    assert stored.startswith(str(svc.storage.root)) and "passwd" not in stored


async def test_file_ids_cannot_traverse(client):
    r = await post(client, [("est.txt", EST, "text/plain")])
    cid = r.json()["claim_id"]
    for bad in ["..%2F..%2Fetc%2Fpasswd", "....", "x/../../y"]:
        res = await client.get(f"/api/claims/{cid}/files/{bad}")
        assert res.status_code == 404


async def test_corrupt_pdf_is_low_quality_not_crash(client):
    r = await post(client, [("devis.pdf", b"%PDF-1.4\n garbage garbage \x00\x01", "application/pdf")])
    assert r.status_code == 202
    assert r.json()["files"][0]["status"] == "low_quality"
    c = (await client.get(f"/api/claims/{r.json()['claim_id']}")).json()
    assert c["pipeline_state"] == "done" and c["decision"]["route"] != "automatic"


async def test_corrupt_png_is_low_quality(client):
    r = await post(client, [("photo.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png"),
                            ("est.txt", EST, "text/plain")])
    assert r.status_code == 202
    assert r.json()["files"][0]["status"] == "low_quality"


async def test_raster_is_reencoded_and_exif_stripped(client):
    jpg = png_bytes(exif=True)
    assert b"SecretCam" in jpg
    r = await post(client, [("car.jpg", jpg, "image/jpeg"), ("est.txt", EST, "text/plain")])
    img = r.json()["files"][0]
    served = (await client.get(img["url"])).content
    assert b"SecretCam" not in served and served.startswith(b"\xff\xd8\xff")


async def test_txt_with_nul_bytes_rejected(client):
    r = await post(client, [("est.txt", b"hello\x00world", "text/plain")])
    assert r.status_code == 415


async def test_rate_limit(tmp_path):
    app = create_app(make_settings(tmp_path, upload_rate_per_min=2))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            codes = [(await post(c, [("e.txt", EST, "text/plain")])).status_code for _ in range(3)]
    assert codes[-1] == 429


async def test_form_validation(client):
    r = await post(client, [("e.txt", EST, "text/plain")], {**FORM, "incident_date": "2999-01-01"})
    assert r.status_code == 422
    r = await post(client, [("e.txt", EST, "text/plain")], {**FORM, "incident_type": "spaceship"})
    assert r.status_code == 422


def pdf_bytes(pages: int = 1, password: str | None = None) -> bytes:
    from pypdf import PdfWriter

    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    if password:
        w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


async def test_encrypted_pdf_rejected(client, svc):
    r = await post(client, [("devis.pdf", pdf_bytes(password="secret"), "application/pdf")])
    assert r.status_code == 400 and "encrypted" in r.json()["details"][0]["message"].lower()
    assert list(svc.storage.root.iterdir()) == []  # nothing stored


async def test_pdf_over_20_pages_rejected(client):
    r = await post(client, [("devis.pdf", pdf_bytes(pages=21), "application/pdf")])
    assert r.status_code == 400 and "21 pages" in r.json()["details"][0]["message"]


async def test_pdf_with_20_pages_accepted(client):
    r = await post(client, [("devis.pdf", pdf_bytes(pages=20), "application/pdf")])
    assert r.status_code == 202


async def test_decompression_bomb_rejected(client):
    # 7000x7000 = 49 MP > 40 MP limit; a flat colour compresses to a few KB, so size limits do not catch it
    big = png_bytes(size=(7000, 7000))
    assert len(big) < 1_000_000
    r = await post(client, [("big.png", big, "image/png")])
    assert r.status_code == 400 and "too large" in r.json()["details"][0]["message"]
