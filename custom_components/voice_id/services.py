"""Actions for administrators."""

import probatio

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .data import VoiceIdData
from .persons import Person, async_persons

ATTR_PERSON = "person"
ATTR_SATELLITE = "satellite"

SERVICE_START_ENROLLMENT = "start_enrollment"
SERVICE_DELETE_PROFILE = "delete_profile"
SERVICE_LIST_PROFILES = "list_profiles"


def _data(hass: HomeAssistant) -> VoiceIdData:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    data: VoiceIdData = entries[0].runtime_data
    return data


def _person(hass: HomeAssistant, entity_id: str) -> Person:
    state = hass.states.get(entity_id)
    person_id = state.attributes.get("id") if state else None
    if person := async_persons(hass).get(person_id or ""):
        return person
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_person",
        translation_placeholders={"entity_id": entity_id},
    )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions of the integration."""

    async def _start_enrollment(call: ServiceCall) -> None:
        data = _data(hass)
        person = _person(hass, call.data[ATTR_PERSON])
        satellite = er.async_get(hass).async_get(call.data[ATTR_SATELLITE])
        if satellite is None or satellite.device_id is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_satellite"
            )
        data.enrollment.async_open(satellite.device_id, person)

    async def _delete_profile(call: ServiceCall) -> None:
        data = _data(hass)
        person = _person(hass, call.data[ATTR_PERSON])
        data.enrollment.async_cancel(person.id)
        await data.profiles.async_remove(person.id)

    async def _list_profiles(call: ServiceCall) -> ServiceResponse:
        persons = async_persons(hass)
        return {
            "profiles": [
                {
                    "person_id": person_id,
                    "name": persons[person_id].name if person_id in persons else None,
                    **summary,
                }
                for person_id, summary in _data(hass).profiles.summary().items()
            ]
        }

    person_field = {probatio.Required(ATTR_PERSON): cv.entity_domain("person")}
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_START_ENROLLMENT,
        _start_enrollment,
        schema=probatio.Schema(
            {
                **person_field,
                probatio.Required(ATTR_SATELLITE): cv.entity_domain("assist_satellite"),
            }
        ),
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_DELETE_PROFILE,
        _delete_profile,
        schema=probatio.Schema(person_field),
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_LIST_PROFILES,
        _list_profiles,
        schema=probatio.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
