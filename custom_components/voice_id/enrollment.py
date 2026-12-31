"""Collect voice samples, and decide whose voice may be registered."""

from collections.abc import Mapping
from dataclasses import dataclass, field
import time
from typing import Any

from homeassistant.core import HomeAssistant, callback

from .const import (
    DEFAULT_ENROLL_SECONDS,
    DEFAULT_ENROLLMENT,
    DEFAULT_THRESHOLD,
    ENROLLMENT_GUESTS,
    ENROLLMENT_OFF,
    OPT_ENROLL_SECONDS,
    OPT_ENROLLMENT,
    OPT_THRESHOLD,
)
from .matching import centroid, normalise, similarity
from .persons import (
    Person,
    async_find_by_name,
    async_person_for_user,
    async_persons,
    async_similar_names,
    clean_name,
)
from .profiles import ProfileStore
from .voice import Utterance

# A profile built from one sentence recognises that sentence, not the person.
MIN_SAMPLES = 3
MIN_SAMPLE_SECONDS = 0.8
SESSION_TIMEOUT = 180.0


class EnrollmentError(Exception):
    """The voice must not be registered. The message is meant for the agent."""


@dataclass(slots=True)
class Session:
    """Samples being collected for one person."""

    person_id: str
    name: str
    needed: float
    route_key: str | None = None
    model: str | None = None
    samples: list[tuple[float, ...]] = field(default_factory=list)
    seconds: float = 0.0
    seen: set[str] = field(default_factory=set)
    expires: float = 0.0


@dataclass(frozen=True, slots=True)
class Progress:
    """Where an enrollment stands after a sentence."""

    name: str
    saved: bool
    accepted: bool
    seconds: float
    needed: float
    samples: int
    reason: str | None = None


class EnrollmentManager:
    """Open enrollments, one per device."""

    def __init__(
        self, hass: HomeAssistant, profiles: ProfileStore, options: Mapping[str, Any]
    ) -> None:
        """Keep the policy and the storage."""
        self.hass = hass
        self._profiles = profiles
        self._options = options
        self._sessions: dict[str, Session] = {}

    @callback
    def async_get(self, key: str) -> Session | None:
        """Return the open enrollment of a device."""
        session = self._sessions.get(key)
        if session is not None and session.expires < time.monotonic():
            del self._sessions[key]
            return None
        return session

    @callback
    def async_open(
        self, key: str, person: Person, route_key: str | None = None
    ) -> Session:
        """Start collecting the voice of a person on a device."""
        session = Session(
            person_id=person.id,
            name=person.name,
            needed=float(self._options.get(OPT_ENROLL_SECONDS, DEFAULT_ENROLL_SECONDS)),
            route_key=route_key,
            expires=time.monotonic() + SESSION_TIMEOUT,
        )
        self._sessions[key] = session
        return session

    @callback
    def async_cancel(self, person_id: str) -> None:
        """Forget every open enrollment of a person."""
        for key, session in list(self._sessions.items()):
            if session.person_id == person_id:
                del self._sessions[key]

    async def async_add(
        self, key: str, session: Session, utterance: Utterance
    ) -> Progress:
        """Add a sentence to an enrollment, and save the profile when complete."""
        reason = None
        if utterance.id in session.seen:
            reason = "already counted"
        elif utterance.embedding is None or utterance.voiced < MIN_SAMPLE_SECONDS:
            reason = "too short"
        elif utterance.model is None or (
            session.model is not None and utterance.model != session.model
        ):
            reason = "the recognition model changed"
        else:
            sample = normalise(utterance.embedding)
            threshold = float(self._options.get(OPT_THRESHOLD, DEFAULT_THRESHOLD))
            # Somebody else talking in the room must not end up in the profile.
            if (
                session.samples
                and similarity(sample, centroid(session.samples)) < threshold
            ):
                reason = "it sounds like a different voice"
            else:
                session.seen.add(utterance.id)
                session.model = utterance.model
                session.samples.append(sample)
                session.seconds += utterance.voiced
                session.expires = time.monotonic() + SESSION_TIMEOUT

        saved = (
            len(session.samples) >= MIN_SAMPLES and session.seconds >= session.needed
        )
        if saved and session.model is not None:
            self._sessions.pop(key, None)
            utterance.registered = session.name
            await self._profiles.async_add(
                session.person_id, session.model, session.samples
            )
        return Progress(
            name=session.name,
            saved=saved,
            accepted=reason is None,
            seconds=round(session.seconds, 1),
            needed=session.needed,
            samples=len(session.samples),
            reason=reason,
        )

    @callback
    def async_target(
        self, utterance: Utterance, name: str | None, user_id: str | None
    ) -> Person:
        """Return whose profile this voice may be added to.

        A signed in user and a recognised voice can only add to themselves. An
        unknown voice can introduce itself only as somebody with no profile.
        """
        policy = self._options.get(OPT_ENROLLMENT, DEFAULT_ENROLLMENT)
        if policy == ENROLLMENT_OFF:
            raise EnrollmentError("Registering voices by talking is turned off.")
        name = clean_name(name or "")

        own = async_person_for_user(self.hass, user_id)
        if own is None and utterance.person_id is not None:
            own = async_persons(self.hass).get(utterance.person_id)
        if own is not None:
            if name and name.casefold() != own.name.casefold():
                raise EnrollmentError(
                    f"This voice belongs to {own.name}: it cannot be registered as {name}."
                )
            return own

        if not name:
            raise EnrollmentError("Ask for their name, then call again with it.")
        matches = async_find_by_name(self.hass, name)
        if len(matches) > 1:
            raise EnrollmentError(
                f"More than one person is called {name}: an administrator has to do it."
            )
        if matches:
            person = matches[0]
            if self._profiles.has(person.id):
                raise EnrollmentError(
                    f"{person.name} already has a registered voice. Only that voice or "
                    "an administrator can change it."
                )
            if person.user_id is not None and policy == ENROLLMENT_GUESTS:
                raise EnrollmentError(
                    f"{person.name} has an account: they can do it from their own app, "
                    "or an administrator can start it for them."
                )
            return person
        if similar := async_similar_names(self.hass, name):
            raise EnrollmentError(
                f"Nobody is called exactly {name}, but there is: {', '.join(similar)}. "
                "Ask whether they are one of these and call again with that full name. "
                "If they are somebody else, they have to be added first."
            )
        raise EnrollmentError(
            f"There is no person called {name}. Voice ID does not add persons: they "
            "have to be added to Home Assistant first, then call this again. Until "
            "then this voice stays unknown."
        )
