"""Upload validation: allowlist, extension AND magic bytes, SVG sanitising + CairoSVG -> PNG, raster
re-encoding (strips EXIF/GPS and polyglot payloads), PDF checks.

Security failures raise UploadRejected (the whole request is refused, nothing stored).
Quality failures return status="low_quality" (accepted; the pipeline degrades gracefully).
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

from defusedxml import ElementTree as DET
from defusedxml.common import DefusedXmlException
from PIL import Image

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard
MAX_SIDE = 4096
MIN_SIDE = 32
MAX_PDF_PAGES = 20

ALLOWED = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".svg": "image",
           ".pdf": "document", ".txt": "document"}


class UploadRejected(Exception):
    def __init__(self, code: str, message: str, status: int = 400, file: str | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.file = code, message, status, file


@dataclass
class ValidatedFile:
    kind: str
    ext: str  # original extension
    out_ext: str  # stored extension (.png for SVG, re-encoded rasters)
    content_type: str
    data: bytes  # bytes to store and serve (never the raw SVG)
    sha256: str  # of the original upload
    status: str = "ok"
    message: str | None = None
    mock_hint: str | None = None


def safe_ext(filename: str) -> str:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""


def escape_name(filename: str) -> str:
    """Display-only copy of the user's filename: basename, no control chars, bounded."""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^\w.\- ()]", "_", name)[:120]
    return name or "file"


def check_magic(ext: str, data: bytes) -> bool:
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext == ".pdf":
        return data.lstrip()[:5] == b"%PDF-"
    if ext == ".svg":
        head = data.lstrip()[:512].lower()
        return head.startswith(b"<?xml") or head.startswith(b"<svg") or head.startswith(b"<!--")
    if ext == ".txt":
        if b"\x00" in data:
            return False
        try:
            data.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


# ------------------------------------------------------------------ SVG
_EXT_URL = re.compile(r"url\(\s*['\"]?\s*(?!#)", re.I)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def sanitize_svg(data: bytes, name: str) -> tuple[object, str]:
    """Returns (root element, hint text). Raises UploadRejected on anything dangerous."""
    low = data.lower()
    if b"<!entity" in low or b"<!doctype" in low:
        raise UploadRejected("invalid_input", "SVG with DTD/entities is not allowed.", 400, name)
    try:
        root = DET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (DefusedXmlException, DET.ParseError, ValueError) as e:
        raise UploadRejected("invalid_input", f"SVG could not be parsed safely ({type(e).__name__}).", 400,
                             name) from e
    if _local(root.tag) != "svg":
        raise UploadRejected("invalid_input", "File is not an SVG image (root element is not <svg>).", 415, name)
    hint = []
    for el in root.iter():
        tag = _local(el.tag).lower()
        if tag in ("script", "foreignobject", "iframe", "embed", "object"):
            raise UploadRejected("invalid_input", f"SVG contains a forbidden <{tag}> element.", 400, name)
        if tag == "style" and (el.text and (_EXT_URL.search(el.text) or "@import" in el.text.lower())):
            raise UploadRejected("invalid_input", "SVG style references an external resource.", 400, name)
        for k, v in el.attrib.items():
            lk = _local(k).lower()
            if lk.startswith("on"):
                raise UploadRejected("invalid_input", f"SVG contains an event handler attribute ({lk}).", 400, name)
            if lk == "href" and not v.strip().startswith("#"):
                raise UploadRejected("invalid_input", "SVG links to an external resource.", 400, name)
            if lk == "style" and _EXT_URL.search(v):
                raise UploadRejected("invalid_input", "SVG style references an external resource.", 400, name)
        if tag in ("title", "desc", "text") and el.text:
            hint.append(el.text.strip())
    return root, " | ".join(hint)[:1000]


def _num(v: str | None) -> float | None:
    if not v:
        return None
    m = re.match(r"\s*([\d.]+)", v)
    return float(m.group(1)) if m else None


def svg_to_png(data: bytes, root, name: str) -> bytes:
    import cairosvg

    w, h = _num(root.get("width")), _num(root.get("height"))
    if not (w and h) and root.get("viewBox"):
        parts = re.split(r"[\s,]+", root.get("viewBox").strip())
        if len(parts) == 4:
            w, h = float(parts[2]), float(parts[3])
    w, h = w or 1024, h or 768
    scale = min(1.0, MAX_SIDE / max(w, h))
    try:
        return cairosvg.svg2png(bytestring=data, unsafe=False, output_width=max(1, int(w * scale)),
                                output_height=max(1, int(h * scale)))
    except Exception as e:
        raise UploadRejected("invalid_input", f"SVG could not be rendered ({type(e).__name__}).", 400, name) from e


# ------------------------------------------------------------------ main entry
def validate_file(filename: str, data: bytes) -> ValidatedFile:
    name = escape_name(filename)
    ext = safe_ext(filename)
    if ext not in ALLOWED:
        raise UploadRejected("invalid_input", f"File type '{ext or 'none'}' is not allowed. "
                                              f"Allowed: PNG, JPG, WEBP, SVG, PDF, TXT.", 415, name)
    if not data:
        raise UploadRejected("invalid_input", "File is empty.", 400, name)
    if not check_magic(ext, data):
        raise UploadRejected("invalid_input", f"File content does not match its extension {ext}.", 415, name)
    sha = hashlib.sha256(data).hexdigest()
    kind = ALLOWED[ext]

    if ext == ".svg":
        root, hint = sanitize_svg(data, name)
        png = svg_to_png(data, root, name)
        return ValidatedFile(kind, ext, ".png", "image/png", png, sha, mock_hint=hint)

    if kind == "image":
        try:
            with Image.open(io.BytesIO(data)) as im:
                # Pillow only raises above 2x MAX_IMAGE_PIXELS (it merely warns between 1x and 2x): check it here
                if im.size[0] * im.size[1] > Image.MAX_IMAGE_PIXELS:
                    raise Image.DecompressionBombError(f"{im.size[0]}x{im.size[1]} pixels")
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                im.load()
                if min(im.size) < MIN_SIDE:
                    return ValidatedFile(kind, ext, ext, "application/octet-stream", b"", sha, "low_quality",
                                         f"Image is too small ({im.size[0]}x{im.size[1]}).")
                im.thumbnail((MAX_SIDE, MAX_SIDE))
                buf = io.BytesIO()
                if ext in (".jpg", ".jpeg"):
                    im.convert("RGB").save(buf, "JPEG", quality=90)  # no exif= -> metadata dropped
                    return ValidatedFile(kind, ext, ".jpg", "image/jpeg", buf.getvalue(), sha)
                im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(buf, "PNG")
                return ValidatedFile(kind, ext, ".png", "image/png", buf.getvalue(), sha)
        except Image.DecompressionBombError as e:
            raise UploadRejected("invalid_input", "Image dimensions are too large.", 400, name) from e
        except Exception as e:
            return ValidatedFile(kind, ext, ext, "application/octet-stream", b"", sha, "low_quality",
                                 f"Image could not be decoded ({type(e).__name__}).")

    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            encrypted = reader.is_encrypted
            pages = 0 if encrypted else len(reader.pages)
        except Exception as e:
            return ValidatedFile(kind, ext, ".pdf", "application/pdf", data, sha, "low_quality",
                                 f"PDF could not be read ({type(e).__name__}).")
        if encrypted:
            raise UploadRejected("invalid_input", "Encrypted PDFs are not accepted.", 400, name)
        if pages > MAX_PDF_PAGES:
            raise UploadRejected("invalid_input", f"PDF has {pages} pages (max {MAX_PDF_PAGES}).", 400, name)
        if pages == 0:
            return ValidatedFile(kind, ext, ".pdf", "application/pdf", data, sha, "low_quality", "PDF has no pages.")
        return ValidatedFile(kind, ext, ".pdf", "application/pdf", data, sha)

    # .txt (UTF-8 already checked)
    return ValidatedFile(kind, ext, ".txt", "text/plain; charset=utf-8", data, sha)
