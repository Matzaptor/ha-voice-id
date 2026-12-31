"""Lifecycle, privacy and what administrators can do."""

from typing import Any, cast

import pytest

from custom_components.voice_id.const import DOMAIN
from custom_components.voice_id.diagnostics import async_get_config_entry_diagnostics
from custom_components.voice_id.engine import EngineError
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from ..fake_voice import voice
from .conftest import Home, make_entry, setup_voice_id

STORE = "voice_id.profiles"


async def test_loads_and_passes_speech_when_the_engine_is_down(
    base_home: Home, caplog: pytest.LogCaptureFixture, socket_enabled: None
) -> None:
    await setup_voice_id(base_home, "http://127.0.0.1:9")

    reply = await base_home.say(1)

    assert not reply.errors
    assert reply.speech == "answer 1"
    assert "Voices are not recognised for now" in caplog.text
    # Known to be down since the start: no command waits for it.
    assert base_home.entry.runtime_data.engine_down


async def test_removed_person_loses_their_voice(home: Home) -> None:
    alice = await home.person("Alice", 1)
    bob = await home.person("Bob", 2)

    registry = er.async_get(home.hass)
    registry.async_remove("person.alice")
    await home.hass.async_block_till_done()

    assert home.profiles.person_ids == [bob]
    assert alice != bob


async def test_voices_of_persons_removed_while_stopped_are_purged(
    base_home: Home, engine_url: str, hass_storage: dict
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {
            "profiles": {
                "ghost": {"model": "fake-model", "samples": [voice(1)], "updated": "x"}
            }
        },
    }

    await setup_voice_id(base_home, engine_url)

    assert base_home.profiles.person_ids == []


async def test_removing_the_integration_deletes_every_voice(
    home: Home, hass_storage: dict
) -> None:
    await home.person("Alice", 1)
    assert hass_storage[STORE]["data"]["profiles"]

    await home.hass.config_entries.async_remove(home.entry.entry_id)
    await home.hass.async_block_till_done()

    assert STORE not in hass_storage
    assert "voice_id" not in home.hass.data["assist_speaker_providers"]


async def test_model_change_asks_to_register_again(home: Home) -> None:
    alice = await home.person("Alice")
    await home.profiles.async_add(alice, "older-model", [voice(1)])

    await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done(wait_background_tasks=True)

    assert ir.async_get(home.hass).async_get_issue(DOMAIN, "reenroll")
    await home.say(1)
    assert "not recognised" in home.agent.turns[0]["system"]


async def test_two_voices_too_alike_are_unknown(home: Home) -> None:
    await home.person("Alice", 1)
    await home.person("Twin", 1)

    await home.say(1)

    assert "not recognised" in home.agent.turns[0]["system"]


async def test_actions(
    home: Home, entity_registry: er.EntityRegistry, hass_read_only_user
) -> None:
    hass = home.hass
    alice = await home.person("Alice", 1)
    device_id = "device-of-the-satellite"
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant.common import MockConfigEntry

    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    device_id = (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=other.entry_id, identifiers={("test", "sat")}
        )
        .id
    )
    satellite = entity_registry.async_get_or_create(
        "assist_satellite", "test", "sat", device_id=device_id
    ).entity_id
    loose = entity_registry.async_get_or_create(
        "assist_satellite", "test", "loose"
    ).entity_id

    listed = await hass.services.async_call(
        DOMAIN, "list_profiles", {}, blocking=True, return_response=True
    )
    assert listed
    profiles = cast(list[dict[str, Any]], listed["profiles"])
    assert profiles[0]["name"] == "Alice"
    assert "samples" in profiles[0]

    await hass.services.async_call(
        DOMAIN,
        "start_enrollment",
        {"person": "person.alice", "satellite": satellite},
        blocking=True,
    )
    assert home.entry.runtime_data.enrollment.async_get(device_id).person_id == alice
    await home.say(2, seconds=3, device_id=device_id)
    assert "registering the voice of Alice" in home.agent.turns[0]["text"]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "start_enrollment",
            {"person": "person.alice", "satellite": loose},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "delete_profile", {"person": "person.nobody"}, blocking=True
        )
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "delete_profile",
            {"person": "person.alice"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    await hass.services.async_call(
        DOMAIN, "delete_profile", {"person": "person.alice"}, blocking=True
    )
    assert home.profiles.person_ids == []
    assert home.entry.runtime_data.enrollment.async_get(device_id) is None

    await hass.config_entries.async_unload(home.entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "list_profiles", {}, blocking=True, return_response=True
        )


async def test_diagnostics_hold_no_personal_data(home: Home) -> None:
    alice = await home.person("Alice", 1)

    data = await async_get_config_entry_diagnostics(home.hass, home.entry)

    assert data["profiles"] == [{"model": "fake-model", "samples": 1}]
    text = str(data)
    assert alice not in text
    assert "127.0.0.1" not in text
    assert "kkkk" not in text

    async def _down() -> None:
        raise EngineError("down")

    home.entry.runtime_data.client.info = _down
    data = await async_get_config_entry_diagnostics(home.hass, home.entry)
    assert data["engine"] == {"error": "down"}


async def test_last_speaker_sensor(base_home: Home, engine_url: str) -> None:
    hass = base_home.hass
    entry = make_entry(engine_url)
    registry = er.async_get(hass)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    sensor = "sensor.voice_id_last_speaker"
    assert registry.async_get(sensor).disabled
    assert hass.states.get(sensor) is None

    registry.async_update_entity(sensor, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    alice = await base_home.person("Alice", 1)
    from custom_components.voice_id.recognizer import async_recognise

    from ..fake_voice import tone

    await async_recognise(hass, entry, tone(1))
    await hass.async_block_till_done()

    state = hass.states.get(sensor)
    assert state.state == "Alice"
    assert state.attributes["person_id"] == alice
