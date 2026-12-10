"""File storage: uploads/<claim_id>/<file_id><ext>. The user's filename is never used on disk."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

SAFE_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
SAFE_EXT = re.compile(r"^\.[a-z0-9]{1,5}$")


class Storage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, claim_id: str, file_id: str, ext: str) -> Path:
        if not (SAFE_ID.match(claim_id) and SAFE_ID.match(file_id) and SAFE_EXT.match(ext)):
            raise ValueError("unsafe storage id")
        p = (self.root / claim_id / f"{file_id}{ext}").resolve()
        if self.root not in p.parents:
            raise ValueError("path escapes upload root")
        return p

    def save(self, claim_id: str, file_id: str, ext: str, data: bytes) -> Path:
        p = self.path_for(claim_id, file_id, ext)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def reset(self) -> None:
        for child in self.root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
