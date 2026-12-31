# What is tested

State of release 0.1.2.

## Home Assistant versions

| Version | Role | Unit and integration tests | End to end |
|---|---|---|---|
| 2026.11.0 | minimum | passed | passed |
| 2026.12.4 | stable | passed, with lint and strict typing | passed, also with a real model |
| 2027.1.0b0 | beta | passed | passed |

Home Assistant 2027.1 transcribes in a task separate from the one that runs the agent. The
integration handles both ways; a new pipeline change could break it again, which is what the
weekly beta workflow is for.

## How

- **Tests** (`scripts/test.sh [version]`): the integration inside a test Home Assistant with the
  real pipeline, chat log and LLM tools; a fake speech to text, language model and voice model.
  The engine's HTTP service runs for real with the fake voice model. Coverage is complete.
- **Engine image** (`tests/e2e/smoke_engine.sh IMAGE`): starts the image and computes an
  embedding with the real model.
- **End to end** (`tests/e2e/run.sh VERSION`): the official Home Assistant container, the engine
  image, two satellite entities playing recorded speech (LibriSpeech, English) through the real
  satellite code, a scripted transcript and agent. It checks registration, recognition of
  returning speakers, that nobody is named as somebody else, that two people get two
  conversations, simultaneous requests, and deletion.
- **With a real model** (`tests/e2e/run.sh VERSION --live`, costs money): the same house with the
  Anthropic integration and Claude Haiku 5.5. The model registers two voices by talking, names
  the speaker, does not pass one speaker's words to another, and does not name an unknown voice.
  A run costs about one cent.

## Together with a memory integration

Checked once by hand with [Memory Tree](https://github.com/Matzaptor/ha-memory-tree) 0.1.1, which
reads [who is speaking](../README.md#for-other-integrations), on 2026.12.4 and 2027.1.0b0 with the
real engine, recorded speech and a scripted agent: a speaker saves a private memory and finds it
again; another speaker and an unknown voice neither find it nor see it in their prompt, and an
unknown voice cannot write.

## On a Home Assistant Green

Release 0.1.0 on Home Assistant 2026.12.4 (aarch64): add-on installed from the repository through
the Supervisor, integration installed from the Marketplace, and recorded Italian speech
(VoxForge) sent to a real Assist pipeline with Google Cloud speech to text and the Anthropic
agent. The audio did not come from a satellite's microphone.

- The engine needs 0.2 s for 1 s of speech, 0.34 s for 2.5 s and 0.7 s for 5 s. With the whole
  pipeline, the transcript arrived about 0.1 s later than without Voice ID (median of four).
- Three people registered in turn with three commands each, then spoke sentences from another
  recording session. Two were recognised in all four (scores 0.76 to 0.92). The third was not
  recognised in any (0.31 to 0.36, under the 0.50 threshold). Nobody was ever named as somebody
  else (highest score 0.38).
- With the engine stopped, commands still worked, but the transcript took 3.3 s instead of 0.9 s.
  Fixed in 0.1.1.

Release 0.1.1, updated in place (add-on through the Supervisor, integration from the
Marketplace):

- With the engine stopped, only the first command waited (3.3 s); the following ones took 0.9 s.
  Recognition resumed by itself after the engine was started again.
- Registration and recognition of one speaker gave the same scores as 0.1.0.
- The voice assistant of the house was then moved to the two Voice ID entities and its speech to
  text checked again.

Release 0.1.2: a registration was run through the house's assistant and agent with synthetic
speech (Google Cloud text to speech). The agent asked a new question after each sentence, the
reply asked the satellite to keep listening until the voice was saved, then confirmed and
stopped. A physical satellite was not part of the test.

## Not tested

- A real satellite and its microphone, in a real room: accuracy figures come from
  [recordings](benchmark.md).
- The engine on amd64 by hand (CI builds it and runs the smoke test) and on a cloud service.
- Voice from the companion app.
- Agents other than Anthropic.
- Several people talking over each other in one command.
