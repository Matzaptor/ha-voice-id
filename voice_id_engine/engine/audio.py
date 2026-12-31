"""Audio handling: raw PCM decoding and energy based silence removal."""

import numpy as np

SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
_FRAME = SAMPLE_RATE * 30 // 1000
# A frame is speech when it is this much louder than the quietest part of the clip,
# but never when it is quieter than the absolute floor (digital near-silence).
_NOISE_PERCENTILE = 10
_NOISE_RATIO = 3.0
_PEAK_RATIO = 0.05
_FLOOR = 0.002
_HANGOVER_FRAMES = 6


def pcm_to_float(data: bytes) -> np.ndarray:
    """Decode 16 bit little endian mono PCM to floats in [-1, 1]."""
    usable = len(data) - len(data) % SAMPLE_WIDTH
    return np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) / 32768.0


def voiced(samples: np.ndarray) -> np.ndarray:
    """Return only the parts of the clip that are likely speech.

    Silence and steady background noise make embeddings of different people look
    alike, so they are dropped before the model sees the audio.
    """
    frames = len(samples) // _FRAME
    if frames == 0:
        return samples[:0]
    blocks = samples[: frames * _FRAME].reshape(frames, _FRAME)
    rms = np.sqrt(np.mean(np.square(blocks, dtype=np.float64), axis=1))
    noise = float(np.percentile(rms, _NOISE_PERCENTILE))
    peak = float(np.percentile(rms, 95))
    # With no quiet part in the clip the percentile is speech itself: cap it by the peak.
    threshold = max(_FLOOR, min(noise * _NOISE_RATIO, peak * 0.5), peak * _PEAK_RATIO)
    active = rms >= threshold
    if not active.any():
        return samples[:0]
    # Keep short tails around speech so that word endings are not clipped.
    kernel = np.ones(2 * _HANGOVER_FRAMES + 1)
    keep = (
        np.convolve(active.astype(float), kernel, mode="full")[
            _HANGOVER_FRAMES : _HANGOVER_FRAMES + frames
        ]
        > 0
    )
    speech = blocks[keep].reshape(-1)
    # The last samples do not fill a frame: they follow whatever the last one is.
    if keep[-1]:
        speech = np.concatenate([speech, samples[frames * _FRAME :]])
    return speech
