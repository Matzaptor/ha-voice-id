"""A scripted agent on the real chat log and Assist API."""

from homeassistant.components import conversation
from homeassistant.helpers import intent, llm

from .const import DOMAIN

CALLS: list[tuple[str, dict]] = []
TURNS: list[dict] = []


class ScriptedAgent(conversation.ConversationEntity):
    _attr_name = "scripted"
    _attr_unique_id = "e2e_agent"
    _attr_supports_streaming = True
    supported_languages = "*"

    async def _async_handle_message(self, user_input, chat_log):
        await chat_log.async_provide_llm_data(
            user_input.as_llm_context(DOMAIN),
            llm.LLM_API_ASSIST,
            None,
            user_input.extra_system_prompt,
        )
        results = []
        provider = self.hass.data["assist_speaker_providers"]["voice_id"]
        who = provider(self.hass, None)
        while CALLS:
            name, args = CALLS.pop(0)

            async def _call(name=name, args=args):
                yield {"role": "assistant"}
                yield {"tool_calls": [llm.ToolInput(tool_name=name, tool_args=args)]}

            async for content in chat_log.async_add_delta_content_stream(
                self.entity_id, _call()
            ):
                if isinstance(content, conversation.ToolResultContent):
                    results.append(getattr(content.result, "data", content.result))

        async def _answer():
            yield {"role": "assistant"}
            yield {"content": "done"}

        async for _ in chat_log.async_add_delta_content_stream(
            self.entity_id, _answer()
        ):
            pass
        TURNS.append(
            {
                "satellite": user_input.satellite_id,
                "conversation_id": chat_log.conversation_id,
                "system": chat_log.content[0].content,
                "who": who,
                "results": results,
                "text": user_input.text,
                "tools": [tool.name for tool in chat_log.llm_api.tools],
            }
        )
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech("done")
        return conversation.ConversationResult(
            response=response, conversation_id=chat_log.conversation_id
        )


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ScriptedAgent()])
