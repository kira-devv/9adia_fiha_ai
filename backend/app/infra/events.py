"""SSE pub/sub backed by the DB: every event is stored first, so late clients replay history, then get
live events. One asyncio.Condition per claim wakes subscribers (single API process)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import AsyncIterator

from pydantic import BaseModel

from ..domain import StoredEvent
from .db import Database

HEARTBEAT_S = 15.0


class EventBus:
    def __init__(self, db: Database):
        self.db = db
        self._conds: dict[str, asyncio.Condition] = defaultdict(asyncio.Condition)

    async def publish(self, claim_id: str, type_: str, payload: BaseModel | dict) -> StoredEvent:
        data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        ev = await self.db.add_event(claim_id, type_, data)
        cond = self._conds[claim_id]
        async with cond:
            cond.notify_all()
        return ev

    async def subscribe(self, claim_id: str, last_id: int = 0,
                        heartbeat_s: float = HEARTBEAT_S) -> AsyncIterator[StoredEvent | None]:
        """Yields stored events (replay, then live). Yields None as a heartbeat tick. Ends after `done`."""
        cond = self._conds[claim_id]
        while True:
            timed_out = False
            # fetch under the lock: publish() stores first, then needs the lock to notify, so an event stored
            # after this fetch always wakes the wait below (no lost wake-ups)
            async with cond:
                evs = await self.db.get_events(claim_id, after=last_id)
                if not evs:
                    try:
                        await asyncio.wait_for(cond.wait(), timeout=heartbeat_s)
                    except asyncio.TimeoutError:
                        timed_out = True
            for ev in evs:
                last_id = ev.seq
                yield ev
                if ev.type == "done":
                    return
            if timed_out:
                yield None
