"""LLM gateway (Strategy pattern): LiveLLM (LiteLLM -> Gemini/OpenAI) or MockLLM (test stub, not a model).

The gateway adds, for both strategies:
  - asyncio.Semaphore(LLM_CONCURRENCY)
  - disk cache keyed by SHA-256 of (role, models, prompt, file hashes)  [live only]
  - Pydantic validation of structured output, retry up to LLM_MAX_RETRIES, rejections kept
  - one LLMCallRecord per call (agent, provider, model, latency, tokens, cost) sent to a sink
Model names come only from settings (.env).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import re
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Generic, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import Settings
from ..domain import Rejection
from ..domain.vocab import fold

T = TypeVar("T", bound=BaseModel)
Role = Literal["vision", "doc", "text"]

current_claim: ContextVar[str | None] = ContextVar("current_claim", default=None)


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class LLMCallRecord(BaseModel):
    claim_id: str | None
    agent: str
    role: str
    provider: str
    model: str
    latency_ms: int
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    ok: bool = True
    cached: bool = False
    error: str | None = None
    ts: str


class JsonResult(BaseModel, Generic[T]):
    value: T | None = None
    rejections: list[Rejection] = []
    error: str | None = None
    model: str = ""
    mock: bool = False


class Completion(BaseModel):
    text: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


class LLMStrategy(Protocol):
    name: str

    async def complete(self, role: Role, system: str, user: str, *, schema: type[BaseModel] | None,
                       images: list[tuple[Path, str | None]] | None, pdf: Path | None,
                       mock_hint: str | None) -> Completion: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def error_code(error: str | None) -> str:
    """PipelineError code for a failed structured call: provider AND fallback down -> llm_unavailable;
    the model answered but never with valid output -> extraction_failed."""
    return "llm_unavailable" if (error or "").startswith("llm_unavailable") else "extraction_failed"


# ----------------------------------------------------------------------------------------- live
class LiveLLM:
    name = "live"

    def __init__(self, s: Settings):
        self.s = s
        import litellm  # imported lazily: tests in mock mode never need it

        litellm.drop_params = True  # e.g. temperature on a fallback model that rejects it
        litellm.suppress_debug_info = True
        self.litellm = litellm
        if s.gemini_api_key:
            import os

            os.environ.setdefault("GEMINI_API_KEY", s.gemini_api_key)
        if s.openai_api_key:
            import os

            os.environ.setdefault("OPENAI_API_KEY", s.openai_api_key)

    def _models(self, role: Role) -> tuple[str, str]:
        s = self.s
        return {"vision": (s.vision_model, s.vision_fallback), "doc": (s.doc_model, s.doc_fallback),
                "text": (s.text_model, s.text_fallback)}[role]

    async def complete(self, role, system, user, *, schema, images, pdf, mock_hint) -> Completion:
        model, fallback = self._models(role)
        if not model:
            raise RuntimeError(f"No model configured for role '{role}' (set it in .env)")
        content: list[dict[str, Any]] = []
        for path, label in images or []:
            if label:
                content.append({"type": "text", "text": label})
            b64 = base64.b64encode(Path(path).read_bytes()).decode()
            mime = "image/png" if str(path).endswith(".png") else "image/jpeg"
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
        if pdf:
            b64 = base64.b64encode(Path(pdf).read_bytes()).decode()
            content.append({"type": "file", "file": {"file_data": f"data:application/pdf;base64,{b64}"}})
        content.append({"type": "text", "text": user})
        kwargs: dict[str, Any] = dict(
            model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            timeout=self.s.llm_timeout_s, num_retries=self.s.llm_max_retries,
        )
        effort = self.s.text_reasoning if role == "text" else self.s.vision_reasoning
        if effort:
            kwargs["reasoning_effort"] = effort
        if effort in ("", "none") and not model.startswith("gemini/gemini-3"):
            # temperature 0 only where the provider honours it: OpenAI reasoning models accept it only with
            # reasoning off, and Gemini 3.x rejects temperature entirely (verified 2026-12-09)
            kwargs["temperature"] = 0
        if fallback:
            kwargs["fallbacks"] = [fallback]
        if schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": False},
            }
        resp = await self.litellm.acompletion(**kwargs)
        usage = getattr(resp, "usage", None)
        try:
            cost = float(self.litellm.completion_cost(completion_response=resp) or 0.0)
        except Exception:  # unknown model price
            cost = 0.0
        return Completion(text=resp.choices[0].message.content or "", model=getattr(resp, "model", model) or model,
                          tokens_in=getattr(usage, "prompt_tokens", 0) or 0,
                          tokens_out=getattr(usage, "completion_tokens", 0) or 0, cost_usd=cost)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        resp = await self.litellm.aembedding(model=self.s.embed_model, input=texts, timeout=self.s.llm_timeout_s)
        return [d["embedding"] for d in resp.data]


# ----------------------------------------------------------------------------------------- mock
_NO_DAMAGE = ("sans dommage", "aucun dommage", "intact", "no damage", "no visible damage", "undamaged")
_SEVERE = ("severe", "major", "important", "grave", "majeur")
_MINOR = ("minor", "scratch", "rayure", "leger", "light")


class MockLLM:
    """Deterministic stub for pytest/CI. NOT a model: it reads hints the agents pass in."""

    name = "mock"

    async def complete(self, role, system, user, *, schema, images, pdf, mock_hint) -> Completion:
        if role == "vision":
            text = json.dumps(self._vision(mock_hint or ""))
        elif role == "doc":
            text = json.dumps(self._doc(mock_hint or user))
        else:
            text = mock_hint if mock_hint is not None else "OK"
        return Completion(text=text, model="mock")

    @staticmethod
    def _vision(hint: str) -> dict:
        h = fold(hint)
        if any(k in h for k in ("devis", "estimate", "invoice", "facture")):
            return {"is_document": True, "is_vehicle": False, "damage": False, "zone": "none", "severity": "none",
                    "confidence": 0.9}
        if not h:
            return {"is_vehicle": True, "damage": True, "zone": "unknown", "severity": "moderate", "confidence": 0.5}
        if any(k in h for k in ("cuisine", "kitchen", "maison", "house", "chat", "cat ")):
            return {"is_vehicle": False, "damage": False, "zone": "none", "severity": "none", "confidence": 0.9}
        # the zone named first in the hint (title, description, then visible labels such as "AVANT / ARRIERE")
        found = [(h.find(cand), z) for cand, z in (("portiere avant gauche", "front left door"),
                                                   ("pare-chocs", "front bumper"), ("arriere", "rear"),
                                                   ("aile", "front left wing")) if cand in h]
        zone = min(found)[1] if found else "unknown"
        if any(k in h for k in _NO_DAMAGE):
            return {"is_vehicle": True, "damage": False, "zone": zone, "severity": "none", "confidence": 0.86}
        sev = "severe" if any(k in h for k in _SEVERE) else "minor" if any(k in h for k in _MINOR) else "moderate"
        return {"is_vehicle": True, "damage": True, "zone": zone, "severity": sev, "confidence": 0.9}

    @staticmethod
    def _doc(text: str) -> dict:
        amt = re.search(r"(\d[\d .,]*)\s*(?:eur|€)", text, re.I)
        date = re.search(r"(\d{4}-\d{2}-\d{2})", text)
        return {"amount_eur": float(amt.group(1).replace(" ", "").replace(",", ".")) if amt else None,
                "estimate_date": date.group(1) if date else None, "reference": None, "zone": None,
                "is_repair_estimate": bool(amt)}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * 256
            for w in re.findall(r"[a-z]{3,}", fold(t)):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


# ----------------------------------------------------------------------------------------- gateway
Sink = Callable[[LLMCallRecord], Awaitable[None]]


class LLMGateway:
    def __init__(self, s: Settings, strategy: LLMStrategy | None = None, sink: Sink | None = None):
        self.s = s
        self.strategy: LLMStrategy = strategy or (LiveLLM(s) if s.llm_mode == "live" else MockLLM())
        self.mock = self.strategy.name == "mock"
        self.sink = sink
        self._sem = asyncio.Semaphore(max(1, s.llm_concurrency))
        self._pace = asyncio.Lock()
        self._next_start = 0.0
        self.cache_dir = Path(s.llm_cache_dir)
        self._embed_cache: dict[str, list[float]] = {}

    # -- helpers
    def _model_name(self, role: Role) -> str:
        if self.mock:
            return "mock"
        return {"vision": self.s.vision_model, "doc": self.s.doc_model, "text": self.s.text_model}[role]

    def _cache_get(self, key: str) -> Completion | None:
        if self.mock:
            return None
        p = self.cache_dir / f"{key}.json"
        if p.exists():
            try:
                return Completion.model_validate_json(p.read_text())
            except ValueError:
                return None
        return None

    def _cache_put(self, key: str, c: Completion) -> None:
        if self.mock:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(c.model_dump_json())

    async def _wait_turn(self) -> None:
        """LLM_MIN_INTERVAL_S > 0: start generation calls at most once per interval (e.g. 4.5 s keeps a 15
        requests/minute free-tier quota). Cached answers and mock calls are never delayed."""
        gap = self.s.llm_min_interval_s
        if gap <= 0 or self.mock:
            return
        async with self._pace:
            wait = self._next_start - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_start = time.monotonic() + gap

    async def _record(self, rec: LLMCallRecord) -> None:
        if self.sink:
            try:
                await self.sink(rec)
            except Exception:  # metrics must never break the pipeline
                pass

    async def _call(self, agent: str, role: Role, system: str, user: str, *, schema=None, images=None, pdf=None,
                    mock_hint=None, file_hashes: list[str] | None = None, attempt: int = 0) -> Completion:
        model = self._model_name(role)
        key = hashlib.sha256(json.dumps(
            [role, model, self.s.vision_fallback if role == "vision" else "", system, user,
             schema.__name__ if schema else None, file_hashes or [], [str(lbl) for _, lbl in images or []], attempt],
            sort_keys=True).encode()).hexdigest()
        cached = self._cache_get(key)
        t0 = time.perf_counter()
        if cached:
            await self._record(LLMCallRecord(claim_id=current_claim.get(), agent=agent, role=role,
                                             provider=cached.model.split("/")[0], model=cached.model, latency_ms=0,
                                             cached=True, ts=now_iso()))
            return cached
        async with self._sem:
            await self._wait_turn()
            try:
                c = await self.strategy.complete(role, system, user, schema=schema, images=images, pdf=pdf,
                                                 mock_hint=mock_hint)
            except Exception as e:
                await self._record(LLMCallRecord(
                    claim_id=current_claim.get(), agent=agent, role=role, provider=model.split("/")[0], model=model,
                    latency_ms=int((time.perf_counter() - t0) * 1000), ok=False, error=str(e)[:300], ts=now_iso()))
                raise
        self._cache_put(key, c)
        await self._record(LLMCallRecord(
            claim_id=current_claim.get(), agent=agent, role=role, provider=(c.model.split("/")[0] if "/" in c.model
                                                                            else model.split("/")[0]),
            model=c.model, latency_ms=int((time.perf_counter() - t0) * 1000), tokens_in=c.tokens_in,
            tokens_out=c.tokens_out, cost_usd=c.cost_usd, ts=now_iso()))
        return c

    # -- public API
    async def json_call(self, agent: str, role: Role, schema: type[T], system: str, user: str, *,
                        stage: str, images: list[tuple[Path, str | None]] | None = None, pdf: Path | None = None,
                        mock_hint: str | None = None, file_hashes: list[str] | None = None) -> JsonResult[T]:
        """Structured output validated by Pydantic. Retries up to LLM_MAX_RETRIES on invalid output."""
        rejections: list[Rejection] = []
        last_err = None
        model = ""
        for attempt in range(1 + self.s.llm_max_retries):
            try:
                c = await self._call(agent, role, system, user, schema=schema, images=images, pdf=pdf,
                                     mock_hint=mock_hint, file_hashes=file_hashes, attempt=attempt)
            except Exception as e:  # provider + fallback both down
                return JsonResult(rejections=rejections, error=f"llm_unavailable: {str(e)[:200]}", mock=self.mock)
            model = c.model
            try:
                raw = c.text.strip()
                raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
                return JsonResult(value=schema.model_validate_json(raw), rejections=rejections, model=model,
                                  mock=self.mock)
            except (ValidationError, ValueError) as e:
                last_err = str(e)[:500]
                rejections.append(Rejection(stage=stage, attempt=attempt + 1, output=c.text[:2000],
                                            errors=[last_err], ts=now_iso()))
        return JsonResult(rejections=rejections, error=f"invalid_output: {last_err}", model=model, mock=self.mock)

    async def text(self, agent: str, system: str, user: str, *, mock_hint: str | None = None,
                   attempt: int = 0) -> str:
        c = await self._call(agent, "text", system, user, mock_hint=mock_hint, attempt=attempt)
        return c.text

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embeddings cached in memory by text hash (no vector DB)."""
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        missing = [t for t, k in zip(texts, keys) if k not in self._embed_cache]
        if missing:
            t0 = time.perf_counter()
            model = "mock" if self.mock else self.s.embed_model
            try:
                vecs = await self.strategy.embed(missing)
            except Exception as e:  # recorded, then the caller falls back to BM25 only
                await self._record(LLMCallRecord(
                    claim_id=current_claim.get(), agent="rag", role="embed", provider=model.split("/")[0],
                    model=model, latency_ms=int((time.perf_counter() - t0) * 1000), ok=False, error=str(e)[:300],
                    ts=now_iso()))
                raise
            for t, v in zip(missing, vecs):
                self._embed_cache[hashlib.sha256(t.encode()).hexdigest()] = v
            await self._record(LLMCallRecord(
                claim_id=current_claim.get(), agent="rag", role="embed",
                provider="mock" if self.mock else self.s.embed_model.split("/")[0],
                model="mock" if self.mock else self.s.embed_model,
                latency_ms=int((time.perf_counter() - t0) * 1000), ts=now_iso()))
        return [self._embed_cache[k] for k in keys]
