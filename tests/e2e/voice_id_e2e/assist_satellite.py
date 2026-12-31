"""Two satellites that play recordings through the real satellite code path."""

import asyncio

from homeassistant.components import assist_satellite
from homeassistant.components.assist_pipeline import PipelineEventType, PipelineStage
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN

SATELLITES: list[Satellite] = []


class Satellite(assist_satellite.AssistSatelliteEntity):
    def __init__(self, room):
        self._attr_name = f"e2e {room}"
        self._attr_unique_id = f"e2e_{room}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, room)}, name=room)
        self.events = []

    def async_get_configuration(self):
        return assist_satellite.AssistSatelliteConfiguration(
            available_wake_words=[], active_wake_words=[], max_active_wake_words=1
        )

    async def async_set_configuration(self, config):
        pass

    def on_pipeline_event(self, event):
        self.events.append(event)

    def forget(self):
        self._conversation_id = None

    async def say(self, pcm: bytes) -> dict:
        """Play a clip, followed by the silence that ends a command."""
        data = pcm + b"\0" * 48000

        async def _audio():
            for start in range(0, len(data), 3200):
                await asyncio.sleep(0.002)
                yield data[start : start + 3200]

        self.events.clear()
        await self.async_accept_pipeline_from_satellite(
            _audio(), start_stage=PipelineStage.STT, end_stage=PipelineStage.INTENT
        )
        errors = [e.data for e in self.events if e.type == PipelineEventType.ERROR]
        if errors:
            raise AssertionError(f"pipeline error: {errors}")
        output = next(
            e.data for e in self.events if e.type == PipelineEventType.INTENT_END
        )
        return output["intent_output"]


async def async_setup_entry(hass, entry, async_add_entities):
    SATELLITES.extend([Satellite("kitchen"), Satellite("study")])
    async_add_entities(SATELLITES)
