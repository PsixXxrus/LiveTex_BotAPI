import asyncio
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager
from hmac import compare_digest
from time import monotonic
from typing import Annotated
from weakref import WeakValueDictionary

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .client import LiveTex
from .config import Settings
from .events import WebhookEvent
from .handlers import greeting, handle

log = logging.getLogger("uvicorn.error")


class RecentEvents:
    """Кэш успешных событий в одном процессе. Не блокирует другие ID."""

    def __init__(self) -> None:
        self.done: OrderedDict[str, float] = OrderedDict()
        self.locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def lock_for(self, key: str) -> asyncio.Lock:
        return self.locks.setdefault(key, asyncio.Lock())

    def seen(self, key: str) -> bool:
        now = monotonic()
        while self.done and next(iter(self.done.values())) <= now:
            self.done.popitem(last=False)
        return key in self.done

    def remember(self, key: str) -> None:
        self.done[key] = monotonic() + 600
        if len(self.done) > 10_000:
            self.done.popitem(last=False)


def simulate(request: httpx.Request) -> httpx.Response:
    action = request.url.path.rsplit("/", 1)[-1]
    log.info("DRY RUN | LiveTex %s %s", request.method, action)
    return httpx.Response(200, json=[] if request.method == "GET" else {})


def create_app(settings: Settings | None = None, *,
               transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    config = settings or Settings()
    secret = config.webhook_secret.get_secret_value().encode()
    if config.dry_run:
        transport = httpx.MockTransport(simulate)
    elif not secret:
        log.warning("Webhook без проверки секрета. Ограничьте доступ на прокси.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            base_url=config.base_url, timeout=4.0, transport=transport,
            follow_redirects=False, trust_env=False,
        ) as http:
            token = "demo" if config.dry_run else config.token.get_secret_value()
            app.state.api = LiveTex(http, token)
            app.state.recent = RecentEvents()
            yield

    app = FastAPI(title="LiveTex Bot", lifespan=lifespan)

    async def verify(x_webhook_secret: Annotated[str, Header()] = "") -> None:
        if secret and not compare_digest(secret, x_webhook_secret.encode()):
            raise HTTPException(403, "Invalid webhook secret")

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # Не возвращаем персональные данные из входного события.
        return JSONResponse({"detail": "Invalid webhook data"}, status_code=422)

    @app.get("/health")
    async def health():
        return {"ok": True, "dry_run": config.dry_run}

    @app.get("/webhook", dependencies=[Depends(verify)])
    async def get_settings(channelId: Annotated[str, Query(min_length=1)]):
        return greeting(channelId)

    @app.post("/webhook", dependencies=[Depends(verify)])
    async def webhook(event: WebhookEvent, request: Request):
        recent: RecentEvents = request.app.state.recent
        try:
            # В бюджет входит ожидание обработки параллельного дубликата.
            async with asyncio.timeout(6):
                async with recent.lock_for(event.id):
                    if not recent.seen(event.id):
                        await handle(event, request.app.state.api, config)
                        recent.remember(event.id)
        except (TimeoutError, httpx.TimeoutException):
            log.warning("Истёк таймаут обработки webhook")
            raise HTTPException(504, "LiveTex timeout") from None
        except httpx.HTTPError as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            log.warning("Ошибка LiveTex %s, HTTP %s", type(error).__name__, status)
            raise HTTPException(502, "LiveTex request failed") from None
        return {}

    return app
