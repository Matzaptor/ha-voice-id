"""Runtime data of the config entry."""

import asyncio
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN
from .engine import EngineClient
from .enrollment import EnrollmentManager
from .profiles import ProfileStore


@dataclass(slots=True)
class VoiceIdData:
    """Objects shared by the platforms."""

    client: EngineClient
    profiles: ProfileStore
    enrollment: EnrollmentManager
    # Set while the engine does not answer: commands then do not wait for it.
    engine_down: bool = False
    probe: asyncio.Task[None] | None = None


type VoiceIdConfigEntry = ConfigEntry[VoiceIdData]


def device_info(entry: VoiceIdConfigEntry) -> DeviceInfo:
    """Group the entities under one service device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="Voice ID",
        entry_type=DeviceEntryType.SERVICE,
    )
