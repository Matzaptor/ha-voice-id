# The same image runs as a Home Assistant add-on and as a plain container.
FROM python:3.15-slim

ARG BUILD_VERSION=0.1.2

# Speaker embedding model, see docs/model.md. The checksum is verified at build time.
ARG MODEL_NAME=3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx
ARG MODEL_SHA256=53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b
# The folder is created first: --chmod would otherwise apply to it too.
WORKDIR /app/models
ADD --checksum=sha256:${MODEL_SHA256} --chmod=444 \
    https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/${MODEL_NAME} \
    /app/models/speaker.onnx

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY engine engine

LABEL org.opencontainers.image.title="Voice ID engine" \
      org.opencontainers.image.source="https://github.com/Matzaptor/ha-voice-id" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${BUILD_VERSION}"

# Starts as root only to read the add-on options, then drops to an unprivileged user.
EXPOSE 8600
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', os.environ.get('VOICE_ID_PORT', '8600')), timeout=4)"
CMD ["python", "-m", "engine"]
