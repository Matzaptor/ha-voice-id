# What is tested

State of release 0.1.0.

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

## Not tested

- A real satellite and its microphone, in a real room: accuracy figures come from
  [recordings](benchmark.md).
- A real speech to text engine.
- Latency on Home Assistant hardware such as the Green.
- The add-on installed through the Supervisor.
- The engine on amd64 by hand (CI builds it and runs the smoke test) and on a cloud service.
- Voice from the companion app.
- Agents other than Anthropic.
- Several people talking over each other in one command.
