"""Tools that let the conversation agent register and forget voices by talking."""

from typing import Any

import probatio

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm

from .const import DOMAIN
from .conversation import enrollment_key
from .data import VoiceIdData
from .enrollment import EnrollmentError
from .persons import async_person_for_user, async_persons
from .voice import current_utterance

PROMPT = (
    "Voice ID recognises people by their voice. When somebody asks you to remember "
    f"their voice, call {DOMAIN}__remember_my_voice and follow what it answers."
)


def _data(hass: HomeAssistant) -> VoiceIdData | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


def _result(data: dict[str, Any]) -> Any:
    # ToolResult does not exist on every supported Home Assistant version.
    result_type = getattr(llm, "ToolResult", None)
    return result_type(data=data) if result_type else data


def _saved(name: str) -> dict[str, Any]:
    return {
        "status": "saved",
        "person": name,
        "instruction": "Tell them their voice is registered.",
    }


class _VoiceTool(llm.Tool):
    integration = DOMAIN


class RememberVoiceTool(_VoiceTool):
    """Register the voice of whoever is speaking."""

    name = f"{DOMAIN}__remember_my_voice"
    description = (
        "Register the voice of the person speaking now, only when they ask for it. "
        "Give their name if they are not recognised yet. While it answers "
        "'collecting', ask for one more sentence and call it again when they reply."
    )
    parameters = probatio.Schema({probatio.Optional("name"): str})

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> Any:
        """Open or advance an enrollment."""
        data = _data(hass)
        utterance = current_utterance()
        if data is None or utterance is None:
            return _result({"status": "refused", "reason": "This only works by voice."})
        if utterance.registered:
            # This very sentence already completed the registration: the model calls
            # again because the person just answered its request for one more.
            return _result(_saved(utterance.registered))
        user_id = llm_context.context.user_id if llm_context.context else None
        key = enrollment_key(llm_context.device_id, user_id)
        session = data.enrollment.async_get(key)
        if session is None:
            try:
                person = data.enrollment.async_target(
                    utterance, tool_input.tool_args.get("name"), user_id
                )
            except EnrollmentError as err:
                return _result({"status": "refused", "reason": str(err)})
            session = data.enrollment.async_open(key, person, utterance.route_key)
        progress = await data.enrollment.async_add(key, session, utterance)
        if progress.saved:
            return _result(_saved(progress.name))
        return _result(
            {
                "status": "collecting",
                "person": progress.name,
                "instruction": (
                    "Ask them to say one more full sentence, in their normal voice. "
                    "Do not mention numbers or durations."
                ),
            }
        )


class ForgetVoiceTool(_VoiceTool):
    """Delete the voice profile of whoever is speaking."""

    name = f"{DOMAIN}__forget_my_voice"
    description = (
        "Delete the registered voice of the person speaking now, only when they ask "
        "for it. It cannot delete anybody else's."
    )

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> Any:
        """Delete the speaker's own profile."""
        data = _data(hass)
        utterance = current_utterance()
        user_id = llm_context.context.user_id if llm_context.context else None
        own = async_person_for_user(hass, user_id)
        if own is None and utterance is not None and utterance.person_id:
            own = async_persons(hass).get(utterance.person_id)
        if data is None or own is None:
            return _result(
                {
                    "status": "refused",
                    "reason": "The voice is not recognised, so nothing can be deleted. "
                    "An administrator can do it.",
                }
            )
        data.enrollment.async_cancel(own.id)
        deleted = await data.profiles.async_remove(own.id)
        return _result(
            {"status": "deleted" if deleted else "nothing", "person": own.name}
        )


class WhoIsSpeakingTool(_VoiceTool):
    """Tell the agent the speaker when it does not sit behind the Voice ID agent."""

    name = f"{DOMAIN}__who_is_speaking"
    description = "Return who is speaking now, as recognised from the voice."

    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> Any:
        """Return the recognised person."""
        utterance = current_utterance()
        speaker = None
        if utterance is not None and utterance.person_id:
            speaker = async_persons(hass).get(utterance.person_id)
        return _result({"person": speaker.name if speaker else "unknown"})


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: llm.LLMContext, api_id: str
) -> Any:
    """Offer the tools to agents that are serving a spoken request."""
    utterance = current_utterance()
    if api_id != llm.LLM_API_ASSIST or utterance is None or _data(hass) is None:
        return None
    from homeassistant.components.llm import LLMTools

    tools: list[llm.Tool] = [RememberVoiceTool(), ForgetVoiceTool()]
    if utterance.route_key is None:
        tools.append(WhoIsSpeakingTool())
    return LLMTools(tools=tools, prompt=PROMPT)
