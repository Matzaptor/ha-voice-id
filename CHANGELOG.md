# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/); versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.2]

### Changed

- While registering a voice the agent asks an easy question after each sentence, so nobody has to
  think of what to say, and the satellite keeps listening without the wake word.

## [0.1.1]

### Fixed

- With the engine stopped or unreachable every voice command waited a few seconds for it. After
  a failure commands no longer wait: the engine is checked every 10 seconds on the side and
  recognition resumes when it answers.
- Only the first 15 seconds of a command are analysed, so that long ones do not time out.

## [0.1.0]

First test release.

- Speech-to-text wrapper that recognises the speaker while your engine transcribes.
- Conversation agent wrapper with one conversation per speaker.
- Registration by talking, with rules on who may register whom; forgetting by talking.
- Persons with and without account; unknown voices stay unknown. Persons are never created by
  Voice ID.
- Stateless engine (Docker image and Home Assistant add-on) for amd64 and arm64.
- Actions to start a registration, delete and list voices; diagnostic sensor.
- English and Italian.
