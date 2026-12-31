"""Constants of the Voice ID integration."""

from typing import Final

DOMAIN: Final = "voice_id"

CONF_STT_ENTITY: Final = "stt_entity"
CONF_AGENT: Final = "conversation_agent"

OPT_THRESHOLD: Final = "threshold"
OPT_MARGIN: Final = "margin"
OPT_MIN_SPEECH: Final = "min_speech"
OPT_ENROLLMENT: Final = "enrollment"
OPT_ENROLL_SECONDS: Final = "enrollment_seconds"

ENROLLMENT_OFF: Final = "off"
ENROLLMENT_GUESTS: Final = "guests"
ENROLLMENT_EVERYONE: Final = "everyone"

# Similarity needed to recognise a voice, and lead needed over the second best.
# Measured with the bundled model: see docs/benchmark.md.
DEFAULT_THRESHOLD: Final = 0.50  # chosen from docs/benchmark.md
DEFAULT_MARGIN: Final = 0.05
DEFAULT_MIN_SPEECH: Final = 1.0
DEFAULT_ENROLLMENT: Final = ENROLLMENT_GUESTS
DEFAULT_ENROLL_SECONDS: Final = 8.0
# People do not know what to say: the agent gives them something to answer. A reply
# that ends with a question also keeps the satellite listening.
NEXT_SENTENCE: Final = (
    "Ask them one easy open question about everyday life, a new one each time, that "
    "takes a whole sentence to answer. End your reply with that question and its "
    "question mark. Do not mention numbers or durations. If they want to stop, do not "
    "ask anything."
)

# How long recognition may delay a command after the transcript is ready.
ENGINE_TIMEOUT: Final = 3.0
# How often a silent engine is asked whether it is back.
ENGINE_PROBE_INTERVAL: Final = 10.0

SIGNAL_UTTERANCE: Final = f"{DOMAIN}_utterance"

# Registry read by other integrations that want to know who is speaking.
PROVIDERS_KEY: Final = "assist_speaker_providers"
