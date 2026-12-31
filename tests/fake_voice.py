"""The fake voices of the tests: the "voice" of a clip is the value of its samples."""

import numpy as np

DIMENSION = 8
MODEL = "fake-model"
RATE = 16000


def tone(code: int, seconds: float = 2.0) -> bytes:
    """Return PCM of the fake voice ``code``. Code 0 is silence."""
    return (np.full(int(seconds * RATE), code * 257, dtype="<i2")).tobytes()


def voice(code: int) -> list[float]:
    """Return the embedding the fake model gives to a voice."""
    vector = np.full(DIMENSION, 0.02)
    vector[code % DIMENSION] = 1.0
    return [float(v) for v in vector / np.linalg.norm(vector)]


class FakeEmbedder:
    """Stands for the speaker model."""

    model_id = MODEL
    dimension = DIMENSION

    def embed(self, samples: np.ndarray) -> list[float]:
        return voice(round(float(np.mean(samples)) * 32768 / 257))
