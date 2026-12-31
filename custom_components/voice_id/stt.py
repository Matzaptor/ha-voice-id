"""Speech to text that wraps the installer's engine and listens to who speaks."""

import asyncio
from collections.abc import AsyncIterable
from typing import cast

from homeassistant.components import stt
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .const import CONF_STT_ENTITY
from .data import VoiceIdConfigEntry, device_info
from .recognizer import async_recognise
from .voice import VOICE, Utterance, async_open_slot

# Commands are short; longer recordings are cut before being sent to the engine.
# Plenty to know a voice, and short enough to be embedded well within the timeout.
MAX_AUDIO_BYTES = 16000 * 2 * 15


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VoiceIdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the wrapping speech to text entity."""
    async_add_entities([VoiceIdSpeechToText(entry)])


class VoiceIdSpeechToText(stt.SpeechToTextEntity):
    """Forward audio to the wrapped engine while recognising the speaker."""

    _attr_has_entity_name = True
    _attr_translation_key = "speech_to_text"

    def __init__(self, entry: VoiceIdConfigEntry) -> None:
        """Wrap the configured engine."""
        self._entry = entry
        self._attr_device_info = device_info(entry)
        self._wrapped_id: str = entry.data[CONF_STT_ENTITY]
        self._attr_unique_id = f"{entry.entry_id}_stt"

    async def async_added_to_hass(self) -> None:
        """Follow the availability of the wrapped engine."""

        @callback
        def _changed(event: Event[EventStateChangedData]) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_state_change_event(self.hass, [self._wrapped_id], _changed)
        )

    @property
    def _wrapped(self) -> stt.SpeechToTextEntity | None:
        return stt.async_get_speech_to_text_entity(self.hass, self._wrapped_id)

    @property
    def available(self) -> bool:
        """Return whether the wrapped engine exists."""
        return self._wrapped is not None

    @property
    def supported_languages(self) -> list[str]:
        """Return the languages of the wrapped engine."""
        return wrapped.supported_languages if (wrapped := self._wrapped) else []

    @property
    def supported_formats(self) -> list[stt.AudioFormats]:
        """Return the formats of the wrapped engine."""
        return wrapped.supported_formats if (wrapped := self._wrapped) else []

    @property
    def supported_codecs(self) -> list[stt.AudioCodecs]:
        """Return the codecs of the wrapped engine."""
        return wrapped.supported_codecs if (wrapped := self._wrapped) else []

    @property
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        """Return the bit rates of the wrapped engine."""
        return wrapped.supported_bit_rates if (wrapped := self._wrapped) else []

    @property
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        """Return the sample rates of the wrapped engine."""
        return wrapped.supported_sample_rates if (wrapped := self._wrapped) else []

    @property
    def supported_channels(self) -> list[stt.AudioChannels]:
        """Return the channels of the wrapped engine."""
        return wrapped.supported_channels if (wrapped := self._wrapped) else []

    @property
    def audio_processing(self) -> stt.SpeechAudioProcessing:
        """Return the audio processing the wrapped engine asks for."""
        if wrapped := self._wrapped:
            return wrapped.audio_processing
        return super().audio_processing

    @callback
    def async_get_audio_processing(
        self, metadata: stt.SpeechMetadata
    ) -> stt.SpeechAudioProcessing:
        """Return the audio processing for one request.

        The pipeline asks this right before transcribing, from the task that later
        runs the agent: the only chance to prepare the context for both.
        """
        async_open_slot()
        # Home Assistant 2026.11 has no per request settings and never calls this.
        per_request = getattr(self._wrapped, "async_get_audio_processing", None)
        if per_request is None:
            return self.audio_processing
        return cast(stt.SpeechAudioProcessing, per_request(metadata))

    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        """Transcribe with the wrapped engine and recognise the voice meanwhile."""
        # Without a pipeline nobody opened a slot, or the last one is left over.
        slot = VOICE.get()
        if slot is None or slot.owner is None or slot.owner.done():
            slot = async_open_slot()
        slot.utterance = None
        wrapped = self._wrapped
        if wrapped is None:
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)

        usable = (
            metadata.codec == stt.AudioCodecs.PCM
            and metadata.sample_rate == stt.AudioSampleRates.SAMPLERATE_16000
            and metadata.bit_rate == stt.AudioBitRates.BITRATE_16
            and metadata.channel == stt.AudioChannels.CHANNEL_MONO
        )
        audio = bytearray()
        recognition: asyncio.Task[Utterance] | None = None

        def _recognise() -> asyncio.Task[Utterance]:
            # 16 bit samples: an odd trailing byte would be refused by the engine.
            pcm = bytes(audio[: len(audio) - len(audio) % 2])
            return self.hass.async_create_task(
                async_recognise(self.hass, self._entry, pcm), eager_start=False
            )

        async def _listen() -> AsyncIterable[bytes]:
            nonlocal recognition
            async for chunk in stream:
                if usable and len(audio) < MAX_AUDIO_BYTES:
                    audio.extend(chunk[: MAX_AUDIO_BYTES - len(audio)])
                yield chunk
            # The command is over: recognise while the transcript is being made.
            recognition = _recognise()

        try:
            result = await wrapped.internal_async_process_audio_stream(
                metadata, _listen()
            )
            utterance = await (recognition or _recognise())
        except BaseException:
            if recognition is not None:
                recognition.cancel()
            raise
        slot.utterance = utterance
        return result
