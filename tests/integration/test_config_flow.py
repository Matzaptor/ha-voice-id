"""Setting up, changing and repairing the configuration."""

from custom_components.voice_id.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import API_KEY, Home, make_entry, setup_voice_id

ASSIST = {"stt_entity": "stt.fake", "conversation_agent": "conversation.fake"}


async def test_full_flow(base_home: Home, engine_url: str) -> None:
    hass = base_home.hass
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    for user_input, error in (
        ({"url": "ftp://x"}, "invalid_url"),
        ({"url": "http://127.0.0.1:9"}, "cannot_connect"),
        ({"url": engine_url, "api_key": "wrong"}, "invalid_auth"),
    ):
        flow = await hass.config_entries.flow.async_configure(
            flow["flow_id"], user_input
        )
        assert flow["errors"] == {"base": error}

    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": f" {engine_url}/ ", "api_key": API_KEY}
    )
    assert flow["step_id"] == "assist"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], ASSIST)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": engine_url, "api_key": API_KEY, **ASSIST}
    assert hass.states.get("stt.voice_id_speech_to_text")
    assert hass.states.get("conversation.voice_id_agent")

    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert again["reason"] == "single_instance_allowed"


async def test_reconfigure_refuses_its_own_entities(
    home: Home, engine_url: str
) -> None:
    hass = home.hass
    flow = await home.entry.start_reconfigure_flow(hass)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": engine_url, "api_key": API_KEY}
    )

    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {
            "stt_entity": "stt.voice_id_speech_to_text",
            "conversation_agent": "conversation.fake",
        },
    )
    assert flow["errors"] == {"base": "own_entity"}

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], ASSIST)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"


async def test_reauth(hass: HomeAssistant, base_home: Home, engine_url: str) -> None:
    entry = make_entry(engine_url)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "api_key": "old" * 10}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["step_id"] == "reauth_confirm"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"api_key": "bad"}
    )
    assert flow["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"api_key": API_KEY}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reauth_successful"
    assert entry.data["api_key"] == API_KEY


async def test_options_apply_at_once(base_home: Home, engine_url: str) -> None:
    entry = await setup_voice_id(base_home, engine_url)
    hass = base_home.hass
    await base_home.person("Alice", 1)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "threshold": 0.95,
            "margin": 0.05,
            "min_speech": 3.0,
            "enrollment": "off",
            "enrollment_seconds": 10,
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    await base_home.say(1, seconds=2)
    assert "not recognised" in base_home.agent.turns[0]["system"]
