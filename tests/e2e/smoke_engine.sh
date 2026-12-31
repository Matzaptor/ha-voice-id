#!/bin/sh
# Start the engine image and check that the real model answers. Usage: smoke_engine.sh IMAGE
set -eu
image=$1
name="voice-id-smoke-$$"
docker run -d --rm --name "$name" --network none \
    -e VOICE_ID_API_KEY=smoke-test-key-0123456789 "$image" >/dev/null
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
docker exec -i "$name" python - <<'PY'
import json, random, struct, time, urllib.request

def call(path, data=None):
    request = urllib.request.Request(
        "http://127.0.0.1:8600" + path, data=data,
        headers={"Authorization": "Bearer smoke-test-key-0123456789"},
    )
    return json.load(urllib.request.urlopen(request, timeout=30))

for _ in range(60):
    try:
        info = call("/v1/info")
        break
    except OSError:
        time.sleep(1)
random.seed(1)
pcm = b"".join(struct.pack("<h", random.randint(-6000, 6000)) for _ in range(32000))
start = time.monotonic()
answer = call("/v1/embed", pcm)
assert len(answer["embedding"]) == info["dimension"], answer
assert abs(sum(v * v for v in answer["embedding"]) - 1) < 1e-3
print(info, "embed of 2 s took", round(time.monotonic() - start, 3), "s")
PY
