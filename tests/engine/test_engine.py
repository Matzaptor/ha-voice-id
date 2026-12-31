"""The engine: audio handling, settings, HTTP API and model wrapper."""

import json
from pathlib import Path
import sys
import types

from aiohttp.test_utils import TestClient, TestServer
import numpy as np
import pytest

from engine import __main__ as main_module
from engine.audio import pcm_to_float, voiced
from engine.config import ConfigError, load
from engine.model import SherpaEmbedder
from engine.server import MAX_BODY, create_app

from ..fake_voice import FakeEmbedder, tone, voice

KEY = "secret-" * 4


def _speech(seconds: float, level: float = 0.2) -> np.ndarray:
    rng = np.random.default_rng(1)
    return (rng.standard_normal(int(seconds * 16000)) * level).astype(np.float32)


def test_silence_is_removed() -> None:
    quiet = _speech(1, 0.001)
    clip = np.concatenate([quiet, _speech(1), quiet])

    kept = len(voiced(clip)) / 16000

    assert 1.0 <= kept < 1.5


def test_nothing_but_silence() -> None:
    assert len(voiced(np.zeros(16000, dtype=np.float32))) == 0
    assert len(voiced(np.zeros(10, dtype=np.float32))) == 0


def test_speech_without_pauses_is_kept() -> None:
    assert len(voiced(_speech(2))) == 32000


def test_pcm_with_an_odd_length() -> None:
    assert pcm_to_float(b"\x00\x40\x01").tolist() == [0.5]


def test_config_from_the_environment(tmp_path: Path) -> None:
    config = load(
        {"VOICE_ID_API_KEY": KEY, "PORT": "9000", "VOICE_ID_THREADS": "0"},
        tmp_path / "no",
    )

    assert (config.api_key, config.port, config.threads) == (KEY, 9000, 1)


def test_config_from_add_on_options(tmp_path: Path) -> None:
    options = tmp_path / "options.json"
    options.write_text(json.dumps({"api_key": KEY}))

    assert load({"VOICE_ID_API_KEY": "ignored-value-ignored"}, options).api_key == KEY


@pytest.mark.parametrize("env", [{}, {"VOICE_ID_API_KEY": "short"}])
def test_config_needs_a_real_key(env: dict, tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load(env, tmp_path / "no")


def test_anonymous_must_be_explicit(tmp_path: Path) -> None:
    assert load({"VOICE_ID_ALLOW_ANONYMOUS": "true"}, tmp_path / "no").api_key is None


async def _client(api_key: str | None = KEY) -> TestClient:
    client = TestClient(
        TestServer(create_app(FakeEmbedder(), api_key), host="127.0.0.1")
    )
    await client.start_server()
    return client


async def test_api(socket_enabled: None) -> None:
    client = await _client()
    auth = {"Authorization": f"Bearer {KEY}"}
    try:
        assert (await client.get("/health")).status == 200
        assert (await client.get("/v1/info")).status == 401
        assert (
            await client.get("/v1/info", headers={"Authorization": "Bearer no"})
        ).status == 401
        info = await (await client.get("/v1/info", headers=auth)).json()
        assert info["model"] == "fake-model"
        assert info["dimension"] == 8

        answer = await (
            await client.post("/v1/embed", data=tone(3), headers=auth)
        ).json()
        assert answer["embedding"] == pytest.approx(voice(3))
        assert answer["voiced"] == answer["duration"] == 2.0

        for quiet in (tone(0), tone(3, 0.2)):
            answer = await (
                await client.post("/v1/embed", data=quiet, headers=auth)
            ).json()
            assert answer["embedding"] is None

        for bad in (b"", b"abc"):
            assert (
                await client.post("/v1/embed", data=bad, headers=auth)
            ).status == 400
        big = await client.post("/v1/embed", data=b"\0" * (MAX_BODY + 2), headers=auth)
        assert big.status == 413
    finally:
        await client.close()


async def test_anonymous_api(socket_enabled: None) -> None:
    client = await _client(None)
    try:
        assert (await client.get("/v1/info")).status == 200
    finally:
        await client.close()


def _fake_sherpa(
    monkeypatch: pytest.MonkeyPatch, *, valid: bool, vector: list[float]
) -> None:
    class _Stream:
        def accept_waveform(self, rate: int, samples: np.ndarray) -> None:
            assert rate == 16000

        def input_finished(self) -> None:
            pass

    class _Extractor:
        dim = len(vector)

        def __init__(self, config: object) -> None:
            pass

        def create_stream(self) -> _Stream:
            return _Stream()

        def compute(self, stream: _Stream) -> list[float]:
            return vector

    module = types.SimpleNamespace(
        SpeakerEmbeddingExtractorConfig=lambda **kwargs: types.SimpleNamespace(
            validate=lambda: valid
        ),
        SpeakerEmbeddingExtractor=_Extractor,
    )
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module)


def test_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _fake_sherpa(monkeypatch, valid=True, vector=[3.0, 4.0])

    model = tmp_path / "speaker.onnx"
    model.write_bytes(b"first model")

    embedder = SherpaEmbedder(model, threads=1)

    assert (embedder.model_id, embedder.dimension) == ("89483651baf31433", 2)
    assert embedder.embed(np.zeros(16000, dtype=np.float32)) == [0.6, 0.8]

    # The same file name with another model is another model.
    model.write_bytes(b"second model")
    assert SherpaEmbedder(model, threads=1).model_id != embedder.model_id


def test_model_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    model = tmp_path / "x.onnx"
    model.write_bytes(b"model")
    _fake_sherpa(monkeypatch, valid=False, vector=[0.0])
    with pytest.raises(ValueError, match="Invalid"):
        SherpaEmbedder(model, threads=1)

    _fake_sherpa(monkeypatch, valid=True, vector=[0.0, 0.0])
    with pytest.raises(ValueError, match="null"):
        SherpaEmbedder(model, threads=1).embed(np.zeros(10, dtype=np.float32))


@pytest.mark.parametrize(
    "env", [{"VOICE_ID_API_KEY": KEY}, {"VOICE_ID_ALLOW_ANONYMOUS": "1"}]
)
def test_main(monkeypatch: pytest.MonkeyPatch, env: dict) -> None:
    served: list[object] = []
    for name in ("VOICE_ID_API_KEY", "VOICE_ID_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    # Whoever runs the tests keeps their account.
    monkeypatch.setattr(main_module.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(
        main_module, "SherpaEmbedder", lambda path, threads: FakeEmbedder()
    )
    monkeypatch.setattr(
        main_module.web, "run_app", lambda app, **kwargs: served.append(kwargs)
    )

    main_module.main()

    assert served[0]["port"] == 8600


def test_main_without_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("VOICE_ID_API_KEY", "VOICE_ID_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(SystemExit, match="Configuration error"):
        main_module.main()


@pytest.mark.parametrize("error", [None, OSError("not permitted")])
def test_root_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: OSError | None,
) -> None:
    calls: list[tuple[str, object]] = []

    def _record(name: str):
        def _call(value: object) -> None:
            calls.append((name, value))
            if error:
                raise error

        return _call

    monkeypatch.setattr(main_module.os, "geteuid", lambda: 0)
    for name in ("setgroups", "setgid", "setuid"):
        monkeypatch.setattr(main_module.os, name, _record(name))

    main_module._drop_privileges()

    if error:
        assert "Still running as root" in caplog.text
    else:
        assert calls == [("setgroups", []), ("setgid", 65534), ("setuid", 65534)]
