"""Cut three voices out of LibriSpeech test-clean (CC BY 4.0) as raw PCM.

Usage: python prepare_audio.py LIBRISPEECH_TEST_CLEAN_DIR OUTPUT_DIR
The audio is not part of this repository.
"""

from pathlib import Path
import sys

import numpy as np
import soundfile


def clips(chapter: Path, count: int):
    found = 0
    for path in sorted(chapter.glob("*.flac")):
        samples, rate = soundfile.read(path, dtype="int16")
        if rate == 16000 and 3 * rate <= len(samples) <= 8 * rate:
            yield np.asarray(samples, dtype="<i2")
            found += 1
            if found == count:
                return


def main() -> None:
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    names = iter("abc")
    name = next(names)
    for speaker in sorted(source.iterdir()):
        chapters = sorted(speaker.iterdir())
        if len(chapters) < 2:
            continue
        # Registered from one recording session, tested on another.
        enroll, test = list(clips(chapters[0], 6)), list(clips(chapters[1], 4))
        if len(enroll) < 6 or len(test) < 4:
            continue
        for part, items in (("enroll", enroll), ("test", test)):
            folder = target / name / part
            folder.mkdir(parents=True, exist_ok=True)
            for index, samples in enumerate(items):
                (folder / f"{index}.pcm").write_bytes(samples.tobytes())
        following = next(names, None)
        if following is None:
            return
        name = following
    raise SystemExit("Not enough speakers")


if __name__ == "__main__":
    main()
