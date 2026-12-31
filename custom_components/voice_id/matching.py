"""Compare voice embeddings."""

from collections.abc import Iterable, Mapping, Sequence
import math


def normalise(vector: Sequence[float]) -> tuple[float, ...]:
    """Scale a vector to unit length. A null vector stays null."""
    norm = math.sqrt(math.fsum(value * value for value in vector))
    if norm == 0.0:
        return tuple(0.0 for _ in vector)
    return tuple(value / norm for value in vector)


def centroid(samples: Iterable[Sequence[float]]) -> tuple[float, ...]:
    """Return the unit length average of several embeddings."""
    return normalise([math.fsum(column) for column in zip(*samples, strict=True)])


def similarity(first: Sequence[float], second: Sequence[float]) -> float:
    """Return the cosine similarity of two unit length embeddings."""
    return math.fsum(a * b for a, b in zip(first, second, strict=True))


def best_match(
    vector: Sequence[float],
    voices: Mapping[str, Sequence[float]],
    threshold: float,
    margin: float,
) -> tuple[str | None, float]:
    """Return who the embedding belongs to, if clearly anyone, and the best score."""
    unit = normalise(vector)
    scores = sorted(
        ((similarity(unit, voice), person_id) for person_id, voice in voices.items()),
        reverse=True,
    )
    if not scores:
        return None, 0.0
    score, person_id = scores[0]
    if score < threshold or (len(scores) > 1 and score - scores[1][0] < margin):
        return None, score
    return person_id, score
