# Test environment for one Home Assistant version: see scripts/test.sh.
FROM python:3.14
ARG PHACC
WORKDIR /deps
COPY requirements_test.txt scripts/install_ha_requirements.sh ./
RUN sed -i "s/^\(pytest-homeassistant\[bluetooth\]\)==.*/\1==$PHACC/" requirements_test.txt \
    && pip install --no-cache-dir -r requirements_test.txt \
    && sh ./install_ha_requirements.sh
ENV COVERAGE_FILE=/tmp/.coverage PYTHONDONTWRITEBYTECODE=1 RUFF_CACHE_DIR=/tmp/ruff
WORKDIR /src
