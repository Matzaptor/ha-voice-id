#!/bin/sh
# End to end: real engine image, real Home Assistant container, real speech.
# Usage: tests/e2e/run.sh HA_VERSION [--live]
#
# AUDIO_DIR must hold the output of prepare_audio.py. With --live a real Claude
# model answers (it costs money): ANTHROPIC_API_KEY must be in the environment.
# Without it the containers have no access to anything outside their network.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
version=$1
live=${2:-}
audio=${AUDIO_DIR:-$HOME/.cache/ha-voice-id-bench/e2e-audio}
output=${OUTPUT_DIR:-$HOME/.cache/ha-voice-id-bench/e2e}
id="voice-id-e2e-$$"
key=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
image="ghcr.io/home-assistant/home-assistant:$version"
config=$(mktemp -d)

cleanup() {
    docker rm -f "$id-ha" "$id-engine" >/dev/null 2>&1 || true
    docker network rm "$id" >/dev/null 2>&1 || true
    rm -rf "$config"
}
trap cleanup EXIT

docker build -q -t voice-id-engine:e2e "$root/voice_id_engine" >/dev/null
if [ "$live" = "--live" ]; then
    : "${ANTHROPIC_API_KEY:?needed with --live}"
    docker network create "$id" >/dev/null
    set -- -e ANTHROPIC_API_KEY
else
    docker network create --internal "$id" >/dev/null
    set --
fi

mkdir -p "$config/custom_components" "$output"
cp -r "$root/custom_components/voice_id" "$root/tests/e2e/voice_id_e2e" "$config/custom_components/"
cp -r "$audio" "$config/audio"
find "$config" -name __pycache__ -prune -exec rm -rf {} +
printf 'homeassistant:\n  language: en\nvoice_id_e2e:\nlogger:\n  default: warning\n' >"$config/configuration.yaml"

docker run -d --name "$id-engine" --network "$id" -e VOICE_ID_API_KEY="$key" voice-id-engine:e2e >/dev/null
docker create --name "$id-ha" --network "$id" --memory 1800m \
    -e E2E_ENGINE_URL="http://$id-engine:8600" -e E2E_ENGINE_KEY="$key" "$@" \
    --entrypoint python3 "$image" -m homeassistant --config /config --skip-pip >/dev/null
docker cp "$config/." "$id-ha:/config"
log="$output/$version${live:+-live}.log"
timeout 900 docker start -a "$id-ha" >"$log" 2>&1 || echo "Home Assistant exit $?"
result="$output/$version${live:+-live}.json"
rm -f "$result"
docker cp "$id-ha:/config/results.json" "$result"
python3 -I - "$result" <<'PY'
import json, sys

result = json.load(open(sys.argv[1]))
print("Home Assistant", result["home_assistant"])
for name, check in result["checks"].items():
    print(("PASS " if check["ok"] else "FAIL ") + name, "" if check["ok"] else check["detail"])
for key, value in result.items():
    if key not in ("home_assistant", "checks"):
        print(key, value)
sys.exit(bool(result.get("failure")) or not result["checks"] or not all(c["ok"] for c in result["checks"].values()))
PY
