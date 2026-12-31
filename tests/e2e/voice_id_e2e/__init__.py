"""Drive Voice ID inside a real Home Assistant. Used by tests/e2e/run.sh only."""

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .scenarios import async_run

PLATFORMS = [Platform.ASSIST_SATELLITE, Platform.CONVERSATION, Platform.STT]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.async_create_task(
        hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_IMPORT}, data={}
        )
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _start(hass: HomeAssistant) -> None:
        hass.async_create_task(async_run(hass))

    async_at_started(hass, _start)
    return True
