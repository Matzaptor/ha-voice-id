"""Measure speaker models on public data, with the engine's own audio pipeline.

Usage: python -I scripts/benchmark.py DATA_DIR MODEL.onnx [MODEL.onnx ...]

DATA_DIR holds ``LibriSpeech/test-clean`` (English) and/or ``vox/<speaker>/*.tgz``
(VoxForge). The data is not part of this repository.

The test imitates a home: a few enrolled voices, everybody else is a guest, and
commands are only a second or two long.
"""

import io
import json
from pathlib import Path
import random
import resource
import sys
import tarfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice_id_engine"))

import numpy as np
import soundfile

from engine.audio import SAMPLE_RATE, voiced
from engine.model import SherpaEmbedder

ENROLL_SECONDS = 8.0
MIN_ENROLL_SAMPLES = 3
TEST_UTTERANCES = 4
DURATIONS = (1.0, 2.5)
HOUSEHOLD = 5
TRIALS = 200
THRESHOLDS = (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60)
MARGIN = 0.05


def _read(handle) -> np.ndarray | None:
    samples, rate = soundfile.read(handle, dtype="float32")
    if rate != SAMPLE_RATE:
        return None
    return samples if samples.ndim == 1 else samples[:, 0]


def librispeech(root: Path):
    """Yield (speaker, session, samples)."""
    for speaker in sorted((root / "LibriSpeech" / "test-clean").glob("*")):
        for chapter in sorted(speaker.glob("*")):
            for path in sorted(chapter.glob("*.flac"))[:12]:
                yield speaker.name, chapter.name, _read(path)


def voxforge(root: Path):
    """Yield (speaker, session, samples) reading the archives in memory."""
    for speaker in sorted((root / "vox").glob("*")):
        for archive in sorted(speaker.glob("*.tgz")):
            with tarfile.open(archive) as tar:
                members = sorted(
                    (
                        m
                        for m in tar.getmembers()
                        if m.isfile() and m.name.endswith((".wav", ".flac"))
                    ),
                    key=lambda m: m.name,
                )
                for member in members[:10]:
                    samples = _read(io.BytesIO(tar.extractfile(member).read()))
                    yield speaker.name, archive.stem, samples


def prepare(items):
    """Split every speaker into enrollment speech and test commands."""
    speakers: dict[str, dict[str, list[np.ndarray]]] = {}
    for speaker, session, samples in items:
        if samples is None:
            continue
        speech = voiced(samples)
        if len(speech) >= SAMPLE_RATE:
            speakers.setdefault(speaker, {}).setdefault(session, []).append(speech)
    split = {}
    for speaker, sessions in speakers.items():
        ordered = [sessions[name] for name in sorted(sessions)]
        first, rest = ordered[0], [clip for s in ordered[1:] for clip in s]
        enroll, seconds = [], 0.0
        for clip in first:
            enroll.append(clip[: int(4 * SAMPLE_RATE)])
            seconds += len(enroll[-1]) / SAMPLE_RATE
            if seconds >= ENROLL_SECONDS and len(enroll) >= MIN_ENROLL_SAMPLES:
                break
        # Another recording session when there is one, otherwise the unused clips.
        tests = (rest or first[len(enroll) :])[:TEST_UTTERANCES]
        if seconds >= ENROLL_SECONDS and len(tests) >= 3:
            split[speaker] = (enroll, tests, bool(rest))
    return split


def evaluate(embedder, split):
    """Return identification and rejection rates."""
    random.seed(1)
    references, commands, timings = {}, {d: {} for d in DURATIONS}, []
    for speaker, (enroll, tests, _) in split.items():
        vectors = np.array([embedder.embed(clip) for clip in enroll])
        mean = vectors.mean(axis=0)
        references[speaker] = mean / np.linalg.norm(mean)
        for duration in DURATIONS:
            vectors = []
            for clip in tests:
                crop = clip[: int(duration * SAMPLE_RATE)]
                start = time.perf_counter()
                vectors.append(embedder.embed(crop))
                timings.append((duration, time.perf_counter() - start))
            commands[duration][speaker] = np.array(vectors)

    names = sorted(split)
    matrix = np.array([references[name] for name in names])
    report = {
        "speakers": len(names),
        "cross_session": sum(v[2] for v in split.values()),
    }
    for duration in DURATIONS:
        genuine, impostor = [], []
        for index, name in enumerate(names):
            scores = commands[duration][name] @ matrix.T
            genuine.extend(scores[:, index])
            impostor.extend(np.delete(scores, index, axis=1).ravel())
        genuine, impostor = np.sort(genuine), np.sort(impostor)
        grid = np.linspace(-0.2, 1.0, 1201)
        misses = np.searchsorted(genuine, grid) / len(genuine)
        accepts = 1 - np.searchsorted(impostor, grid) / len(impostor)
        cross = int(np.argmin(np.abs(misses - accepts)))
        entry = {"eer": round(float(misses[cross] + accepts[cross]) / 2, 4)}

        counts = {t: [0, 0, 0, 0, 0] for t in THRESHOLDS}
        for _ in range(TRIALS):
            home = random.sample(range(len(names)), HOUSEHOLD)
            guests = random.sample(
                [i for i in range(len(names)) if i not in home], HOUSEHOLD
            )
            for index, resident in [(i, True) for i in home] + [
                (i, False) for i in guests
            ]:
                clip = random.choice(commands[duration][names[index]])
                scores = sorted(
                    ((float(clip @ matrix[j]), j) for j in home), reverse=True
                )
                best, second = scores[0], scores[1]
                for threshold, count in counts.items():
                    accepted = best[0] >= threshold and best[0] - second[0] >= MARGIN
                    if resident:
                        count[0] += accepted and best[1] == index
                        count[1] += accepted and best[1] != index
                        count[2] += 1
                    else:
                        count[3] += accepted
                        count[4] += 1
        entry["home"] = {
            str(t): {
                "right": round(c[0] / c[2], 3),
                "wrong_person": round(c[1] / c[2], 4),
                "guest_accepted": round(c[3] / c[4], 4),
            }
            for t, c in counts.items()
        }
        report[f"{duration}s"] = entry
    report["ms_per_command"] = {
        f"{d}s": round(1000 * float(np.median([t for dd, t in timings if dd == d])))
        for d in DURATIONS
    }
    return report


def main() -> None:
    data = Path(sys.argv[1])
    sets = {}
    if (data / "LibriSpeech").is_dir():
        sets["librispeech_en"] = prepare(librispeech(data))
    if (data / "vox").is_dir():
        sets["voxforge_it"] = prepare(voxforge(data))
    for path in map(Path, sys.argv[2:]):
        embedder = SherpaEmbedder(path, threads=2)
        result = {"model": path.stem, "dimension": embedder.dimension}
        for name, split in sets.items():
            result[name] = evaluate(embedder, split)
        result["peak_rss_mb"] = (
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
        )
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
