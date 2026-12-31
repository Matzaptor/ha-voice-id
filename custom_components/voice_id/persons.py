"""Read Home Assistant persons.

Voice ID never creates or changes them: a voice whose person does not exist is unknown.
"""

from dataclasses import dataclass

from homeassistant.components import person
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

MAX_NAME_LENGTH = 60
MAX_CANDIDATES = 5


@dataclass(frozen=True, slots=True)
class Person:
    """A Home Assistant person, with or without an account."""

    id: str
    name: str
    user_id: str | None


@callback
def async_persons(hass: HomeAssistant) -> dict[str, Person]:
    """Return all persons by id."""
    persons: dict[str, Person] = {}
    for state in hass.states.async_all(person.DOMAIN):
        if person_id := state.attributes.get("id"):
            persons[person_id] = Person(
                person_id, clean_name(state.name), state.attributes.get("user_id")
            )
    return persons


@callback
def async_person_exists(hass: HomeAssistant, person_id: str) -> bool:
    """Return whether the person is still registered, even if disabled."""
    registry = er.async_get(hass)
    return (
        registry.async_get_entity_id(person.DOMAIN, person.DOMAIN, person_id)
        is not None
    )


@callback
def async_person_for_user(hass: HomeAssistant, user_id: str | None) -> Person | None:
    """Return the person of a signed in user."""
    if user_id is None:
        return None
    return next((p for p in async_persons(hass).values() if p.user_id == user_id), None)


@callback
def async_find_by_name(hass: HomeAssistant, name: str) -> list[Person]:
    """Return the persons called like this, ignoring case."""
    wanted = clean_name(name).casefold()
    return [p for p in async_persons(hass).values() if p.name.casefold() == wanted]


@callback
def async_similar_names(hass: HomeAssistant, name: str) -> list[str]:
    """Return names of which this is a part, or that are a part of this.

    "Alex" and "Alex Smith" may well be the same person.
    """
    wanted = set(clean_name(name).casefold().split())
    similar = []
    for candidate in async_persons(hass).values():
        words = set(candidate.name.casefold().split())
        if words and wanted and (words <= wanted or wanted <= words):
            similar.append(candidate.name)
    return sorted(similar)[:MAX_CANDIDATES]


def clean_name(name: str) -> str:
    """Make a name safe to show to a language model: one short line."""
    printable = "".join(c if c.isprintable() else " " for c in name)
    return " ".join(printable.split())[:MAX_NAME_LENGTH].strip()
