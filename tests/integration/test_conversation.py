"""Who hears what: the whole path from audio to the agent."""

import asyncio
import random

from custom_components.voice_id import async_current_speaker
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.util import dt as dt_util

from .conftest import Home

ALICE, BOB, GUEST = 1, 2, 3


async def test_recognised_speaker_is_named_and_streamed(home: Home) -> None:
    await home.person("Alice", ALICE)

    reply = await home.say(ALICE)

    assert not reply.errors
    assert reply.speech == "answer 1"
    assert "".join(reply.streamed) == "answer 1"
    turn = home.agent.turns[0]
    assert "the person speaking is Alice" in turn["system"]
    assert turn["device_id"] == "satellite-1"
    # The pipeline's own conversation is not the speaker's one.
    assert turn["conversation_id"] != reply.conversation_id


async def test_unknown_voice(home: Home) -> None:
    await home.person("Alice", ALICE)

    await home.say(GUEST)

    assert "not recognised" in home.agent.turns[0]["system"]


async def test_each_speaker_has_their_own_conversation(home: Home) -> None:
    await home.person("Alice", ALICE)
    await home.person("Bob", BOB)

    home.stt.text = "what is on my list"
    first = await home.say(ALICE)
    home.stt.text = "and mine"
    second = await home.say(BOB, conversation_id=first.conversation_id)
    home.stt.text = "thanks"
    third = await home.say(ALICE, conversation_id=first.conversation_id)

    assert first.conversation_id == second.conversation_id == third.conversation_id
    alice, bob, again = home.agent.turns
    assert bob["history"] == [("user", "and mine"), ("assistant", "answer 2")]
    assert "Alice" not in bob["system"]
    assert again["conversation_id"] == alice["conversation_id"]
    assert [text for role, text in again["history"] if role == "user"] == [
        "what is on my list",
        "thanks",
    ]
    # Never changed, so providers can cache it and keep earlier reasoning.
    assert again["system"] == alice["system"]


async def test_two_satellites_at_once(home: Home) -> None:
    names = {ALICE: "Alice", BOB: "Bob"}
    for code, name in names.items():
        await home.person(name, code)
    codes = [random.choice([ALICE, BOB, GUEST]) for _ in range(20)]

    await asyncio.gather(
        *(home.say(code, device_id=str(index)) for index, code in enumerate(codes))
    )

    assert len(home.agent.turns) == len(codes)
    for turn in home.agent.turns:
        code = codes[int(turn["device_id"])]
        expected = names.get(code, "not recognised")
        assert expected in turn["system"]


async def test_short_reply_to_a_question_stays_with_it(home: Home) -> None:
    await home.person("Alice", ALICE)
    home.agent.question = True
    first = await home.say(ALICE)

    home.stt.text = "yes"
    await home.say(ALICE, seconds=0.5, conversation_id=first.conversation_id)

    assert (
        home.agent.turns[1]["conversation_id"] == home.agent.turns[0]["conversation_id"]
    )


async def test_short_utterance_without_a_question_is_unknown(home: Home) -> None:
    await home.person("Alice", ALICE)
    first = await home.say(ALICE)

    await home.say(ALICE, seconds=0.5, conversation_id=first.conversation_id)

    assert (
        home.agent.turns[1]["conversation_id"] != home.agent.turns[0]["conversation_id"]
    )
    assert "not recognised" in home.agent.turns[1]["system"]


async def test_late_short_reply_is_not_attached(home: Home, freezer) -> None:
    await home.person("Alice", ALICE)
    home.agent.question = True
    first = await home.say(ALICE)
    freezer.tick(31)

    await home.say(ALICE, seconds=0.5, conversation_id=first.conversation_id)

    assert (
        home.agent.turns[1]["conversation_id"] != home.agent.turns[0]["conversation_id"]
    )


async def test_announced_question_reaches_whoever_answers(home: Home) -> None:
    await home.person("Alice", ALICE)
    # What assist_satellite.start_conversation does before anyone speaks.
    session_id = dt_util.utcnow().strftime("announce-%f")
    from homeassistant.helpers import chat_session

    with (
        chat_session.async_get_chat_session(
            home.hass, session_id, context=None
        ) as session,
        conversation.async_get_chat_log(home.hass, session) as chat_log,
    ):
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id="x", content="Close the blinds?")
        )

    await home.say(
        ALICE, conversation_id=session.conversation_id, extra="Blinds question"
    )

    turn = home.agent.turns[0]
    assert turn["history"][0] == ("assistant", "Close the blinds?")
    assert turn["extra"].startswith("Blinds question\nVoice ID:")


async def test_expired_speaker_conversation_starts_again(home: Home) -> None:
    await home.person("Alice", ALICE)
    first = await home.say(ALICE)
    exchange = (
        home.hass.data["entity_components"]["conversation"]
        .get_entity("conversation.voice_id_agent")
        ._exchanges[first.conversation_id]
    )
    (partition,) = exchange.partitions.values()
    partition.conversation_id = "01ARZ3NDEKTSV4RRFFQ69G5FAV"

    await home.say(ALICE, conversation_id=first.conversation_id)

    assert home.agent.turns[1]["conversation_id"] != "01ARZ3NDEKTSV4RRFFQ69G5FAV"
    assert partition.conversation_id == home.agent.turns[1]["conversation_id"]


async def test_typed_text_passes_through(home: Home) -> None:
    result = await conversation.async_converse(
        home.hass, "hello", None, Context(), agent_id="conversation.voice_id_agent"
    )

    turn = home.agent.turns[0]
    assert turn["conversation_id"] == result.conversation_id
    assert "Voice ID:" not in turn["system"]
    assert not [name for name in turn["tools"] if name.startswith("voice_id__")]


async def test_signed_in_user_is_the_account(home: Home, hass_admin_user) -> None:
    alice = await home.person("Alice", ALICE, user_id=hass_admin_user.id)
    await home.person("Bob", BOB)
    context = Context(user_id=hass_admin_user.id)
    seen = []
    original = home.agent._async_handle_message

    async def _spy(user_input, chat_log):
        seen.append(async_current_speaker(home.hass))
        return await original(user_input, chat_log)

    home.agent._async_handle_message = _spy

    await home.say(ALICE, context=context)
    await home.say(BOB, context=context)

    assert all("Alice" in turn["system"] for turn in home.agent.turns)
    assert seen[0]["person_id"] == alice
    assert seen[0]["isolated"] is True
    # Somebody else's voice on Alice's phone: the history is still Alice's.
    assert seen[1]["isolated"] is False


async def test_other_integrations_can_ask_who_speaks(home: Home) -> None:
    alice = await home.person("Alice", ALICE)
    seen = []
    original = home.agent._async_handle_message

    async def _spy(user_input, chat_log):
        seen.append(
            home.hass.data["assist_speaker_providers"]["voice_id"](home.hass, None)
        )
        return await original(user_input, chat_log)

    home.agent._async_handle_message = _spy
    home.agent.question = True

    first = await home.say(ALICE)
    await home.say(GUEST, conversation_id=first.conversation_id)
    await home.say(ALICE, seconds=0.5, conversation_id=first.conversation_id)

    assert seen[0] == {
        "person_id": alice,
        "confidence": seen[0]["confidence"],
        "isolated": True,
    }
    assert seen[0]["confidence"] > 0.9
    assert seen[1] == {"person_id": None, "confidence": 0.0, "isolated": True}
    # The short reply went with the guest's question, but nobody can say it was them.
    assert seen[2] == {"person_id": None, "confidence": 0.0, "isolated": False}
    assert async_current_speaker(home.hass) is None


async def test_voice_is_forgotten_when_the_request_ends(home: Home) -> None:
    await home.person("Alice", ALICE)
    release = asyncio.Event()
    later: list[object] = []
    original = home.agent._async_handle_message

    async def _background() -> None:
        await release.wait()
        later.append(async_current_speaker(home.hass))

    async def _spy(user_input, chat_log):
        home.hass.async_create_background_task(_background(), "left behind")
        return await original(user_input, chat_log)

    home.agent._async_handle_message = _spy
    await home.say(ALICE)
    release.set()
    await home.hass.async_block_till_done(wait_background_tasks=True)

    assert later == [None]


async def test_mirrors_the_wrapped_agent(home: Home) -> None:
    state = home.hass.states.get("conversation.voice_id_agent")
    assert state.attributes["supported_features"] == int(
        conversation.ConversationEntityFeature.CONTROL
    )
    agent = conversation.async_get_agent(home.hass, "conversation.voice_id_agent")
    assert agent.supports_streaming is True
    assert agent.supported_languages == "*"
    await agent.async_prepare("en")
    await agent.async_prepare()

    home.hass.states.async_set("conversation.fake", "x", {"supported_features": 0})
    await home.hass.async_block_till_done()
    assert (
        home.hass.states.get("conversation.voice_id_agent").attributes[
            "supported_features"
        ]
        == 0
    )


async def test_missing_wrapped_agent(home: Home) -> None:
    await home.agent.async_remove()
    await home.hass.async_block_till_done()

    reply = await home.say(ALICE)

    assert "not available" in reply.speech
    agent = conversation.async_get_agent(home.hass, "conversation.voice_id_agent")
    assert agent.supported_languages == "*"
    assert agent.supports_streaming is False


async def test_speaker_conversations_are_dropped_with_the_session(
    home: Home, freezer
) -> None:
    from datetime import timedelta

    from pytest_homeassistant.common import async_fire_time_changed

    await home.say(ALICE)
    agent = conversation.async_get_agent(home.hass, "conversation.voice_id_agent")
    assert agent._exchanges

    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(home.hass)
    await home.hass.async_block_till_done()

    assert not agent._exchanges
