# Benchmark

`scripts/benchmark.py` imitates a home on public recordings, using the engine's own audio
pipeline: 5 residents register about 8 seconds of speech each, 5 strangers visit, and everybody
says commands of 1 or 2.5 seconds. 200 random households per setting; a voice is accepted when its
best match reaches the threshold and beats the second by 0.05.

Data: LibriSpeech test-clean (English, 40 speakers) and VoxForge (Italian, 50 speakers, two
recording sessions each). The recordings are not part of this repository.

**These are read, close microphone recordings.** A far field satellite in a noisy room will do
worse. Nothing here was measured on a real satellite.

## The default model (CAM++ zh-en)

`right`: a resident recognised as themselves. `wrong`: a resident taken for another resident.
`guest`: a stranger taken for a resident.

Italian:

| Threshold | 2.5 s right | wrong | guest | 1 s right | wrong | guest |
|---|---|---|---|---|---|---|
| 0.40 | 95.4% | 0.8% | 17.4% | 77.9% | 0.4% | 4.9% |
| 0.45 | 94.2% | 0.7% | 8.0% | 69.3% | 0.2% | 1.9% |
| **0.50** | **93.5%** | **0.3%** | **2.6%** | **63.0%** | **0.1%** | **0.2%** |
| 0.55 | 92.5% | 0.0% | 0.4% | 53.3% | 0.1% | 0.0% |

English:

| Threshold | 2.5 s right | wrong | guest | 1 s right | wrong | guest |
|---|---|---|---|---|---|---|
| 0.40 | 98.6% | 0.0% | 1.7% | 94.6% | 0.0% | 0.9% |
| 0.45 | 97.1% | 0.0% | 0.2% | 87.4% | 0.0% | 0.4% |
| **0.50** | **97.1%** | **0.0%** | **0.0%** | **77.0%** | **0.0%** | **0.1%** |
| 0.55 | 97.1% | 0.0% | 0.0% | 60.4% | 0.0% | 0.0% |

The default threshold is **0.50**: being taken for somebody else is worse than not being
recognised. Raise it if strangers get recognised, lower it if residents often are not.

What to expect from this:

- A command of a couple of seconds is recognised well; a single word often is not.
- A stranger can occasionally be taken for a resident. **Voice recognition is not
  authentication**: do not protect anything dangerous or private with it alone. Relatives with
  similar voices and recordings of a voice are not handled.

## Other models

Equal error rate (lower is better), and time per command on a Raspberry Pi 4 with 2 threads:

| Model | Size | EER it 2.5 s | EER it 1 s | EER en 2.5 s | EER en 1 s | ms, 2.5 s |
|---|---|---|---|---|---|---|
| **3D-Speaker CAM++ zh-en** | 28 MB | 6.0% | 14.0% | 1.9% | 1.9% | 330-350 |
| WeSpeaker CAM++ LM (VoxCeleb) | 29 MB | 5.5% | 16.0% | 0.6% | 2.5% | 370-400 |

The engine process with the default model uses about 125 MB of memory.
