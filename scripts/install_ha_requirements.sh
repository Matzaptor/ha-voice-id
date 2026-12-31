#!/bin/sh
# Install what the Home Assistant components used by the tests need, at the
# versions of the installed Home Assistant. Usage: scripts/install_ha_requirements.sh
set -eu
constraints=$(python -c 'import pathlib, homeassistant; print(pathlib.Path(homeassistant.__file__).parent / "package_constraints.txt")')
# shellcheck disable=SC2046
pip install $(grep -E '^(gazetteer-matcher|ha-ffmpeg|hassil|home-assistant-intents|mutagen|pymicro-vad|pyspeex-noise)==' "$constraints")
