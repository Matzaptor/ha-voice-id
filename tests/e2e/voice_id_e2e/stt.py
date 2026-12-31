"""Speech to text with a scripted transcript: the audio itself is real."""

from homeassistant.components import stt


class ScriptedSpeechToText(stt.SpeechToTextEntity):
    _attr_name = "scripted"
    _attr_unique_id = "e2e_stt"
    supported_languages = ["en"]
    supported_formats = [stt.AudioFormats.WAV]
    supported_codecs = [stt.AudioCodecs.PCM]
    supported_bit_rates = [stt.AudioBitRates.BITRATE_16]
    supported_sample_rates = [stt.AudioSampleRates.SAMPLERATE_16000]
    supported_channels = [stt.AudioChannels.CHANNEL_MONO]
    text = "turn on the light"

    async def async_process_audio_stream(self, metadata, stream):
        async for _ in stream:
            pass
        return stt.SpeechResult(
            ScriptedSpeechToText.text, stt.SpeechResultState.SUCCESS
        )


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ScriptedSpeechToText()])
