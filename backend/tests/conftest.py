from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.config import REPO_ROOT, Settings
from app.main import create_app
from app.orchestrator import Services, run_pipeline
from app.routers.samples import start_sample

DATA = REPO_ROOT / "database"


def make_settings(tmp: Path, **kw) -> Settings:
    base = dict(llm_mode="mock", database_url=f"sqlite+aiosqlite:///{tmp / 'test.db'}", upload_dir=str(tmp / "up"),
                llm_cache_dir=str(tmp / "cache"), data_dir=str(DATA), upload_rate_per_min=1000,
                web_origin="http://localhost:3000")
    base.update(kw)
    return Settings(_env_file=None, **base)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
async def app_ctx(settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.sse_heartbeat_s = 0.2
        yield app


@pytest.fixture
async def client(app_ctx):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_ctx), base_url="http://test") as c:
        yield c


@pytest.fixture
def svc(app_ctx) -> Services:
    return app_ctx.state.svc


async def run_sample(svc: Services, sample_id: str):
    res = await start_sample(svc, sample_id)
    return await run_pipeline(svc, res.claim_id)


@pytest.fixture
def run_case(svc):
    async def _run(sample_id: str):
        return await run_sample(svc, sample_id)
    return _run
