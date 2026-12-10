"""Run samples through the real app (lifespan + DB) from a script."""

from __future__ import annotations

import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.orchestrator import run_pipeline  # noqa: E402
from app.routers.samples import start_sample  # noqa: E402


@asynccontextmanager
async def app_services(**overrides):
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-"))
    base = dict(database_url=f"sqlite+aiosqlite:///{tmp / 'run.db'}", upload_dir=str(tmp / "up"))
    base.update(overrides)
    s = Settings(**base)
    app = create_app(s)
    async with app.router.lifespan_context(app):
        yield app.state.svc


async def run(svc, sample_id: str):
    res = await start_sample(svc, sample_id)
    return await run_pipeline(svc, res.claim_id)
