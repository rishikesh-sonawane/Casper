# Third-party code and models

Casper vendors a small amount of third-party code and downloads one model at
setup time. Licenses are reproduced here because the originals live in files
that are not part of this repository.

## Smart Turn v3.2 — model and feature extraction (E5)

| Item | Upstream | License |
|---|---|---|
| `models/smart_turn_v3.2_cpu.onnx` (not committed; `scripts/fetch_smart_turn_model.py`) | [pipecat-ai/smart-turn-v3](https://huggingface.co/pipecat-ai/smart-turn-v3) | BSD-2-Clause |
| `src/l2_speech/smart_turn_features.py` | [pipecat `_whisper_features.py`](https://github.com/pipecat-ai/pipecat/blob/main/src/pipecat/audio/turn/smart_turn/_whisper_features.py) | BSD-2-Clause |
| — derived portions of the above | [Hugging Face Transformers](https://github.com/huggingface/transformers) `feature_extraction_whisper.py`, `audio_utils.py` | Apache-2.0 |

`src/l2_speech/smart_turn_features.py` is a vendored copy of Pipecat's
numpy-only port of `transformers.WhisperFeatureExtractor` (chunk length 8 s,
80 mel bins, `do_normalize=True`). It is copied rather than imported so Casper
does not depend on `pipecat-ai` or `transformers` at runtime.

The ONNX model is loaded with `onnxruntime` (MIT) and `numpy` (BSD-3-Clause),
both already used by the project.

### Pipecat BSD-2-Clause notice

```
Copyright (c) 2024-2026, Daily

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### Hugging Face Transformers Apache-2.0 notice (derived portions)

```
Copyright 2022 The HuggingFace Inc. team.
Copyright 2023 The HuggingFace Inc. team and the librosa & torchaudio authors.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use these files except in compliance with the License.
You may obtain a copy of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

## Research pipeline (P4)

Nothing here is vendored: these are runtime dependencies or a container image,
listed because their licenses differ from the project's and one is copyleft.

| Item | Upstream | License | Use |
|---|---|---|---|
| `trafilatura` | [adbar/trafilatura](https://github.com/adbar/trafilatura) | Apache-2.0 | main-content extraction, imported |
| `curl_cffi` | [lexiforest/curl_cffi](https://github.com/lexiforest/curl_cffi) | MIT | static page fetch, imported |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | [sentence-transformers](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2) | Apache-2.0 | rerank weights, downloaded to the HF cache |
| SearXNG image (`docker.io/searxng/searxng`, `docker/searxng/`) | [searxng/searxng](https://github.com/searxng/searxng) | **AGPL-3.0** | self-hosted search backend on `127.0.0.1:8081` |

SearXNG runs as an unmodified upstream image behind Docker on a loopback port and
Casper only calls its JSON API, so no SearXNG code is linked into or distributed
with this repository. Anyone redistributing a modified SearXNG image would take
on the AGPL's source-offer obligations.

Scrapling was considered for the fetch stage and is not used (plan §13,
2026-12-08): its fetcher layer hard-depends on `patchright`, a second browser
stack next to the Playwright already installed.
