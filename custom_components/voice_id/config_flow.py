"""Configure Voice ID from the user interface."""

from collections.abc import Mapping
from typing import Any

import probatio
from yarl import URL

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_AGENT,
    CONF_STT_ENTITY,
    DEFAULT_ENROLL_SECONDS,
    DEFAULT_ENROLLMENT,
    DEFAULT_MARGIN,
    DEFAULT_MIN_SPEECH,
    DEFAULT_THRESHOLD,
    DOMAIN,
    ENROLLMENT_EVERYONE,
    ENROLLMENT_GUESTS,
    ENROLLMENT_OFF,
    OPT_ENROLL_SECONDS,
    OPT_ENROLLMENT,
    OPT_MARGIN,
    OPT_MIN_SPEECH,
    OPT_THRESHOLD,
)
from .engine import EngineAuthError, EngineClient, EngineError

_PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
ENGINE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.URL)
        ),
        probatio.Optional(CONF_API_KEY): _PASSWORD,
    }
)


def _number(minimum: float, maximum: float, step: float) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum, max=maximum, step=step, mode=selector.NumberSelectorMode.BOX
        )
    )


OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(OPT_THRESHOLD, default=DEFAULT_THRESHOLD): _number(
            0.1, 0.95, 0.01
        ),
        probatio.Required(OPT_MARGIN, default=DEFAULT_MARGIN): _number(0.0, 0.5, 0.01),
        probatio.Required(OPT_MIN_SPEECH, default=DEFAULT_MIN_SPEECH): _number(
            0.4, 5.0, 0.1
        ),
        probatio.Required(
            OPT_ENROLLMENT, default=DEFAULT_ENROLLMENT
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[ENROLLMENT_GUESTS, ENROLLMENT_EVERYONE, ENROLLMENT_OFF],
                translation_key="enrollment",
            )
        ),
        probatio.Required(OPT_ENROLL_SECONDS, default=DEFAULT_ENROLL_SECONDS): _number(
            4, 30, 1
        ),
    }
)


class VoiceIdConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask where the engine is and what to wrap."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with nothing."""
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> VoiceIdOptionsFlow:
        """Return the options flow."""
        return VoiceIdOptionsFlow()

    async def _async_check_engine(self, url: str, api_key: str | None) -> str | None:
        parsed = URL(url)
        if parsed.scheme not in ("http", "https") or not parsed.host:
            return "invalid_url"
        client = EngineClient(async_get_clientsession(self.hass), url, api_key)
        try:
            await client.info()
        except EngineAuthError:
            return "invalid_auth"
        except EngineError:
            return "cannot_connect"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the engine."""
        return await self._async_step_engine("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the engine or what is wrapped."""
        return await self._async_step_engine("reconfigure", user_input)

    async def _async_step_engine(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            api_key = user_input.get(CONF_API_KEY) or None
            if error := await self._async_check_engine(url, api_key):
                errors["base"] = error
            else:
                self._data = {CONF_URL: url, CONF_API_KEY: api_key}
                return await self.async_step_assist()
        current: Mapping[str, Any] = user_input or (
            self._get_reconfigure_entry().data
            if self.source == SOURCE_RECONFIGURE
            else {}
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(ENGINE_SCHEMA, current),
            errors=errors,
        )

    async def async_step_assist(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which speech to text engine and agent to wrap."""
        errors: dict[str, str] = {}
        if user_input is not None:
            registry = er.async_get(self.hass)
            if any(
                (entity := registry.async_get(value)) and entity.platform == DOMAIN
                for value in user_input.values()
            ):
                errors["base"] = "own_entity"
            else:
                data = {**self._data, **user_input}
                if self.source == SOURCE_RECONFIGURE:
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data=data
                    )
                return self.async_create_entry(title="Voice ID", data=data)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_STT_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="stt")
                ),
                probatio.Required(CONF_AGENT): selector.ConversationAgentSelector(),
            }
        )
        current: Mapping[str, Any] = user_input or (
            self._get_reconfigure_entry().data
            if self.source == SOURCE_RECONFIGURE
            else {}
        )
        return self.async_show_form(
            step_id="assist",
            data_schema=self.add_suggested_values_to_schema(schema, current),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a new key after the engine refused the old one."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check the new key."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            api_key = user_input[CONF_API_KEY]
            if error := await self._async_check_engine(entry.data[CONF_URL], api_key):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: api_key}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_API_KEY): _PASSWORD}),
            errors=errors,
        )


class VoiceIdOptionsFlow(OptionsFlowWithReload):
    """Tune recognition and enrollment."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
