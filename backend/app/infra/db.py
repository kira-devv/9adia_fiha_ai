"""Persistence: SQLAlchemy async Core. SQLite by default; Postgres works by changing DATABASE_URL only."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ..domain import ClaimDetail, ClaimInput, StoredEvent, StoredFile
from .llm_gateway import LLMCallRecord

meta = MetaData()

claims = Table(
    "claims", meta,
    Column("claim_id", String(64), primary_key=True),
    Column("created_at", String(32), index=True),
    Column("source", String(16)),
    Column("sample_id", String(32), nullable=True),
    Column("policy_id", String(64), index=True),
    Column("pipeline_state", String(16)),
    Column("status", String(32)),
    Column("route", String(32), nullable=True),
    Column("detail_json", Text),
    Column("input_json", Text),
)
events = Table(
    "events", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", String(64), index=True),
    Column("seq", Integer),
    Column("type", String(16)),
    Column("data_json", Text),
    UniqueConstraint("claim_id", "seq"),
)
llm_calls = Table(
    "llm_calls", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", String(64), nullable=True, index=True),
    Column("agent", String(32)), Column("role", String(16)), Column("provider", String(32)),
    Column("model", String(128)), Column("latency_ms", Integer), Column("tokens_in", Integer),
    Column("tokens_out", Integer), Column("cost_usd", Float), Column("ok", Boolean), Column("cached", Boolean),
    Column("error", Text, nullable=True), Column("ts", String(32)),
)


class Database:
    def __init__(self, url: str):
        if url.startswith("sqlite"):
            path = url.split("///", 1)[-1]
            if path and path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.engine: AsyncEngine = create_async_engine(url, future=True)
        self._seq_lock = asyncio.Lock()

    async def init(self) -> None:
        async with self.engine.begin() as c:
            await c.run_sync(meta.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    # ---- claims
    async def insert_claim(self, detail: ClaimDetail, inp: ClaimInput) -> None:
        async with self.engine.begin() as c:
            await c.execute(insert(claims).values(
                claim_id=detail.claim_id, created_at=detail.created_at, source=detail.source,
                sample_id=detail.sample_id, policy_id=detail.form.policy_id, pipeline_state=detail.pipeline_state,
                status=detail.status, route=None, detail_json=detail.model_dump_json(),
                input_json=inp.model_dump_json()))

    async def save_claim(self, detail: ClaimDetail) -> None:
        async with self.engine.begin() as c:
            await c.execute(update(claims).where(claims.c.claim_id == detail.claim_id).values(
                pipeline_state=detail.pipeline_state, status=detail.status,
                route=detail.decision.route if detail.decision else None, detail_json=detail.model_dump_json()))

    async def get_claim(self, claim_id: str) -> ClaimDetail | None:
        async with self.engine.connect() as c:
            row = (await c.execute(select(claims.c.detail_json).where(claims.c.claim_id == claim_id))).first()
        return ClaimDetail.model_validate_json(row[0]) if row else None

    async def get_input(self, claim_id: str) -> ClaimInput | None:
        async with self.engine.connect() as c:
            row = (await c.execute(select(claims.c.input_json).where(claims.c.claim_id == claim_id))).first()
        return ClaimInput.model_validate_json(row[0]) if row else None

    async def list_claims(self, route: list[str] | None = None, status: list[str] | None = None,
                          source: str | None = None, limit: int = 200) -> list[ClaimDetail]:
        q = select(claims.c.detail_json).order_by(claims.c.created_at.desc()).limit(limit)
        if route:
            q = q.where(claims.c.route.in_(route))
        if status:
            q = q.where(claims.c.status.in_(status))
        if source:
            q = q.where(claims.c.source == source)
        async with self.engine.connect() as c:
            rows = (await c.execute(q)).all()
        return [ClaimDetail.model_validate_json(r[0]) for r in rows]

    async def prior_claims(self, policy_id: str, exclude_claim_id: str, since_iso: str) -> list[str]:
        """Other *uploaded* claims on the same policy since a date. Sample/demo reruns never count as history."""
        q = (select(claims.c.claim_id).where(claims.c.policy_id == policy_id)
             .where(claims.c.claim_id != exclude_claim_id).where(claims.c.source == "upload")
             .where(claims.c.created_at >= since_iso))
        async with self.engine.connect() as c:
            return [r[0] for r in (await c.execute(q)).all()]

    async def reset(self) -> int:
        async with self.engine.begin() as c:
            n = (await c.execute(select(func.count()).select_from(claims))).scalar_one()
            await c.execute(delete(events))
            await c.execute(delete(claims))
            await c.execute(delete(llm_calls))
        return int(n)

    # ---- events
    async def add_event(self, claim_id: str, type_: str, data: dict[str, Any]) -> StoredEvent:
        async with self._seq_lock:
            async with self.engine.begin() as c:
                seq = (await c.execute(select(func.coalesce(func.max(events.c.seq), 0))
                                       .where(events.c.claim_id == claim_id))).scalar_one() + 1
                await c.execute(insert(events).values(claim_id=claim_id, seq=seq, type=type_,
                                                      data_json=json.dumps(data, ensure_ascii=False)))
        return StoredEvent(seq=seq, type=type_, data=data)

    async def get_events(self, claim_id: str, after: int = 0) -> list[StoredEvent]:
        q = (select(events.c.seq, events.c.type, events.c.data_json).where(events.c.claim_id == claim_id)
             .where(events.c.seq > after).order_by(events.c.seq))
        async with self.engine.connect() as c:
            rows = (await c.execute(q)).all()
        return [StoredEvent(seq=r[0], type=r[1], data=json.loads(r[2])) for r in rows]

    # ---- llm metrics
    async def add_llm_call(self, rec: LLMCallRecord) -> None:
        async with self.engine.begin() as c:
            await c.execute(insert(llm_calls).values(**rec.model_dump()))

    async def llm_calls_all(self) -> list[LLMCallRecord]:
        async with self.engine.connect() as c:
            rows = (await c.execute(select(llm_calls))).mappings().all()
        return [LLMCallRecord(**{k: v for k, v in r.items() if k != "id"}) for r in rows]

    async def claim_cost(self, claim_id: str) -> tuple[float, int]:
        q = select(func.coalesce(func.sum(llm_calls.c.cost_usd), 0.0), func.count()).where(
            llm_calls.c.claim_id == claim_id)
        async with self.engine.connect() as c:
            cost, n = (await c.execute(q)).one()
        return float(cost), int(n)


def file_from_json(s: str) -> StoredFile:
    return StoredFile.model_validate_json(s)
