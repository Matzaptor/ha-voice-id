"""The speaker embedding model."""

import hashlib
from pathlib import Path
from typing import Protocol

import numpy as np

from .audio import SAMPLE_RATE


class Embedder(Protocol):
    """Turn speech into a vector that identifies the voice."""

    model_id: str
    dimension: int

    def embed(self, samples: np.ndarray) -> list[float]:
        """Return the unit length embedding of the samples."""


class SherpaEmbedder:
    """Speaker embeddings computed by sherpa-onnx."""

    def __init__(self, path: Path, threads: int) -> None:
        """Load the ONNX model."""
        import sherpa_onnx

        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(path), num_threads=threads
        )
        if not config.validate():
            raise ValueError(f"Invalid speaker model: {path}")
        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
        # Embeddings of different models cannot be compared. The id follows the
        # content of the file, whatever it is called.
        with path.open("rb") as file:
            self.model_id = hashlib.file_digest(file, "sha256").hexdigest()[:16]
        self.dimension = self._extractor.dim

    def embed(self, samples: np.ndarray) -> list[float]:
        """Return the unit length embedding of the samples."""
        stream = self._extractor.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
        stream.input_finished()
        vector = np.asarray(self._extractor.compute(stream), dtype=np.float64)
        norm = float(np.linalg.norm(vector))
        if norm == 0.0:
            raise ValueError("The model returned a null vector")
        return [round(float(value), 6) for value in vector / norm]
