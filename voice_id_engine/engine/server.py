"""HTTP API: audio in, embedding out. Nothing is stored or logged."""

import asyncio
import hmac
import logging

from aiohttp import web
from aiohttp.typedefs import Handler

from . import __version__
from .audio import SAMPLE_RATE, SAMPLE_WIDTH, pcm_to_float, voiced
from .model import Embedder

_LOGGER = logging.getLogger(__name__)

MAX_SECONDS = 60
MAX_BODY = SAMPLE_RATE * SAMPLE_WIDTH * MAX_SECONDS
# Less speech than this gives an embedding that means nothing.
MIN_VOICED_SECONDS = 0.4

EMBEDDER: web.AppKey[Embedder] = web.AppKey("embedder")
API_KEY: web.AppKey[str] = web.AppKey("api_key")
SLOTS: web.AppKey[asyncio.Semaphore] = web.AppKey("slots")


def _authorized(request: web.Request) -> bool:
    key = request.app.get(API_KEY)
    if key is None:
        return True
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(
        token.encode(), key.encode()
    )


@web.middleware
async def _auth(request: web.Request, handler: Handler) -> web.StreamResponse:
    if request.path != "/health" and not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    return await handler(request)


async def _health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


async def _info(request: web.Request) -> web.Response:
    embedder = request.app[EMBEDDER]
    return web.json_response(
        {
            "version": __version__,
            "model": embedder.model_id,
            "dimension": embedder.dimension,
            "sample_rate": SAMPLE_RATE,
        }
    )


async def _embed(request: web.Request) -> web.Response:
    body = await request.read()
    if len(body) < SAMPLE_WIDTH or len(body) % SAMPLE_WIDTH:
        return web.json_response(
            {"error": "expected 16 bit mono PCM at 16 kHz"}, status=400
        )
    embedder = request.app[EMBEDDER]
    samples = pcm_to_float(body)
    async with request.app[SLOTS]:
        speech = await asyncio.to_thread(voiced, samples)
        embedding = None
        if len(speech) >= MIN_VOICED_SECONDS * SAMPLE_RATE:
            embedding = await asyncio.to_thread(embedder.embed, speech)
    return web.json_response(
        {
            "model": embedder.model_id,
            "embedding": embedding,
            "duration": round(len(samples) / SAMPLE_RATE, 3),
            "voiced": round(len(speech) / SAMPLE_RATE, 3),
        }
    )


def create_app(
    embedder: Embedder, api_key: str | None, workers: int = 1
) -> web.Application:
    """Build the web application."""
    app = web.Application(middlewares=[_auth], client_max_size=MAX_BODY)
    app[EMBEDDER] = embedder
    if api_key is not None:
        app[API_KEY] = api_key
    app[SLOTS] = asyncio.Semaphore(workers)
    app.router.add_get("/health", _health)
    app.router.add_get("/v1/info", _info)
    app.router.add_post("/v1/embed", _embed)
    return app
