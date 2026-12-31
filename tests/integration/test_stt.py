"""The wrapper must never get in the way of speech to text."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from custom_components.voice_id.recognizer import async_recognise
from custom_components.voice_id.voice import current_utterance
from homeassistant.components import stt

from ..fake_voice import tone
from .conftest import Home

METADATA = stt.SpeechMetadata(
    language="en",
    format=stt.AudioFormats.WAV,
    codec=stt.AudioCodecs.PCM,
    bit_rate=stt.AudioBitRates.BITRATE_16,
    sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
    channel=stt.AudioChannels.CHANNEL_MONO,
)


def wrapper(home: Home) -> stt.SpeechToTextEntity:
    entity = stt.async_get_speech_to_text_entity(
        home.hass, "stt.voice_id_speech_to_text"
    )
    assert entity
    return entity


async def _chunks(data: bytes, size: int = 3200) -> AsyncIterator[bytes]:
    for start in range(0, len(data), size):
        yield data[start : start + size]


async def test_looks_like_the_wrapped_engine(home: Home) -> None:
    entity = wrapper(home)

    assert entity.supported_languages == ["en"]
    assert entity.supported_formats == home.stt.supported_formats
    assert entity.supported_codecs == home.stt.supported_codecs
    assert entity.supported_bit_rates == home.stt.supported_bit_rates
    assert entity.supported_sample_rates == home.stt.supported_sample_rates
    assert entity.supported_channels == home.stt.supported_channels
    assert entity.audio_processing == home.stt.audio_processing
    assert entity.async_get_audio_processing(METADATA) == home.stt.audio_processing
    assert entity.available


async def test_gone_engine(home: Home) -> None:
    entity = wrapper(home)
    await home.stt.async_remove()
    await home.hass.async_block_till_done()

    assert home.hass.states.get("stt.voice_id_speech_to_text").state == "unavailable"
    assert entity.supported_languages == []
    assert entity.supported_formats == []
    assert entity.supported_codecs == []
    assert entity.supported_bit_rates == []
    assert entity.supported_sample_rates == []
    assert entity.supported_channels == []
    assert entity.audio_processing
    assert entity.async_get_audio_processing(METADATA)
    result = await entity.async_process_audio_stream(METADATA, _chunks(tone(1)))
    assert result.result == stt.SpeechResultState.ERROR


async def test_all_the_audio_reaches_the_engine_and_long_audio_is_cut(
    home: Home,
) -> None:
    await home.person("Alice", 1)
    data = tone(1, 40)

    result = await wrapper(home).async_process_audio_stream(
        METADATA, _chunks(data, 3201)
    )

    assert result.text == "turn on the light"
    assert home.stt.heard == [len(data)]
    assert current_utterance().voiced == pytest.approx(30, abs=0.1)
    assert current_utterance().person_id == "alice"


async def test_other_audio_formats_are_not_recognised(home: Home) -> None:
    await home.person("Alice", 1)
    metadata = stt.SpeechMetadata(
        **{**METADATA.__dict__, "sample_rate": stt.AudioSampleRates.SAMPLERATE_8000}
    )

    await wrapper(home).async_process_audio_stream(metadata, _chunks(tone(1)))

    assert current_utterance().person_id is None


async def test_errors_of_the_wrapped_engine_are_not_hidden(home: Home) -> None:
    home.stt.error = RuntimeError("cloud down")

    with pytest.raises(RuntimeError, match="cloud down"):
        await wrapper(home).async_process_audio_stream(METADATA, _chunks(tone(1)))

    assert current_utterance() is None


async def test_wrapped_engine_that_fails_before_listening(home: Home) -> None:
    async def _refuse(metadata, stream):
        raise RuntimeError("quota")

    home.stt.async_process_audio_stream = _refuse

    with pytest.raises(RuntimeError, match="quota"):
        await wrapper(home).async_process_audio_stream(METADATA, _chunks(tone(1)))


async def test_engine_that_stops_listening_early(home: Home) -> None:
    await home.person("Alice", 1)

    async def _early(metadata, stream):
        async for _ in stream:
            break
        return stt.SpeechResult("stop", stt.SpeechResultState.SUCCESS)

    home.stt.async_process_audio_stream = _early
    await wrapper(home).async_process_audio_stream(METADATA, _chunks(tone(1), 32000))

    assert current_utterance().person_id == "alice"


async def test_recognition_never_raises(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    async def _broken(pcm: bytes, time_limit: float):
        raise ZeroDivisionError

    home.entry.runtime_data.client.embed = _broken

    utterance = await async_recognise(home.hass, home.entry, tone(1))

    assert utterance.person_id is None
    assert "Speaker not recognised" in caplog.text
    assert (await async_recognise(home.hass, home.entry, b"")).embedding is None


async def test_transcription_in_a_child_task(home: Home) -> None:
    """Home Assistant 2027.1 transcribes in a task of its own."""
    entity = wrapper(home)

    entity.async_get_audio_processing(METADATA)
    await asyncio.create_task(
        entity.async_process_audio_stream(METADATA, _chunks(tone(2)))
    )

    utterance = current_utterance()
    assert utterance is not None
    assert utterance.voiced == pytest.approx(2, abs=0.1)

    # The next request of the same task starts from nothing.
    entity.async_get_audio_processing(METADATA)
    assert current_utterance() is None


async def test_settings_of_the_wrapped_engine_for_one_request(home: Home) -> None:
    """Home Assistant 2026.12 added them: they are passed on where they exist."""
    settings: Any = object()
    home.stt.async_get_audio_processing = lambda metadata: settings

    assert wrapper(home).async_get_audio_processing(METADATA) is settings
