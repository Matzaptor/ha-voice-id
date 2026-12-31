"""Stand-ins for the speech to text engine and the language model the tests cannot run."""

from collections.abc import AsyncIterable
from typing import Any

from homeassistant.components import conversation, stt
from homeassistant.helpers import intent, llm


class FakeSpeechToText(stt.SpeechToTextEntity):
    """Stands for the installer's speech to text engine."""

    _attr_name = "fake"
    _attr_unique_id = "fake_stt"
    supported_languages = ["en"]
    supported_formats = [stt.AudioFormats.WAV]
    supported_codecs = [stt.AudioCodecs.PCM]
    supported_bit_rates = [stt.AudioBitRates.BITRATE_16]
    supported_sample_rates = [stt.AudioSampleRates.SAMPLERATE_16000]
    supported_channels = [stt.AudioChannels.CHANNEL_MONO]

    def __init__(self) -> None:
        self.text = "turn on the light"
        self.heard: list[int] = []
        self.error: Exception | None = None

    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        total = 0
        async for chunk in stream:
            total += len(chunk)
        if self.error:
            raise self.error
        self.heard.append(total)
        return stt.SpeechResult(self.text, stt.SpeechResultState.SUCCESS)


class FakeAgent(conversation.ConversationEntity):
    """Stands for an LLM agent: real chat log and LLM API, scripted answers."""

    _attr_name = "fake"
    _attr_unique_id = "fake_agent"
    _attr_supports_streaming = True
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL
    supported_languages = "*"

    def __init__(self) -> None:
        self.turns: list[dict[str, Any]] = []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.question = False

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        await chat_log.async_provide_llm_data(
            user_input.as_llm_context("test"),
            llm.LLM_API_ASSIST,
            None,
            user_input.extra_system_prompt,
        )
        results: list[dict[str, Any]] = []
        while self.calls:
            name, args = self.calls.pop(0)

            async def _call(name: str = name, args: dict[str, Any] = args):
                yield {"role": "assistant"}
                yield {"tool_calls": [llm.ToolInput(tool_name=name, tool_args=args)]}

            async for content in chat_log.async_add_delta_content_stream(
                self.entity_id, _call()
            ):
                if isinstance(content, conversation.ToolResultContent):
                    result = content.result
                    results.append(getattr(result, "data", result))

        speech = f"answer {len(self.turns) + 1}"

        async def _answer():
            yield {"role": "assistant"}
            yield {"content": speech}

        async for _ in chat_log.async_add_delta_content_stream(
            self.entity_id, _answer()
        ):
            pass

        assert chat_log.llm_api is not None
        self.turns.append(
            {
                "conversation_id": chat_log.conversation_id,
                "system": chat_log.content[0].content,
                "extra": user_input.extra_system_prompt,
                "history": [
                    (c.role, c.content)
                    for c in chat_log.content[1:]
                    if c.role in ("user", "assistant") and c.content
                ],
                "tools": [tool.name for tool in chat_log.llm_api.tools],
                "results": results,
                "device_id": user_input.device_id,
                "text": user_input.text,
            }
        )
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(speech)
        return conversation.ConversationResult(
            response=response,
            conversation_id=chat_log.conversation_id,
            continue_conversation=self.question,
        )
