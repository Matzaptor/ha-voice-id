# Voice ID

Speaker recognition for Home Assistant Assist: your conversation agent knows who is talking.

> **Test release.** Verified with simulated satellites and public English and Italian
> recordings. Not yet verified with a real satellite microphone: see
> [what is tested](docs/testing.md).

- Recognises [persons](https://www.home-assistant.io/integrations/person/), with or without an
  account. Everyone else is *unknown*.
- People without an account register by talking: *"I am Carol, remember my voice"*. Voice ID
  never creates persons: Carol has to exist in Home Assistant, otherwise the voice stays unknown.
- **Each speaker gets their own conversation** with your agent, so what one person said is not
  shown to the next one.
- You choose where the voice model runs: the Home Assistant host, another machine, or your cloud.
- If recognition fails or the engine is down, voice commands keep working.

A recognised voice **personalises, never authorises**: recordings and similar voices can pass.

## How it works

```
satellite ── audio ──▶ Voice ID speech-to-text ──▶ your speech-to-text
                              │
                              └─▶ Voice ID engine (audio → voice embedding, keeps nothing)
                                        │
        text ──▶ Voice ID agent ──▶ your agent, in the speaker's own conversation
```

Voice ID wraps the speech-to-text engine and the conversation agent you already use.

## Requirements

- Home Assistant 2026.11 or newer.
- A conversation agent other than the built-in one gets the most out of it (for example
  Anthropic, OpenAI or Google) with **Assist** enabled in its options.
- The Voice ID engine, on amd64 or arm64.

## Install

### 1. The engine

Pick one:

- **Add-on (Home Assistant OS):** add `https://github.com/Matzaptor/ha-voice-id` to the add-on
  store repositories, install *Voice ID engine*, set an API key and start it. See
  [its documentation](voice_id_engine/DOCS.md).
- **Docker, on any machine:**

  ```bash
  docker run -d --restart unless-stopped -p 8600:8600 \
    -e VOICE_ID_API_KEY="$(openssl rand -hex 24)" ghcr.io/matzaptor/voice-id-engine:0.1.2
  ```

  Note the key: the integration asks for it (`docker inspect` shows it again).
- **Cloud:** the same image runs on any container service that sets `PORT`, such as Google Cloud
  Run. It is stateless. This has not been tested yet.

The engine needs no storage. Outside your own network use HTTPS.

### 2. The integration

With the Home Assistant
[Marketplace](https://www.home-assistant.io/integrations/marketplace), or [HACS](https://hacs.xyz)
on older versions: add this repository as a custom repository (category *Integration*) and
download **Voice ID**. Or unzip `voice_id.zip` of the release into
`config/custom_components/voice_id`. Restart Home Assistant.

### 3. Set it up

1. **Settings → Devices & services → Add integration → Voice ID.** Enter the engine address and
   key, then choose the speech-to-text engine and the conversation agent to wrap.
2. **Settings → Voice assistants →** your assistant: select **Voice ID Speech-to-text** and
   **Voice ID Agent**.

To go back, select your previous two entries.

## Registering voices

Say to a satellite: *"I am Carol, remember my voice"*, then answer the questions the agent asks:
it asks one easy question after each sentence until it has heard enough, and the satellite keeps
listening. There is nothing to prepare or read aloud.

| Who | How |
|---|---|
| A person without an account | By introducing themselves, once the person exists |
| Someone with an account | From their own app, or an administrator runs `voice_id.start_enrollment` and they say *"remember my voice"* to that satellite |

A signed-in request (the app) counts as the person linked to that account, whatever the voice.
An account with no person, such as one for a shared kiosk tablet, identifies nobody: give such
accounts no person and the voice decides.

A speaker who says only part of a name, such as a first name, is asked which person they mean.

A registered voice can only be extended or deleted by that voice (*"forget my voice"*) or by an
administrator. To let anyone without a profile introduce themselves, change **Who can register**
in the integration options.

Administrator actions: `voice_id.start_enrollment`, `voice_id.delete_profile`,
`voice_id.list_profiles`.

## Options

| Option | Default | Meaning |
|---|---|---|
| Recognition threshold | 0.50 ([benchmark](docs/benchmark.md)) | Higher: fewer mistakes, more *unknown* |
| Margin | 0.05 | Required lead over the second most similar voice |
| Shortest speech | 1.0 s | Shorter commands are *unknown* |
| Who can register | Guests | Guests, anyone without a profile, or nobody |
| Speech needed to register | 8 s | Across at least three sentences |

The disabled diagnostic sensor **Last speaker** shows each result and its score, to tune the
threshold with your own microphone. While the
engine does not answer it keeps the previous result.

## Privacy

Audio is sent to your engine and discarded. Home Assistant stores a few numbers per person (the
voice profile), which are deleted with the person or the integration. See [SECURITY.md](SECURITY.md).

## Limits

- Very short commands cannot be recognised.
- Context does not cross speakers: if you turn on a light and somebody else says *"turn it off"*,
  the agent does not know which one.
- Commands handled locally by Home Assistant (*prefer local intents*) do not reach the agent, so
  its conversation does not contain them.
- Changing the engine's model means registering voices again.

## For other integrations

Who is speaking can be read from another integration without depending on this one:

```python
provider = hass.data.get("assist_speaker_providers", {}).get("voice_id")
speaker = provider(hass, llm_context) if provider else None
# None, or {"person_id": str | None, "confidence": float, "isolated": bool}
```

Call it while a request is being served (building the prompt or running a tool). `isolated` is
true when the conversation history and system prompt belong to that speaker alone: check it
before putting private data in them.

## Licence

Apache 2.0. See [NOTICE](NOTICE) for the model.
