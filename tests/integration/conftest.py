"""Fixtures: Home Assistant with persons, a pipeline and a running engine."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp.test_utils import TestServer
import pytest

from custom_components.voice_id.const import CONF_AGENT, CONF_STT_ENTITY, DOMAIN
from engine.server import create_app
from homeassistant.components import assist_pipeline, conversation, person, stt
from homeassistant.components.assist_pipeline.pipeline import (
    async_get_pipeline,
    async_update_pipeline,
)
from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from ..fake_voice import MODEL, FakeEmbedder, tone, voice
from .fakes import FakeAgent, FakeSpeechToText

API_KEY = "k" * 32


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from this repository."""


@pytest.fixture
async def engine_url(socket_enabled: None) -> AsyncIterator[str]:
    """Run the real engine server with the fake model."""
    server = TestServer(create_app(FakeEmbedder(), API_KEY), host="127.0.0.1")
    await server.start_server()
    yield str(server.make_url("")).rstrip("/")
    await server.close()


@dataclass
class Home:
    """A Home Assistant with everything Voice ID wraps."""

    hass: HomeAssistant
    stt: FakeSpeechToText
    agent: FakeAgent

    async def person(
        self, name: str, code: int | None = None, user_id: str | None = None
    ) -> str:
        """Create a person, with a registered voice when a code is given."""
        before = {s.attributes["id"] for s in self.hass.states.async_all("person")}
        await person.async_create_person(self.hass, name, user_id=user_id)
        await self.hass.async_block_till_done()
        (person_id,) = {
            s.attributes["id"] for s in self.hass.states.async_all("person")
        } - before
        if code is not None:
            await self.profiles.async_add(person_id, MODEL, [voice(code)])
        return person_id

    @property
    def entry(self) -> Any:
        return self.hass.config_entries.async_entries(DOMAIN)[0]

    @property
    def profiles(self) -> Any:
        return self.entry.runtime_data.profiles

    async def say(
        self,
        code: int,
        *,
        seconds: float = 2.0,
        conversation_id: str | None = None,
        device_id: str | None = "satellite-1",
        context: Context | None = None,
        extra: str | None = None,
    ) -> Reply:
        """Speak to a satellite: one pipeline run in a task of its own."""
        events: list[assist_pipeline.PipelineEvent] = []

        async def _audio() -> AsyncIterator[bytes]:
            data = tone(code, seconds)
            for start in range(0, len(data), 3200):
                await asyncio.sleep(0)
                yield data[start : start + 3200]

        await self.hass.async_create_task(
            assist_pipeline.async_pipeline_from_audio_stream(
                self.hass,
                context=context or Context(),
                event_callback=events.append,
                stt_metadata=stt.SpeechMetadata(
                    language="",
                    format=stt.AudioFormats.WAV,
                    codec=stt.AudioCodecs.PCM,
                    bit_rate=stt.AudioBitRates.BITRATE_16,
                    sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
                    channel=stt.AudioChannels.CHANNEL_MONO,
                ),
                stt_stream=_audio(),
                conversation_id=conversation_id,
                device_id=device_id,
                conversation_extra_system_prompt=extra,
                audio_settings=assist_pipeline.AudioSettings(is_vad_enabled=False),
                end_stage=assist_pipeline.PipelineStage.INTENT,
            )
        )
        await self.hass.async_block_till_done()
        return Reply(events)


@dataclass
class Reply:
    """What the pipeline reported."""

    events: list[assist_pipeline.PipelineEvent]

    def _data(self, kind: str) -> list[dict[str, Any]]:
        return [e.data or {} for e in self.events if e.type == kind]

    @property
    def errors(self) -> list[str]:
        return [d["code"] for d in self._data("error")]

    @property
    def continue_conversation(self) -> bool:
        return self._data("intent-end")[0]["intent_output"]["continue_conversation"]

    @property
    def conversation_id(self) -> str:
        return self._data("intent-end")[0]["intent_output"]["conversation_id"]

    @property
    def speech(self) -> str:
        output = self._data("intent-end")[0]["intent_output"]
        return output["response"]["speech"]["plain"]["speech"]

    @property
    def streamed(self) -> list[str]:
        return [
            d["chat_log_delta"]["content"]
            for d in self._data("intent-progress")
            if d.get("chat_log_delta", {}).get("content")
            and d["chat_log_delta"].get("role") != "tool_result"
        ]


@pytest.fixture
async def base_home(hass: HomeAssistant, tmp_path: Path) -> Home:
    """Set up what exists before Voice ID is installed."""
    # The pipeline brings text to speech with it, which writes a cache.
    hass.config.config_dir = str(tmp_path)
    for domain in (
        "homeassistant",
        "person",
        "llm",
        "stt",
        "conversation",
        "assist_pipeline",
    ):
        assert await async_setup_component(hass, domain, {})
    fake_stt, agent = FakeSpeechToText(), FakeAgent()
    await hass.data[stt.DATA_COMPONENT].async_add_entities([fake_stt])
    await hass.data[conversation.DATA_COMPONENT].async_add_entities([agent])
    await hass.async_block_till_done()
    return Home(hass, fake_stt, agent)


def make_entry(url: str, **kwargs: Any) -> MockConfigEntry:
    """Return the config entry of Voice ID."""
    data = {
        "url": url,
        "api_key": API_KEY,
        CONF_STT_ENTITY: "stt.fake",
        CONF_AGENT: "conversation.fake",
    }
    return MockConfigEntry(domain=DOMAIN, title="Voice ID", data=data, **kwargs)


async def setup_voice_id(home: Home, url: str, **kwargs: Any) -> MockConfigEntry:
    """Install Voice ID and select it in the voice assistant."""
    entry = make_entry(url, **kwargs)
    entry.add_to_hass(home.hass)
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    await home.hass.async_block_till_done()
    await async_update_pipeline(
        home.hass,
        async_get_pipeline(home.hass),
        stt_engine="stt.voice_id_speech_to_text",
        stt_language="en",
        conversation_engine="conversation.voice_id_agent",
        conversation_language="en",
        language="en",
        prefer_local_intents=False,
    )
    return entry


@pytest.fixture
async def home(base_home: Home, engine_url: str) -> Home:
    """Home Assistant with Voice ID installed."""
    await setup_voice_id(base_home, engine_url)
    # The startup check of the engine must be over before a test freezes time.
    await base_home.hass.async_block_till_done(wait_background_tasks=True)
    return base_home
