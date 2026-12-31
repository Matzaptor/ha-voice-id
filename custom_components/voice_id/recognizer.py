"""Turn the audio of a request into who is speaking."""

import asyncio
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    DEFAULT_MARGIN,
    DEFAULT_MIN_SPEECH,
    DEFAULT_THRESHOLD,
    ENGINE_TIMEOUT,
    OPT_MARGIN,
    OPT_MIN_SPEECH,
    OPT_THRESHOLD,
    SIGNAL_UTTERANCE,
)
from .data import VoiceIdConfigEntry
from .engine import EngineError
from .matching import best_match
from .persons import async_persons
from .voice import Utterance

_LOGGER = logging.getLogger(__name__)


async def async_recognise(
    hass: HomeAssistant, entry: VoiceIdConfigEntry, pcm: bytes
) -> Utterance:
    """Recognise a voice. Never fails: a problem only means "unknown"."""
    utterance = Utterance()
    if not pcm:
        return utterance
    try:
        embedding = await entry.runtime_data.client.embed(pcm, ENGINE_TIMEOUT)
    except EngineError as err:
        _LOGGER.warning("Speaker not recognised: %s", err)
        return utterance
    except asyncio.CancelledError:
        raise
    except Exception:
        _LOGGER.exception("Speaker not recognised")
        return utterance

    utterance.model = embedding.model
    utterance.embedding = embedding.vector
    utterance.voiced = embedding.voiced
    options = entry.options
    if embedding.vector is not None and embedding.voiced >= options.get(
        OPT_MIN_SPEECH, DEFAULT_MIN_SPEECH
    ):
        persons = async_persons(hass)
        voices = {
            person_id: voice
            for person_id, voice in entry.runtime_data.profiles.voices(
                embedding.model
            ).items()
            if person_id in persons and len(voice) == len(embedding.vector)
        }
        utterance.person_id, utterance.score = best_match(
            embedding.vector,
            voices,
            options.get(OPT_THRESHOLD, DEFAULT_THRESHOLD),
            options.get(OPT_MARGIN, DEFAULT_MARGIN),
        )
    async_dispatcher_send(hass, f"{SIGNAL_UTTERANCE}_{entry.entry_id}", utterance)
    return utterance
