"""Settings from the environment or, as a Home Assistant add-on, from its options."""

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path

ADDON_OPTIONS = Path("/data/options.json")
DEFAULT_MODEL = "/app/models/speaker.onnx"
MIN_KEY_LENGTH = 16


class ConfigError(Exception):
    """The service cannot start with these settings."""


@dataclass(frozen=True, slots=True)
class Config:
    """Runtime settings."""

    api_key: str | None
    model: Path
    host: str
    port: int
    threads: int


def _flag(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def load(env: Mapping[str, str], options_file: Path = ADDON_OPTIONS) -> Config:
    """Read the settings. Add-on options win over the environment."""
    options: dict[str, object] = {}
    if options_file.is_file():
        options = json.loads(options_file.read_text(encoding="utf-8"))

    api_key = str(options.get("api_key") or env.get("VOICE_ID_API_KEY") or "").strip()
    anonymous = _flag(
        options.get("allow_anonymous") or env.get("VOICE_ID_ALLOW_ANONYMOUS") or ""
    )
    if not api_key and not anonymous:
        raise ConfigError(
            "Set an API key (VOICE_ID_API_KEY or the add-on option), or allow "
            "anonymous access explicitly on a trusted network"
        )
    if api_key and len(api_key) < MIN_KEY_LENGTH:
        raise ConfigError(f"The API key needs at least {MIN_KEY_LENGTH} characters")

    return Config(
        api_key=api_key or None,
        model=Path(env.get("VOICE_ID_MODEL") or DEFAULT_MODEL),
        host=env.get("VOICE_ID_HOST") or "0.0.0.0",  # noqa: S104 - a network service
        port=int(env.get("PORT") or env.get("VOICE_ID_PORT") or 8600),
        threads=max(1, int(env.get("VOICE_ID_THREADS") or 2)),
    )
