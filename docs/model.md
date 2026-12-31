# The speaker model

The engine image ships one model, downloaded and verified at build time.

| | |
|---|---|
| Model | CAM++, `speech_campplus_sv_zh_en_16k-common_advanced` |
| Authors | 3D-Speaker team, Tongyi Lab (Alibaba) |
| Licence | Apache License 2.0, as declared on [ModelScope](https://www.modelscope.cn/models/iic/speech_campplus_sv_zh_en_16k-common_advanced) |
| Format | ONNX, converted by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) |
| Size | 28 MB, 192 dimensions |
| SHA-256 | `53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b` |

The authors state that it was trained on large Chinese and English speaker datasets; the datasets
are not listed. It is not trained on Italian or on most other languages: see
[benchmark.md](benchmark.md) for what that costs.

The toolkit that runs it, [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), is also Apache 2.0.

## Using another model

Build the image with `--build-arg MODEL_NAME=... --build-arg MODEL_SHA256=...`, picking a speaker
recognition model from the
[sherpa-onnx releases](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models),
and check its licence yourself. The engine identifies a model by the content of the file, so Home
Assistant notices the change and asks everybody to register their voice again.
