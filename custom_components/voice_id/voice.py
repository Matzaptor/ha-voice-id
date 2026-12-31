"""The voice of the request being served.

The pipeline runs the speech to text stage and the conversation agent of one request
from the same asyncio task, so a context variable links them, also with several
satellites talking at once. Some Home Assistant versions run the transcription itself
in a child task, whose context changes are lost: the pipeline task therefore puts an
empty slot in the context first, and the transcription fills it.
"""

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass, field

from homeassistant.core import callback
from homeassistant.util.ulid import ulid_now


@dataclass(slots=True)
class Utterance:
    """What is known about the speaker of one spoken request."""

    model: str | None = None
    embedding: tuple[float, ...] | None = None
    voiced: float = 0.0
    person_id: str | None = None
    score: float = 0.0
    # True only when the conversation history belongs to this speaker alone.
    isolated: bool = False
    # Which speaker conversation the wrapper agent sent this request to.
    route_key: str | None = None
    # Name of the person whose registration this sentence completed.
    registered: str | None = None
    id: str = field(default_factory=ulid_now)


@dataclass(slots=True)
class Slot:
    """Where the transcription of one request leaves its voice."""

    owner: asyncio.Task[object] | None
    utterance: Utterance | None = None


VOICE: ContextVar[Slot | None] = ContextVar("voice_id_slot", default=None)


@callback
def async_open_slot() -> Slot:
    """Start a request. Call it in the task that will also run the agent."""
    slot = Slot(asyncio.current_task())
    VOICE.set(slot)
    return slot


def current_utterance() -> Utterance | None:
    """Return the voice of this request, or None for text and finished requests."""
    slot = VOICE.get()
    if slot is None or (slot.owner is not None and slot.owner.done()):
        # A background task started by the request still sees the variable.
        return None
    return slot.utterance
