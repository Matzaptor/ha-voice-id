"""Registering and forgetting voices by talking."""

import pytest

from custom_components.voice_id.const import (
    NEXT_SENTENCE,
    OPT_ENROLL_SECONDS,
    OPT_ENROLLMENT,
)
from homeassistant.core import Context

from .conftest import Home, setup_voice_id

ALICE, BOB, GUEST, OTHER = 1, 2, 3, 4
REMEMBER = "voice_id__remember_my_voice"
FORGET = "voice_id__forget_my_voice"
WHO = "voice_id__who_is_speaking"


def results(home: Home) -> list[dict]:
    return [result for turn in home.agent.turns for result in turn["results"]]


async def test_guest_stays_unknown_until_the_person_exists(home: Home) -> None:
    people = set(home.hass.states.async_entity_ids("person"))
    home.agent.calls = [(REMEMBER, {"name": "Carol"})]
    first = await home.say(GUEST, seconds=10)

    assert results(home)[0]["status"] == "refused"
    assert "no person called Carol" in results(home)[0]["reason"]
    assert set(home.hass.states.async_entity_ids("person")) == people

    # Something else in the home adds the person, then the voice can be registered.
    await home.person("Carol")
    home.agent.calls = [(REMEMBER, {"name": "Carol"})]
    await home.say(GUEST, seconds=3, conversation_id=first.conversation_id)

    assert results(home)[1]["status"] == "collecting"
    # Nothing was kept of what they said while they did not exist: one long
    # sentence before and one now do not add up to a profile.
    assert not home.profiles.person_ids


async def test_guest_introduces_themselves(home: Home) -> None:
    await home.person("Carol")
    home.stt.text = "I am Carol, remember my voice"
    home.agent.calls = [(REMEMBER, {"name": "Carol"})]
    first = await home.say(GUEST, seconds=2)

    assert results(home)[0]["status"] == "collecting"
    ours = [
        name for name in home.agent.turns[0]["tools"] if name.startswith("voice_id__")
    ]
    # The speaker is already in the prompt: no tool is needed to ask for it.
    assert ours == [REMEMBER, FORGET]

    for _ in range(3):
        await home.say(GUEST, seconds=3, conversation_id=first.conversation_id)

    carol = home.hass.states.get("person.carol")
    assert carol is not None
    assert home.profiles.has(carol.attributes["id"])
    notes = [turn["text"] for turn in home.agent.turns[1:]]
    assert "still registering the voice of Carol" in notes[0]
    # People do not know what to say: the agent is told to ask them something.
    assert results(home)[0]["instruction"] == NEXT_SENTENCE
    assert NEXT_SENTENCE in notes[0]
    assert "is now registered" in notes[1]
    # The whole registration happens in one conversation, then they are known.
    assert len({turn["conversation_id"] for turn in home.agent.turns[:3]}) == 1
    assert "the person speaking is Carol" in home.agent.turns[3]["system"]


async def test_a_question_keeps_the_satellite_listening(home: Home) -> None:
    await home.person("Carol")
    home.agent.calls = [(REMEMBER, {"name": "Carol"})]
    home.agent.question = True

    first = await home.say(GUEST, seconds=3)
    second = await home.say(GUEST, seconds=3, conversation_id=first.conversation_id)

    assert first.continue_conversation
    assert second.continue_conversation


async def test_another_voice_does_not_get_into_the_profile(home: Home) -> None:
    carol = await home.person("Carol")
    home.agent.calls = [(REMEMBER, {"name": "Carol"})]
    first = await home.say(GUEST, seconds=3)

    await home.say(OTHER, seconds=10, conversation_id=first.conversation_id)

    assert "different voice" in home.agent.turns[1]["text"]
    assert not home.profiles.has(carol)


async def test_cannot_take_a_voice_that_exists(home: Home) -> None:
    await home.person("Alice", ALICE)
    home.agent.calls = [(REMEMBER, {"name": "Alice"})]

    await home.say(GUEST)

    assert "already has a registered voice" in results(home)[0]["reason"]


async def test_recognised_voice_cannot_register_another_name(home: Home) -> None:
    await home.person("Alice", ALICE)
    home.agent.calls = [(REMEMBER, {"name": "Bob"})]

    await home.say(ALICE)

    assert "belongs to Alice" in results(home)[0]["reason"]


async def test_recognised_voice_adds_samples_to_itself(home: Home) -> None:
    alice = await home.person("Alice", ALICE)
    home.agent.calls = [(REMEMBER, {})]
    first = await home.say(ALICE, seconds=3)
    for _ in range(2):
        await home.say(ALICE, seconds=3, conversation_id=first.conversation_id)

    assert home.profiles.summary()[alice]["samples"] == 4


async def test_guest_cannot_claim_a_person_with_an_account(
    home: Home, hass_admin_user
) -> None:
    await home.person("Bob", user_id=hass_admin_user.id)
    home.agent.calls = [(REMEMBER, {"name": "Bob"})]

    await home.say(GUEST)

    assert "has an account" in results(home)[0]["reason"]


async def test_account_holder_registers_from_their_app(
    home: Home, hass_admin_user
) -> None:
    bob = await home.person("Bob", user_id=hass_admin_user.id)
    home.agent.calls = [(REMEMBER, {})]

    await home.say(BOB, device_id=None, context=Context(user_id=hass_admin_user.id))

    assert results(home)[0]["person"] == "Bob"
    session = home.entry.runtime_data.enrollment.async_get(f"user:{hass_admin_user.id}")
    assert session.person_id == bob


@pytest.mark.parametrize(
    ("options", "name", "reason"),
    [
        ({OPT_ENROLLMENT: "off"}, "Carol", "turned off"),
        ({}, "Carol", "no person called"),
        ({}, None, "Ask for their name"),
        ({}, "   ", "Ask for their name"),
    ],
)
async def test_refusals(
    base_home: Home, engine_url: str, options: dict, name: str | None, reason: str
) -> None:
    await setup_voice_id(base_home, engine_url, options=options)
    base_home.agent.calls = [(REMEMBER, {"name": name} if name is not None else {})]

    await base_home.say(GUEST)

    assert reason in results(base_home)[0]["reason"]
    assert base_home.hass.states.async_entity_ids("person") == []


async def test_everyone_policy_and_duplicate_names(
    base_home: Home, engine_url: str, hass_admin_user
) -> None:
    await setup_voice_id(
        base_home,
        engine_url,
        options={OPT_ENROLLMENT: "everyone", OPT_ENROLL_SECONDS: 4},
    )
    await base_home.person("Bob", user_id=hass_admin_user.id)
    base_home.agent.calls = [(REMEMBER, {"name": "bob"})]
    await base_home.say(BOB)
    assert results(base_home)[0]["status"] == "collecting"

    await base_home.person("Sam")
    await base_home.person("Sam")
    base_home.agent.calls = [(REMEMBER, {"name": "Sam"})]
    await base_home.say(GUEST, device_id="other")
    assert "More than one" in results(base_home)[1]["reason"]


async def test_forget_only_your_own_voice(home: Home) -> None:
    alice = await home.person("Alice", ALICE)

    home.agent.calls = [(FORGET, {})]
    await home.say(GUEST)
    assert results(home)[0]["status"] == "refused"
    assert home.profiles.has(alice)

    home.agent.calls = [(FORGET, {})]
    await home.say(ALICE)
    assert results(home)[1] == {"status": "deleted", "person": "Alice"}
    assert not home.profiles.has(alice)


async def test_who_is_speaking_without_the_voice_id_agent(home: Home) -> None:
    from homeassistant.components.assist_pipeline.pipeline import (
        async_get_pipeline,
        async_update_pipeline,
    )

    await home.person("Alice", ALICE)
    await async_update_pipeline(
        home.hass,
        async_get_pipeline(home.hass),
        conversation_engine="conversation.fake",
    )

    home.agent.calls = [(WHO, {})]
    await home.say(ALICE)
    home.agent.calls = [(WHO, {})]
    await home.say(GUEST)

    assert [r["person"] for r in results(home)] == ["Alice", "unknown"]
    assert WHO in home.agent.turns[0]["tools"]

    # Without the agent in front, registering advances by calling the tool again.
    await home.person("Carol")
    for expected in ("collecting", "collecting", "saved"):
        home.agent.calls = [(REMEMBER, {"name": "Carol"})]
        await home.say(GUEST, seconds=3)
        assert home.agent.turns[-1]["results"][0]["status"] == expected


@pytest.mark.parametrize(
    ("existing", "claimed"), [("Alex Smith", "alex"), ("Alex", "Alex Smith")]
)
async def test_a_similar_name_is_offered_not_assumed(
    home: Home, existing: str, claimed: str
) -> None:
    person_id = await home.person(existing)
    await home.person("Robin")
    home.agent.calls = [(REMEMBER, {"name": claimed})]

    await home.say(GUEST, seconds=10)

    assert results(home)[0]["status"] == "refused"
    assert f"there is: {existing}." in results(home)[0]["reason"]
    assert not home.profiles.has(person_id)


async def test_calling_again_after_the_last_sentence_says_saved(home: Home) -> None:
    """A model calls the tool on every answer, also the one that completed it."""
    carol = await home.person("Carol")
    conversation_id = None
    for _ in range(3):
        home.agent.calls = [(REMEMBER, {"name": "Carol"})]
        reply = await home.say(GUEST, seconds=3, conversation_id=conversation_id)
        conversation_id = reply.conversation_id

    assert [r["status"] for r in results(home)] == [
        "collecting",
        "collecting",
        "saved",
    ]
    assert home.profiles.has(carol)
