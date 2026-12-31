"""What is checked, with real speech and the real engine."""

import asyncio
import json
import os
from pathlib import Path
import random
import traceback

from homeassistant.components.assist_pipeline.pipeline import (
    async_get_pipeline,
    async_update_pipeline,
)
from homeassistant.components.person import async_create_person
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant

REMEMBER = "voice_id__remember_my_voice"


def check(checks: dict, name: str, ok: bool, detail: object = "") -> None:
    checks[name] = {"ok": bool(ok), "detail": str(detail)[:600]}


async def install(hass: HomeAssistant, agent: str) -> None:
    """Configure Voice ID through its own config flow and select it."""
    flow = await hass.config_entries.flow.async_init(
        "voice_id", context={"source": SOURCE_USER}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"url": os.environ["E2E_ENGINE_URL"], "api_key": os.environ["E2E_ENGINE_KEY"]},
    )
    assert flow.get("step_id") == "assist", flow
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"stt_entity": "stt.scripted", "conversation_agent": agent}
    )
    assert flow["type"] == "create_entry", flow
    await hass.async_block_till_done()
    await async_update_pipeline(
        hass,
        async_get_pipeline(hass),
        stt_engine="stt.voice_id_speech_to_text",
        stt_language="en",
        conversation_engine="conversation.voice_id_agent",
        conversation_language="en",
        language="en",
        tts_engine=None,
        tts_language=None,
        tts_voice=None,
        prefer_local_intents=False,
    )


def clips(hass: HomeAssistant) -> dict[str, dict[str, list[bytes]]]:
    root = Path(hass.config.path("audio"))
    return {
        speaker.name: {
            part: [f.read_bytes() for f in sorted((speaker / part).glob("*.pcm"))]
            for part in ("enroll", "test")
        }
        for speaker in sorted(root.iterdir())
    }


async def add_person(hass: HomeAssistant, name: str) -> None:
    """Do what the home does with its own tools: Voice ID never adds persons."""
    await async_create_person(hass, name)
    await hass.async_block_till_done()


async def person_id(hass: HomeAssistant, name: str) -> str:
    await hass.async_block_till_done()
    return next(
        s.attributes["id"] for s in hass.states.async_all("person") if s.name == name
    )


async def scripted(hass: HomeAssistant, checks: dict, audio: dict) -> None:
    from .assist_satellite import SATELLITES
    from .conversation import CALLS, TURNS
    from .stt import ScriptedSpeechToText

    await install(hass, "conversation.scripted")
    kitchen, study = SATELLITES
    a, b, c = audio["a"], audio["b"], audio["c"]
    ids = {}

    # Two guests introduce themselves; the second one on the other satellite.
    for name, speaker, satellite in (("Alice", a, kitchen), ("Bob", b, study)):
        ScriptedSpeechToText.text = f"I am {name}, remember my voice"
        people = len(hass.states.async_all("person"))
        CALLS.append((REMEMBER, {"name": name}))
        await satellite.say(speaker["enroll"][0])
        check(
            checks,
            f"{name}_is_unknown_until_added",
            TURNS[-1]["results"][0]["status"] == "refused"
            and len(hass.states.async_all("person")) == people,
            TURNS[-1]["results"],
        )
        await add_person(hass, name)
        satellite.forget()
        CALLS.append((REMEMBER, {"name": name}))
        start = len(TURNS)
        for clip in speaker["enroll"]:
            await satellite.say(clip)
            if len(TURNS) > start and "is now registered" in TURNS[-1]["text"]:
                break
        ids[name] = await person_id(hass, name)
        first = TURNS[start]
        check(
            checks,
            f"enroll_{name}_started",
            first["results"][0]["status"] in ("collecting", "saved"),
            first["results"],
        )
        check(
            checks,
            f"enroll_{name}_saved",
            first["results"][0]["status"] == "saved"
            or any("is now registered" in t["text"] for t in TURNS[start:]),
            [t["text"] for t in TURNS[start:]],
        )

    ScriptedSpeechToText.text = "turn on the light"
    wrong, rows = 0, []
    speakers: tuple[tuple[str | None, dict], ...] = (
        ("Alice", a),
        ("Bob", b),
        (None, c),
    )
    for label, speaker in speakers:
        for clip in speaker["test"]:
            kitchen.forget()
            await kitchen.say(clip)
            who = TURNS[-1]["who"]
            got = who["person_id"]
            rows.append((label, got, round(who["confidence"], 2)))
            wrong += got is not None and got != ids.get(label or "")
    right = sum(got == ids[label] for label, got, _ in rows if label)
    enrolled = sum(1 for label, _, _ in rows if label)
    check(
        checks,
        "recognises_enrolled_voices",
        right >= enrolled * 0.75,
        f"{right}/{enrolled} {rows}",
    )
    check(checks, "never_names_the_wrong_person", wrong == 0, rows)

    # Same satellite, same conversation, two people.
    kitchen.forget()
    start = len(TURNS)
    ScriptedSpeechToText.text = "alice speaks"
    first = await kitchen.say(a["test"][0])
    ScriptedSpeechToText.text = "bob speaks"
    second = await kitchen.say(b["test"][0])
    alice, bob = TURNS[start:]
    check(
        checks,
        "one_conversation_outside",
        first["conversation_id"] == second["conversation_id"],
    )
    check(
        checks,
        "one_conversation_each",
        alice["conversation_id"] != bob["conversation_id"],
    )
    check(
        checks,
        "prompt_names_the_speaker",
        "Alice" in alice["system"]
        and "Bob" in bob["system"]
        and "Alice" not in bob["system"],
    )
    check(checks, "isolated", alice["who"]["isolated"] and bob["who"]["isolated"])

    # Two satellites talking at once.
    mixed = 0
    total = 0
    random.seed(3)
    for _ in range(6):
        picks = {
            kitchen.entity_id: random.choice(["a", "b"]),
            study.entity_id: random.choice(["a", "b"]),
        }
        for s in SATELLITES:
            s.forget()
        start = len(TURNS)
        await asyncio.gather(
            *(s.say(audio[picks[s.entity_id]]["test"][0]) for s in SATELLITES)
        )
        for turn in TURNS[start:]:
            expected = ids["Alice" if picks[turn["satellite"]] == "a" else "Bob"]
            total += 1
            mixed += turn["who"]["person_id"] not in (expected, None)
    check(
        checks,
        "satellites_at_once_never_swap",
        total == 12 and mixed == 0,
        f"{mixed} swapped of {total}",
    )

    await hass.services.async_call(
        "voice_id", "delete_profile", {"person": "person.bob"}, blocking=True
    )
    kitchen.forget()
    await kitchen.say(b["test"][0])
    check(
        checks,
        "deleted_voice_is_unknown",
        TURNS[-1]["who"]["person_id"] is None,
        TURNS[-1]["who"],
    )


async def async_run(hass: HomeAssistant) -> None:
    checks: dict = {}
    result = {"home_assistant": __version__, "checks": checks}
    try:
        async with asyncio.timeout(float(os.environ.get("E2E_TIMEOUT", "600"))):
            audio = await hass.async_add_executor_job(clips, hass)
            if os.environ.get("ANTHROPIC_API_KEY"):
                from .live import live

                await live(hass, result, audio)
            else:
                await scripted(hass, checks, audio)
    except Exception:
        from .conversation import TURNS

        result["failure"] = traceback.format_exc()
        result["last_turns"] = [
            {k: str(turn[k])[:400] for k in ("text", "who", "results", "tools")}
            for turn in TURNS[-2:]
        ]
    text = json.dumps(result, indent=1)
    await hass.async_add_executor_job(
        Path(hass.config.path("results.json")).write_text, text
    )
    hass.async_create_task(hass.async_stop())
