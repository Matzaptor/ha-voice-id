"""Client of the speaker embedding engine."""

from dataclasses import dataclass
from typing import Any

import aiohttp
from yarl import URL


class EngineError(Exception):
    """The engine cannot be used."""


class EngineUnavailableError(EngineError):
    """The engine does not answer: do not make a voice command wait for it."""


class EngineAuthError(EngineError):
    """The engine refused the API key."""


@dataclass(frozen=True, slots=True)
class EngineInfo:
    """What the engine says about itself."""

    version: str
    model: str
    dimension: int


@dataclass(frozen=True, slots=True)
class Embedding:
    """The voice of one utterance."""

    model: str
    vector: tuple[float, ...] | None
    voiced: float


class EngineClient:
    """Talk to the engine over HTTP."""

    def __init__(
        self, session: aiohttp.ClientSession, url: str, api_key: str | None
    ) -> None:
        """Set where the engine is."""
        self._session = session
        self._url = URL(url)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def _request(
        self, method: str, path: str, time_limit: float, data: bytes | None = None
    ) -> dict[str, Any]:
        try:
            async with self._session.request(
                method,
                self._url.joinpath(path),
                data=data,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=time_limit),
                # A redirect would carry the recording to another address.
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise EngineAuthError("The engine refused the API key")
                if response.status >= 500:
                    raise EngineUnavailableError(
                        f"The engine answered HTTP {response.status}"
                    )
                if response.status != 200:
                    raise EngineError(f"The engine answered HTTP {response.status}")
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EngineUnavailableError(
                f"Cannot reach the engine: {type(err).__name__}"
            ) from err
        except ValueError as err:
            raise EngineError("The engine sent an unexpected answer") from err
        if not isinstance(payload, dict):
            raise EngineError("The engine sent an unexpected answer")
        return payload

    async def info(self, time_limit: float = 10) -> EngineInfo:
        """Return the engine version and model."""
        data = await self._request("GET", "v1/info", time_limit)
        try:
            return EngineInfo(
                str(data["version"]), str(data["model"]), int(data["dimension"])
            )
        except (KeyError, TypeError, ValueError) as err:
            raise EngineError("This address is not a Voice ID engine") from err

    async def embed(self, pcm: bytes, time_limit: float) -> Embedding:
        """Return the embedding of 16 bit 16 kHz mono PCM."""
        data = await self._request("POST", "v1/embed", time_limit, pcm)
        try:
            raw = data["embedding"]
            vector = None if raw is None else tuple(float(value) for value in raw)
            return Embedding(str(data["model"]), vector, float(data["voiced"]))
        except (KeyError, TypeError, ValueError) as err:
            raise EngineError("The engine sent an unexpected answer") from err
