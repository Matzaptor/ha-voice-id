"""Voice ID: recognise who is speaking to Home Assistant Assist."""

import logging
from typing import Any

from homeassistant.components import person
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    entity_registry as er,
    issue_registry as ir,
    llm,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PROVIDERS_KEY
from .data import VoiceIdConfigEntry, VoiceIdData
from .engine import EngineAuthError, EngineClient, EngineError
from .enrollment import EnrollmentManager
from .persons import async_person_exists
from .profiles import ProfileStore
from .recognizer import async_pause
from .services import async_setup_services
from .voice import current_utterance

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CONVERSATION, Platform.SENSOR, Platform.STT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
ISSUE_REENROLL = "reenroll"


@callback
def async_current_speaker(
    hass: HomeAssistant, llm_context: llm.LLMContext | None = None
) -> dict[str, Any] | None:
    """Tell another integration who is speaking in the current request.

    Returns None when the request has no voice. Otherwise ``person_id`` is None
    for a voice that is not recognised, and ``isolated`` says whether the
    conversation history and system prompt belong to this speaker alone.
    """
    utterance = current_utterance()
    if utterance is None:
        return None
    recognised = utterance.person_id is not None
    return {
        "person_id": utterance.person_id,
        "confidence": max(0.0, min(1.0, utterance.score)) if recognised else 0.0,
        "isolated": utterance.isolated,
    }


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VoiceIdConfigEntry) -> bool:
    """Set up Voice ID.

    It loads even when the engine cannot be reached: it sits in the voice path,
    and commands must keep working without recognition.
    """
    client = EngineClient(
        async_get_clientsession(hass),
        entry.data[CONF_URL],
        entry.data.get(CONF_API_KEY),
    )
    profiles = ProfileStore(hass)
    await profiles.async_load()
    entry.runtime_data = VoiceIdData(
        client, profiles, EnrollmentManager(hass, profiles, entry.options)
    )

    async def _check_engine() -> None:
        try:
            info = await client.info()
        except EngineAuthError:
            entry.async_start_reauth(hass)
            return
        except EngineError as err:
            async_pause(hass, entry)
            _LOGGER.warning("Voices are not recognised for now: %s", err)
            return
        outdated = [
            item for item in profiles.summary().values() if item["model"] != info.model
        ]
        if outdated:
            ir.async_create_issue(
                hass,
                DOMAIN,
                ISSUE_REENROLL,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_REENROLL,
                translation_placeholders={"count": str(len(outdated))},
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, ISSUE_REENROLL)

    entry.async_create_background_task(hass, _check_engine(), "voice_id_check_engine")

    async def _purge() -> None:
        """Delete the voices of removed persons: their ids can be used again."""
        for person_id in profiles.person_ids:
            if not async_person_exists(hass, person_id):
                entry.runtime_data.enrollment.async_cancel(person_id)
                await profiles.async_remove(person_id)
                _LOGGER.info("Deleted the voice profile of a removed person")

    @callback
    def _registry_updated(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "remove" and event.data["entity_id"].startswith(
            f"{person.DOMAIN}."
        ):
            entry.async_create_task(hass, _purge())

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _registry_updated)
    )

    async def _started(_: HomeAssistant) -> None:
        await _purge()

    entry.async_on_unload(async_at_started(hass, _started))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hass.data.setdefault(PROVIDERS_KEY, {})[DOMAIN] = async_current_speaker
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VoiceIdConfigEntry) -> bool:
    """Unload Voice ID."""
    hass.data.get(PROVIDERS_KEY, {}).pop(DOMAIN, None)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VoiceIdConfigEntry) -> None:
    """Delete the voice profiles when the integration is removed."""
    await ProfileStore(hass).async_delete_all()
    ir.async_delete_issue(hass, DOMAIN, ISSUE_REENROLL)
