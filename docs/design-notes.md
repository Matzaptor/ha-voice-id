# Design notes

## Home Assistant facts

Read from the Home Assistant core 2026.12.4 source on 2026-12-31. The points under
[Feasibility results](#feasibility-results) were also run on that version.

- The conversation agent receives text only. Audio has to be taken at the STT stage, for example
  by an STT entity that wraps the installer's real one.
- STT entity: `async_process_audio_stream(metadata, stream)`. `SpeechMetadata` carries language,
  format, codec, bit rate, sample rate and channels: **no device, satellite or user**.
- `ConversationInput` carries `text`, `context`, `conversation_id`, `device_id`, `satellite_id`,
  `language`, `agent_id`, `extra_system_prompt`.
- STT entities can yield `PartialSpeechResult(text, speaker_id)`, but the pipeline asks only for
  the final `SpeechResult`, which has no speaker. Watch this: core may grow native support.
  [Architecture discussion #1223](https://github.com/home-assistant/architecture/discussions/1223)
  (speech processors, including speaker recognition) was closed in November 2025: no more pipeline
  complexity for now.
- A voice satellite request has no signed-in user.
- STT and intent stages are awaited one after the other in the same task, one task per run. LLM
  tool calls run in child tasks, which copy the context.
- A satellite reuses its conversation across wake words until it times out (5 minutes), so one
  conversation can contain several speakers.
- With an LLM API selected, `ChatLog.async_provide_llm_data` does **not** rebuild the system prompt
  or the API prompt on later turns unless agent, user, device, API list or `extra_system_prompt`
  change. The speaker is not part of that key.
- The pipeline's `extra_system_prompt` comes from the satellite; the STT stage cannot set it.
- With `prefer_local_intents`, locally handled sentences and sentence triggers never reach the agent.
- Person ids are the slug of the first name, survive renames, and **can be reused** after a person
  is deleted.
- Person entity aliases are used as notes by some setups: do not store our data there.

## Feasibility results

2026-12-31, Home Assistant 2026.12.4 in a throwaway container without network. Real
`assist_satellite` entities, pipeline, `ChatLog` and `llm.API`; **fake** STT, speaker recognition
and language model. Three identical runs.

- A context variable set by an STT wrapper reaches the agent's tools: 1200 turns from two
  satellites talking at once, none wrong. A global variable used as negative control was wrong 282
  times, so the runs did interleave.
- Second speaker in the same conversation, one shared agent: the tool returns the new speaker, but
  the system prompt still names the first one and the first one's tool results stay in the history.
- Wrapper agent with one conversation per speaker: each had its own history and system prompt,
  switching back resumed the right one, and response deltas still reached the pipeline.

Not tested: a real model, the Anthropic integration, a real satellite or STT, voice from the app.

## Delivering the name

The system prompt, tools and earlier messages of a conversation must not change. On Anthropic
models with preserved thinking a change fails the
[prefix check](https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks)
(possibly a 400 error on Haiku 5.5, the integration default).

**Built in 0.1.0: a wrapper agent with one conversation per speaker**, the name given in a constant
`extra_system_prompt`.

| Candidate | For | Against |
|---|---|---|
| **Conversation per speaker** | Nothing leaks between speakers; prompt stable; no extra round trip | Intrusive; context does not cross speakers |
| LLM tool | Public extension point, small | Model must call it; round trip; earlier speakers' data stays visible |
| Change in core | Clean | Not available |

What the wrapper does about its costs:

- merges the incoming `extra_system_prompt` with its own;
- copies what was said before anyone spoke (`assist_satellite.start_conversation`) into the
  speaker's conversation;
- mirrors the wrapped agent's features, streaming and languages;
- keeps a short reply ("yes") to a question in the conversation that asked it, without treating
  the reply as identified;
- locally handled commands are still missing from the inner history.

## How the hard points are handled

- **Fail open**: recognition never raises and has a timeout; the transcript is untouched.
- **Profile lifecycle**: profiles are deleted with their person, at runtime and at start.
- **Model changes**: the engine identifies the model by the content of its file; Home Assistant
  then asks to register again.
- **Short commands**: under one second of speech is `unknown`.
- **Latency**: recognition runs while the STT transcribes.

## Contract with the memory project

No imports between the projects. A provider is published in
`hass.data["assist_speaker_providers"]["voice_id"]`:

```python
provider(hass, llm_context) -> {"person_id": str | None, "confidence": float, "isolated": bool} | None
```

- `None`: not a spoken request. `person_id` `None`: unknown voice.
- `isolated`: the history and system prompt of this conversation belong to that speaker alone.
  `False` when the wrapper agent is not in use and on an inherited short reply.
- The API prompt is built once per conversation, so private data must also be checked at every
  tool call.
- The person id is subject to the reuse noted above.
