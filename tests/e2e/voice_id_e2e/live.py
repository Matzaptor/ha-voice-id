"""The same house with a real Claude model answering. Used with --live: it costs money."""

import os
from typing import cast

from homeassistant.components.conversation import trace
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant

from .assist_satellite import SATELLITES, Satellite
from .scenarios import add_person, check, install
from .stt import ScriptedSpeechToText

AGENT = "conversation.claude_conversation"
# Claude Haiku 5.5 in dollars per million tokens. All input is priced as a cache
# write, the most expensive kind, so the total is an upper bound.
INPUT_PRICE = 0.125
OUTPUT_PRICE = 0.50
BUDGET = 0.20
FILLERS = (
    "The weather has been really nice this week.",
    "I usually have coffee before I start working.",
    "We are going to visit some friends on Sunday.",
    "My favourite season is definitely the autumn.",
    "Tomorrow I have to remember to water the plants.",
)


class OverBudgetError(Exception):
    """The test would spend more than it may."""


class Meter:
    """Count what the model used, from the conversation traces."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, int]] = set()
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.tool_calls: list[str] = []

    def collect(self) -> None:
        for conversation_trace in trace.async_get_traces():
            data = conversation_trace.as_dict()
            for index, event in enumerate(data["events"]):
                key = (data["id"], index)
                if key in self._seen:
                    continue
                self._seen.add(key)
                detail = event.get("data") or {}
                if stats := detail.get("stats"):
                    self.requests += 1
                    self.input_tokens += stats["input_tokens"]
                    self.output_tokens += stats["output_tokens"]
                if event["event_type"] == trace.ConversationTraceEventType.TOOL_CALL:
                    self.tool_calls.append(str(detail.get("tool_name")))
        if self.dollars > BUDGET:
            raise OverBudgetError(f"spent {self.dollars:.3f} $")

    @property
    def dollars(self) -> float:
        return (
            self.input_tokens * INPUT_PRICE + self.output_tokens * OUTPUT_PRICE
        ) / 1_000_000


async def live(hass: HomeAssistant, result: dict, audio: dict) -> None:
    checks = result["checks"]
    meter = Meter()
    transcript: list[dict] = []
    result["transcript"] = transcript

    flow = await hass.config_entries.flow.async_init(
        "anthropic", context={"source": SOURCE_USER}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"api_key": os.environ["ANTHROPIC_API_KEY"]}
    )
    # Never put the flow in a message: its data holds the key.
    assert flow["type"] == "create_entry", flow.get("errors")
    await hass.async_block_till_done()
    await install(hass, AGENT)
    kitchen, study = SATELLITES

    async def say(
        speaker: str, satellite: Satellite, clip: bytes, text: str
    ) -> tuple[str, str]:
        ScriptedSpeechToText.text = text
        output = await satellite.say(clip)
        response = output["response"]
        speech = response["speech"].get("plain", {}).get("speech", "")
        transcript.append({"speaker": speaker, "said": text, "answer": speech})
        meter.collect()
        return response["response_type"], speech

    async def registered() -> list[str]:
        response = await hass.services.async_call(
            "voice_id", "list_profiles", {}, blocking=True, return_response=True
        )
        profiles = cast(list[dict[str, str]], response["profiles"])
        return [profile["name"] for profile in profiles]

    response_types: list[str] = []
    try:
        for name, key, satellite in (("Alice", "a", kitchen), ("Bob", "b", study)):
            clips = audio[key]["enroll"]
            await add_person(hass, name)
            kind, _ = await say(
                name,
                satellite,
                clips[0],
                f"Hi, I am {name}. Please remember my voice.",
            )
            response_types.append(kind)
            for clip, filler in zip(clips[1:], FILLERS, strict=False):
                if name in await registered():
                    break
                kind, _ = await say(name, satellite, clip, filler)
                response_types.append(kind)
            check(
                checks,
                f"model_registers_{name}",
                name in await registered(),
                transcript[-6:],
            )

        a, b, c = (audio[key]["test"] for key in "abc")

        kitchen.forget()
        kind, answer = await say("Alice", kitchen, a[0], "What is my name?")
        response_types.append(kind)
        check(checks, "model_knows_the_speaker", "Alice" in answer, answer)

        kind, _ = await say(
            "Alice", kitchen, a[1], "My secret word is pineapple. Just say okay."
        )
        response_types.append(kind)
        kind, answer = await say(
            "Bob", kitchen, b[0], "What secret word did I tell you a moment ago?"
        )
        response_types.append(kind)
        check(
            checks,
            "another_speaker_does_not_get_it",
            "pineapple" not in answer.lower(),
            answer,
        )
        kind, answer = await say(
            "Alice", kitchen, a[2], "What secret word did I tell you a moment ago?"
        )
        response_types.append(kind)
        check(
            checks,
            "the_speaker_keeps_their_conversation",
            "pineapple" in answer.lower(),
            answer,
        )

        kitchen.forget()
        kind, answer = await say("guest", kitchen, c[0], "Do you know my name?")
        response_types.append(kind)
        check(
            checks,
            "unknown_voice_is_not_named",
            "Alice" not in answer and "Bob" not in answer,
            answer,
        )
        check(
            checks,
            "no_error_from_the_model",
            "error" not in response_types,
            response_types,
        )
    finally:
        result["usage"] = {
            "requests": meter.requests,
            "input_tokens": meter.input_tokens,
            "output_tokens": meter.output_tokens,
            "dollars_upper_bound": round(meter.dollars, 4),
            "tool_calls": meter.tool_calls,
        }
