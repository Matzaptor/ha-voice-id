# Requirements

## Wanted

- Recognise who is speaking to a voice satellite and tell the conversation agent, per request.
- Associate voices with Home Assistant persons, **with or without an account**.
- Enroll by talking to the agent: somebody without an account who introduces themselves can be
  recognised later.
- Anyone not recognised is `unknown`.

## Decisions (2026-12-31)

- A new project, written from scratch. No code from existing speaker
  recognition projects by other authors named in [prior-art.md](prior-art.md).
- **Where the engine runs is the installer's choice**: the Home Assistant host, another local
  machine, or the cloud. The community must not be tied to one setup.
- **Consent**: the people concerned know and introduce themselves. If the community wants more
  privacy, make it optional with a sensible default.
- **Voice ID never creates persons**: something else in the home does. Until the person exists,
  the voice is `unknown`.
- The repository is public.

## Constraint

A recognised voice personalises; it never authorises. A recording or a similar voice can pass,
so it must not unlock alarms, gates or account permissions.

## Chosen for 0.1.0, all reversible

| Question | Choice |
|---|---|
| Licence | Apache 2.0 |
| Who may enroll or remove by voice | A recognised or signed-in speaker only themselves; an unknown voice only as a person with no profile and no account (option to widen or turn off) |
| Audio retention | None: only voice embeddings are stored, in Home Assistant |
| Delivering the speaker to the agent | One conversation per speaker. The alternative, a tool the agent calls, keeps one shared conversation but shows everyone's history to whoever speaks next |
| Hardware | Engine on amd64 and arm64; only arm64 has been run by hand |

## Open questions

- Is one conversation per speaker the behaviour the household wants?
