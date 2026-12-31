"""Diagnostic sensor to check recognition and tune its thresholds."""

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SIGNAL_UTTERANCE
from .data import VoiceIdConfigEntry, device_info
from .persons import async_persons
from .voice import Utterance


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VoiceIdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the last speaker sensor."""
    async_add_entities([LastSpeakerSensor(entry)])


class LastSpeakerSensor(SensorEntity):
    """Who spoke last. Disabled by default: it records who was talking and when."""

    _attr_has_entity_name = True
    _attr_translation_key = "last_speaker"
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, entry: VoiceIdConfigEntry) -> None:
        """Bind to the entry."""
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_last_speaker"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Listen for recognised requests."""

        @callback
        def _heard(utterance: Utterance) -> None:
            person = async_persons(self.hass).get(utterance.person_id or "")
            self._attr_native_value = person.name if person else "unknown"
            attributes: dict[str, Any] = {
                "person_id": utterance.person_id,
                "score": round(utterance.score, 3),
                "speech_seconds": utterance.voiced,
            }
            self._attr_extra_state_attributes = attributes
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SIGNAL_UTTERANCE}_{self._entry.entry_id}", _heard
            )
        )
