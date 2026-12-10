"""FastAPI app factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import Settings, get_settings
from .domain import ApiError
from .infra.db import Database
from .infra.events import EventBus
from .infra.llm_gateway import LLMGateway, LLMStrategy
from .infra.storage import Storage
from .orchestrator import Services
from .reasoning.rag import ContractIndex
from .routers import claims, events, metrics, review, samples, uploads


class BodyLimit:
    """Reject request bodies above a limit while reading them (Content-Length is not trusted).

    POST bodies are read here up to the limit and replayed to the app; a body over the limit gets a 413
    before any parsing or storage happens.
    """

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        declared = dict(scope.get("headers") or []).get(b"content-length")
        too_large = declared is not None and declared.isdigit() and int(declared) > self.max_bytes
        chunks: list[bytes] = []
        seen = 0
        while not too_large:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            chunks.append(msg.get("body", b""))
            seen += len(chunks[-1])
            too_large = seen > self.max_bytes
            if not msg.get("more_body"):
                break
        if too_large:
            body = ApiError(code="file_too_large", message="Request body is too large.").model_dump_json().encode()
            await send({"type": "http.response.start", "status": 413,
                        "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": body})
            return
        data, sent = b"".join(chunks), False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def create_app(settings: Settings | None = None, strategy: LLMStrategy | None = None) -> FastAPI:
    s = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(s.database_url)
        await db.init()
        llm = LLMGateway(s, strategy=strategy, sink=db.add_llm_call)
        contract = ContractIndex(s.contract_path)
        app.state.svc = Services(settings=s, db=db, bus=EventBus(db), llm=llm, contract=contract,
                                 storage=Storage(s.upload_dir))
        await contract.warm(llm)  # clause embeddings computed once, before the first claim
        yield
        await db.close()

    app = FastAPI(title="VeriClaim API", version=metrics.VERSION, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[s.web_origin], allow_methods=["GET", "POST"],
                       allow_headers=["*"], expose_headers=["Content-Disposition"])

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        msg = "; ".join(f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors())[:500]
        return JSONResponse(status_code=422, content=ApiError(code="validation_error", message=msg).model_dump())

    for r in (uploads, claims, events, review, samples, metrics):
        app.include_router(r.router)
    # body limit: total upload limit + 1 MB of multipart overhead
    app.add_middleware(BodyLimit, max_bytes=(s.max_total_mb + 1) * 1024 * 1024)
    return app


app = create_app()
