"""Diagnostics without names, addresses, keys or biometric data."""

from typing import Any

from homeassistant.core import HomeAssistant

from .data import VoiceIdConfigEntry
from .engine import EngineError


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VoiceIdConfigEntry
) -> dict[str, Any]:
    """Return what helps to debug a problem."""
    try:
        info = await entry.runtime_data.client.info()
        engine: dict[str, Any] = {"version": info.version, "model": info.model}
    except EngineError as err:
        engine = {"error": str(err)}
    profiles = entry.runtime_data.profiles.summary().values()
    return {
        "engine": engine,
        "options": dict(entry.options),
        "profiles": [
            {"model": item["model"], "samples": item["samples"]} for item in profiles
        ],
    }
