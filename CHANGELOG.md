# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/); versions follow
[Semantic Versioning](https://semver.org/).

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
