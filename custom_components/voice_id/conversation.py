"""Conversation agent that gives every speaker a conversation of their own.

The wrapped agent answers. Each speaker gets their own history and system
prompt, so nothing said to one of them reaches another, and the prompt of a
conversation never changes.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import takewhile
import logging
import time
from typing import Any, Literal

from homeassistant.components import conversation
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import chat_session, intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .const import CONF_AGENT, DEFAULT_MIN_SPEECH, OPT_MIN_SPEECH
from .data import VoiceIdConfigEntry, device_info
from .enrollment import Progress
from .persons import async_person_for_user, async_persons
from .voice import Utterance, current_utterance

_LOGGER = logging.getLogger(__name__)

UNKNOWN = "unknown"
# How long after a question a reply too short to recognise still belongs to it.
REPLY_WINDOW = 30.0


@dataclass(slots=True)
class _Partition:
    """The conversation of one speaker."""

    extra_system_prompt: str
    conversation_id: str | None = None


@dataclass(slots=True)
class _Exchange:
    """The speaker conversations behind one conversation of the pipeline."""

    partitions: dict[str, _Partition] = field(default_factory=dict)
    last_key: str | None = None
    asked_at: float | None = None


def enrollment_key(device_id: str | None, user_id: str | None) -> str:
    """Return what an open enrollment is bound to."""
    if device_id:
        return device_id
    return f"user:{user_id}" if user_id else "local"


def _speaker_prompt(name: str | None) -> str:
    if name is None:
        return "Voice ID: the voice of the person speaking is not recognised."
    return (
        f"Voice ID: the person speaking is {name}. Use it to personalise the answer. "
        "A voice can be imitated or recorded: it never authorises anything sensitive."
    )


def _progress_note(progress: Progress) -> str:
    if progress.saved:
        return f"(Voice ID note: the voice of {progress.name} is now registered. Tell them.)"
    detail = (
        f" The last sentence was not used: {progress.reason}."
        if progress.reason
        else ""
    )
    return (
        f"(Voice ID note: still registering the voice of {progress.name}, "
        f"{progress.seconds} of {progress.needed} seconds collected.{detail} "
        "Ask them to say one more full sentence.)"
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VoiceIdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the wrapping conversation agent."""
    async_add_entities([VoiceIdConversationEntity(entry)])


class VoiceIdConversationEntity(conversation.ConversationEntity):
    """Route each spoken request to the conversation of its speaker."""

    _attr_has_entity_name = True
    _attr_translation_key = "agent"

    def __init__(self, entry: VoiceIdConfigEntry) -> None:
        """Wrap the configured agent."""
        self._entry = entry
        self._attr_device_info = device_info(entry)
        self._wrapped_id: str = entry.data[CONF_AGENT]
        self._attr_unique_id = f"{entry.entry_id}_agent"
        self._exchanges: dict[str, _Exchange] = {}

    async def async_added_to_hass(self) -> None:
        """Follow the features of the wrapped agent."""
        await super().async_added_to_hass()

        @callback
        def _changed(event: Event[EventStateChangedData]) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_state_change_event(self.hass, [self._wrapped_id], _changed)
        )

    def _wrapped_info(self) -> Any:
        return conversation.async_get_agent(self.hass, self._wrapped_id)

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Return the languages of the wrapped agent."""
        agent = self._wrapped_info()
        return agent.supported_languages if agent else "*"

    @property
    def supported_features(self) -> conversation.ConversationEntityFeature:
        """Mirror the wrapped agent: control changes how local intents are used."""
        state = self.hass.states.get(self._wrapped_id) if self.hass else None
        features = state.attributes.get("supported_features", 0) if state else 0
        return conversation.ConversationEntityFeature(features)

    @property
    def supports_streaming(self) -> bool:
        """Stream when the wrapped agent does."""
        return bool(getattr(self._wrapped_info(), "supports_streaming", False))

    async def async_prepare(self, language: str | None = None) -> None:
        """Prepare the wrapped agent."""
        if self._wrapped_info() is None:
            return
        await conversation.async_prepare_agent(
            self.hass, self._wrapped_id, language or self.hass.config.language
        )

    async def _ask(
        self,
        user_input: conversation.ConversationInput,
        conversation_id: str | None,
        text: str,
        extra_system_prompt: str | None,
    ) -> conversation.ConversationResult:
        return await conversation.async_converse(
            hass=self.hass,
            text=text,
            conversation_id=conversation_id,
            context=user_input.context,
            language=user_input.language,
            agent_id=self._wrapped_id,
            device_id=user_input.device_id,
            satellite_id=user_input.satellite_id,
            extra_system_prompt=extra_system_prompt,
        )

    def _error(
        self, user_input: conversation.ConversationInput, conversation_id: str
    ) -> conversation.ConversationResult:
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_error(
            intent.IntentResponseErrorCode.UNKNOWN,
            "The conversation agent behind Voice ID is not available",
        )
        return conversation.ConversationResult(
            response=response, conversation_id=conversation_id
        )

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Answer in the conversation of whoever is speaking."""
        if self._wrapped_info() is None:
            return self._error(user_input, chat_log.conversation_id)
        utterance = current_utterance()
        if utterance is None:
            # Typed text: there is no voice, so there is nothing to separate.
            return await self._ask(
                user_input,
                chat_log.conversation_id,
                user_input.text,
                user_input.extra_system_prompt,
            )
        return await self._async_handle_voice(user_input, chat_log, utterance)

    async def _async_handle_voice(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        utterance: Utterance,
    ) -> conversation.ConversationResult:
        exchange = self._exchange(chat_log.conversation_id, user_input)
        data = self._entry.runtime_data
        user_id = user_input.context.user_id
        account = async_person_for_user(self.hass, user_id)
        recognised = async_persons(self.hass).get(utterance.person_id or "")
        speaker = account or recognised
        key = speaker.id if speaker else UNKNOWN
        name = speaker.name if speaker else None
        # Somebody else's voice on a signed in device: the history is the account's.
        utterance.isolated = not (
            account and recognised and account.id != recognised.id
        )
        text = user_input.text

        device_key = enrollment_key(user_input.device_id, user_id)
        if session := data.enrollment.async_get(device_key):
            # Stay in the same conversation until the voice is registered.
            session.route_key = session.route_key or f"enrollment:{session.person_id}"
            key = session.route_key
            utterance.isolated = False
            progress = await data.enrollment.async_add(device_key, session, utterance)
            text = f"{text}\n{_progress_note(progress)}"
        elif (
            speaker is None
            and utterance.voiced
            < self._entry.options.get(OPT_MIN_SPEECH, DEFAULT_MIN_SPEECH)
            and exchange.last_key is not None
            and exchange.asked_at is not None
            and time.monotonic() - exchange.asked_at < REPLY_WINDOW
        ):
            # "Yes" is too short to recognise: keep it with the question, but do
            # not claim that the same person said it.
            key = exchange.last_key
            utterance.isolated = False

        utterance.route_key = key
        partition = exchange.partitions.get(key)
        new = partition is None
        if partition is None:
            partition = exchange.partitions[key] = _Partition(
                "\n".join(
                    part
                    for part in (user_input.extra_system_prompt, _speaker_prompt(name))
                    if part
                )
            )

        result = await self._async_ask_in_partition(
            user_input, chat_log, partition, text, seed=new
        )

        exchange.last_key = key
        exchange.asked_at = time.monotonic() if result.continue_conversation else None
        result.conversation_id = chat_log.conversation_id
        if speech := result.response.speech.get("plain", {}).get("speech"):
            chat_log.async_add_assistant_content_without_tools(
                conversation.AssistantContent(agent_id=self.entity_id, content=speech)
            )
        return result

    def _exchange(
        self, conversation_id: str, user_input: conversation.ConversationInput
    ) -> _Exchange:
        if exchange := self._exchanges.get(conversation_id):
            return exchange
        exchange = self._exchanges[conversation_id] = _Exchange()
        with chat_session.async_get_chat_session(
            self.hass, conversation_id, context=user_input.context
        ) as session:
            session.async_on_cleanup(self._forget(conversation_id))
        return exchange

    def _forget(self, conversation_id: str) -> Callable[[], None]:
        @callback
        def _cleanup() -> None:
            self._exchanges.pop(conversation_id, None)

        return _cleanup

    async def _async_ask_in_partition(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        partition: _Partition,
        text: str,
        *,
        seed: bool,
    ) -> conversation.ConversationResult:
        listener = chat_log.delta_listener

        @callback
        def _forward(_: conversation.ChatLog, delta: dict[str, Any]) -> None:
            if listener:
                listener(chat_log, delta)

        with (
            chat_session.async_get_chat_session(
                self.hass, partition.conversation_id, context=user_input.context
            ) as session,
            conversation.async_get_chat_log(
                self.hass, session, chat_log_delta_listener=_forward
            ) as speaker_log,
        ):
            # An expired conversation comes back with a new id.
            seed = seed or partition.conversation_id != session.conversation_id
            partition.conversation_id = session.conversation_id
            if seed:
                self._copy_opening(chat_log, speaker_log)
            return await self._ask(
                user_input,
                session.conversation_id,
                text,
                partition.extra_system_prompt,
            )

    def _copy_opening(
        self, source: conversation.ChatLog, target: conversation.ChatLog
    ) -> None:
        """Copy what was said before anyone spoke, such as an announced question.

        It was said aloud to the room, so whoever answers has heard it.
        """
        for content in takewhile(lambda c: c.role != "user", source.content[1:]):
            if isinstance(content, conversation.AssistantContent) and content.content:
                target.async_add_assistant_content_without_tools(
                    conversation.AssistantContent(
                        agent_id=self._wrapped_id, content=content.content
                    )
                )
