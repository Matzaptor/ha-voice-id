#!/bin/sh
# Run lint, types and tests against one Home Assistant version, in Docker.
# Usage: scripts/test.sh [pytest-homeassistant version] [command...]
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
version=${1:-$(sed -n 's/^pytest-homeassistant\[bluetooth\]==//p' "$root/requirements_test.txt")}
[ $# -gt 0 ] && shift
image="ha-voice-id-test:$version"
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT
mkdir "$context/scripts"
cp "$root/requirements_test.txt" "$context/"
cp "$root/scripts/install_ha_requirements.sh" "$context/scripts/"
docker build -q --build-arg PHACC="$version" -t "$image" -f "$root/scripts/test.Dockerfile" "$context" >/dev/null
if [ $# -eq 0 ]; then
    set -- sh -c 'ruff check . && ruff format --check . \
        && mypy --cache-dir=/tmp/mypy custom_components/voice_id voice_id_engine/engine tests \
        && pytest -p no:cacheprovider --cov --cov-report=term-missing'
fi
# The sources are mounted read-only and copied: Home Assistant writes next to the
# tests, and nothing must be written into the working tree.
docker run --rm -v "$root:/src:ro" "$image" sh -c \
    'mkdir /tmp/work && cd /src && tar -c --exclude=.venv --exclude=.git . | tar -x -C /tmp/work && cd /tmp/work && exec "$@"' \
    sh "$@"
