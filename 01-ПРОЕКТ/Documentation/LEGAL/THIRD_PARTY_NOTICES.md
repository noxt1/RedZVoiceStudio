# Third-Party Notices — Auraloom

This file is the text that must ship with the product: PyInstaller copies it
into the bundle as `_internal/LICENSES/THIRD_PARTY_NOTICES.md`, next to the
LGPLv3 and GPLv3 texts (the `LICENSES/` folder of the repository). It is also
the source for the "About / Third-party notices" screen. Keep it in English:
it is a legal notice for end users, not internal documentation.

Audit date: 2026-12-08 (legal reconciliation). Versions refer to the
`2026.12.10-rc5.13` application and the engine shipped with it
(`faster-whisper 1.2.1`). This text is not yet complete: full licence texts of
the MIT/Apache components still have to be added before release.

---

## Qt / PySide6

This product uses Qt 6.12 and PySide6 6.12 (The Qt Company Ltd. and
contributors), licensed under the GNU Lesser General Public License, version 3
(LGPLv3).

- Qt is used as shared libraries (`Qt6*.dll` next to the executable). You may
  replace these libraries with compatible modified versions; the application
  loads them at run time and does not prevent replacement.
- Complete corresponding source code of the Qt libraries used is available
  from <https://download.qt.io/official_releases/qt/6.12/> (unmodified
  upstream sources) and, on request, from the contact address in the product
  page.
- Copies of the LGPLv3 and GPLv3 texts are provided in `LICENSES/`.
- Qt is a trademark of The Qt Company Ltd. and is used under the terms of the
  LGPLv3; this product is not endorsed by The Qt Company.

Qt modules that are licensed only under GPLv3 (Qt Charts, Qt Data
Visualization, Qt Graphs, Qt Virtual Keyboard, Qt Quick 3D, Qt Quick Timeline)
are **not** included in this product.

Third-party components inside Qt (e.g. zlib, libpng, PCRE2, HarfBuzz) are
listed in Qt's own `LICENSES` directory and are redistributed under their
respective licences as part of the Qt libraries.

## Python

This product includes Python (Python Software Foundation License 2.0),
Copyright (c) Python Software Foundation.

## PyInstaller

The executable is built with PyInstaller 6.22.3 (GPLv2-or-later **with a
special exception** that permits building and distributing proprietary
applications). The exception applies to the bootloader embedded in this
executable.

## Audio and numerics

- **numpy** — BSD-3-Clause, Copyright (c) NumPy developers.
- **soundfile** — BSD-3-Clause, Copyright (c) Matthias Geier; includes
  **libsndfile** — LGPL-2.1-or-later, Copyright (c) Erik de Castro Lopo.
- **sounddevice** — MIT, Copyright (c) Matthias Geier; includes **PortAudio**
  — MIT, Copyright (c) PortAudio contributors.
- **PyAudioWPatch** — Apache-2.0, Copyright (c) Stefan Scheller and
  contributors (WASAPI loopback support).
- **Pillow** — MIT-CMU, Copyright (c) Jeffrey A. Clark and contributors.
- **soxr** — LGPL-2.1-or-later; **lameenc** — LGPL-3.0-or-later;
  **num2words** — LGPL-2.1-or-later. These ship as separate, replaceable
  modules inside `engine/`.
- **Tcl/Tk** — Tcl/Tk licence (BSD-style), only used by the legacy interface.

## Machine learning runtime

- **PyTorch / torchaudio** — BSD-3-Clause, Copyright (c) Meta Platforms, Inc.
- **NVIDIA CUDA runtime and cuDNN** — redistributed under the NVIDIA CUDA
  Toolkit EULA and cuDNN Supplemental License Terms. NVIDIA, the NVIDIA logo,
  CUDA and cuDNN are trademarks of NVIDIA Corporation.
- **Transformers, tokenizers, safetensors, huggingface_hub, accelerate** —
  Apache-2.0, Copyright Hugging Face.
- **CTranslate2** — MIT, Copyright (c) OpenNMT.
- **faster-whisper** — MIT, Copyright (c) SYSTRAN.
- **Coqui TTS** — Mozilla Public License 2.0, Copyright (c) Coqui GmbH.
  Source code of this component, including any modifications, is available on
  request.
- **matplotlib** — PSF-2.0 (matplotlib licence), **cycler** and
  **kiwisolver** — BSD-3-Clause, **torchcodec** — BSD-3-Clause, Copyright
  Meta Platforms, Inc. These are transitive engine dependencies and ship as
  separate, replaceable modules.
- **qwen-tts** — Apache-2.0, Copyright Alibaba Cloud.
- **SpeechBrain** — Apache-2.0 (tooling only, not part of the shipped audio
  path).
- **librosa** — ISC; **scipy** — BSD-3-Clause; **numba / llvmlite** — BSD;
  **onnxruntime** — MIT; **pandas** — BSD-3-Clause.

## Embedded data files (license review in progress)

The following data files ship inside the engine `site-packages` and are required
at run time. Their licensing status is being verified separately from the
Python package licences above (a package licence is not automatically proof
for every nested data file):

- `librosa/core/intervals.msgpack` — generated interval lookup table shipped
  with librosa (ISC). No separate dataset attribution found in the package.
- `qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz` — Whisper-style
  mel filterbank. Qwen declares Apache-2.0; the array recipe matches OpenAI
  Whisper (MIT). Provenance of the bundled `.npz` is not documented by Qwen.
- `scipy/stats/_sobol_direction_numbers.npz` — derived from the Joe & Kuo
  (2008) Sobol' direction-number table, which is distributed under a
  3-clause BSD-style licence with notice retention (not public domain).
  Attribution to Joe & Kuo must be retained.
- `sentencepiece/package_data/nfkc.bin`, `nfkc_cf.bin`, `nmt_nfkc.bin`,
  `nmt_nfkc_cf.bin` — compiled Unicode NFKC normalisation tables. SentencePiece
  is Apache-2.0; the tables are derived from Unicode Consortium data, whose
  own terms are the Unicode License v3. Whether the Unicode License applies to
  these compiled binaries is not documented by SentencePiece.

These files are covered by the commercial release profile with the
attribution notices above retained in this document (SciPy / Joe & Kuo;
SentencePiece / Unicode-3.0).

Silero VAD v6 (ONNX, shipped with faster-whisper 1.2.1 as
`faster_whisper/assets/silero_vad_v6.onnx`, SHA-256
`4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2`,
1 245 151 bytes) is MIT, Copyright (c) 2020-present Silero Team. The
faster-whisper package that distributes this file is MIT (Copyright (c)
2023 SYSTRAN), and the upstream repository <https://github.com/snakers4/silero-vad>
is MIT; the maintainer has stated that the VAD weights are MIT as well. The
upstream revision of the file is not pinned yet. The full MIT text for this
component:

```
MIT License

Copyright (c) 2020-present Silero Team

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Speech models

Models are **not** bundled. Auraloom downloads them from their official
repositories at the user's request.

- **Whisper** (via `mobiuslabsgmbh/faster-whisper-large-v3-turbo`,
  `Systran/faster-whisper-small`) — MIT, Copyright (c) OpenAI.
- **OPUS-MT** (`Helsinki-NLP/opus-mt-*`) — models are licensed
  **Apache-2.0** (49 language pairs) or **CC-BY-4.0** (en-de, ru-en, zh-en),
  Copyright (c) Helsinki-NLP / University of Helsinki. CC-BY-4.0 models
  require attribution: *"Translation models: Helsinki-NLP OPUS-MT
  (https://github.com/Helsinki-NLP/OPUS-MT), licensed under CC-BY-4.0."*
  Marian runtime — MIT.
- **ZONOS3-Mini** (`Zyphra/ZONOS3-Mini-hf`, revision
  `e39d30df560125d9c434acd5cb0e83e4c2d64e0d`) — weights Apache-2.0,
  Copyright Zyphra; the Hugging Face repository (including the custom code
  executed with `trust_remote_code`) is Apache-2.0. The upstream GitHub
  repository `Zyphra/ZONOS3-Mini` is MIT; its MIT copyright and permission
  notice must be retained where that code is used.
- **Qwen3-TTS** (`Qwen/Qwen3-TTS-12Hz-0.6B-Base`,
  `Qwen/Qwen3-TTS-12Hz-1.7B-Base`, `Qwen/Qwen3-TTS-Tokenizer-12Hz`) —
  Apache-2.0, Copyright Alibaba Cloud.
- **MOSS-TTS-Realtime / MOSS-Audio-Tokenizer** (`OpenMOSS-Team/*`) —
  Apache-2.0, Copyright OpenMOSS. The MOSS runtime is not shipped, and the
  MOSS engine is excluded from the commercial edition by the owner's decision
  (it remains a research option).
- **XTTS-v2** — weights under the Coqui Public Model License (CPML);
  non-commercial. The engine is excluded from the commercial edition
  unconditionally. In research builds it is available only after the user
  accepts the CPML and downloads the weights from `tts-hub/XTTS-v2`. The
  Coqui TTS source code is MPL-2.0 (see above).

## Virtual audio device

**VB-CABLE** — virtual audio cable driver, Copyright (c) Vincent Burel /
VB-Audio (2010-2024), <https://www.vb-cable.com>.

VB-CABLE is a donationware: all participations are welcome. It is downloaded
and installed by the user from the official VB-Audio package; the application
verifies the official SHA-256 or the VB-Audio code signature before running
the installer. VB-CABLE is not covered by the licence of this product.

## Icons, fonts, sounds

- UI icons: 30 SVG files in `app/qtapp/qml/icons/`, generated for this project
  by `tools/gen_icons.py`.
- Application icon: `app/studio.ico` / `app/studio.png`, created for this
  project.
- UI sounds: synthesised at run time by `app/qtapp/ui_sound.py`; no sound files
  are distributed.
- Voice prompt samples in `voices/prompts/`: pre-rendered speech used as
  pronunciation examples. Voice model: `es_MX-claude-high` from
  `rhasspy/piper-voices`. **Licence status: UNVERIFIED.** The voice's
  MODEL_CARD names the dataset `HirCoir/Piper-TTS-Spanish` and its licence
  (Apache-2.0), but declares nothing about the model weights, and there is no
  LICENSE file for the voice or for the repository. The weights themselves are
  not distributed. Evidence and the pending rightsholder question are in
  `Documentation/LEGAL/MODEL_LICENSES.md`.
- Licensing note: the samples must not be described as "Apache-2.0" until the
  weights licence is confirmed in writing by the dataset owner.
- Distribution note (2026-12-08): the 18 WAV, `manifest.json`, the `tts_ref`
  reference WAV, 132 MP3 phrase files in `player/mp3/` and the XTTS fixture
  `tools/fixtures/outgoing_ru.wav` are present in the current ONEDIR/test kit.
  The commercial app payload excludes them in code
  (`packaging_rules.commercial_excluded`, used by `build_kit.py` and
  `build_installer.py`; verified with fictitious files, not with a real
  commercial distribution). The application still seeds and plays these files
  when they are present, so exclusion from an archive is not by itself proof
  that there is no legal risk. Commercial distribution of the voice material
  is not confirmed until the rightsholder question is resolved or the files
  are removed/replaced.
- The 132 MP3 phrases and the `tts_ref` reference are derivative voice
  recordings with the same `UNVERIFIED` rights status as the WAV prompts.
- Fonts: system fonts only (Segoe UI; the UI may also request Segoe UI
  Variable or Cascadia Mono when installed); no font files are redistributed.
- Licence records for these assets: `Documentation/LEGAL/UI_ASSETS_LICENSES.md`.

## Liquid Glass optical model (glasswork, MIT)

The SDF bevel, bounded Snell displacement, rim-light model and the separation
of a sharp backdrop from a pre-filtered frost branch used by
`app/qtapp/qml/Auraloom/shaders/liquidglass.frag` are adapted from the
`glasswork` algorithm as documented and implemented by smirki, via the
independent Auraloom Liquid Glass Lab V2 prototype.

- Upstream repository: <https://github.com/smirki/glasswork>
- Upstream revision inspected: `70d6cb88e3045b4f38712194058b3f842749f9a5`
- Upstream license: <https://github.com/smirki/glasswork/blob/70d6cb88e3045b4f38712194058b3f842749f9a5/LICENSE>
- Copyright (c) 2026 smirki
- This is a Qt 6 / QSB adaptation for Auraloom. It is not Apple's
  implementation and does not include Apple's proprietary shader.

MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Development tooling (not distributed)

The following tools are used to develop and test Auraloom. They are **not**
part of the product, the installer or the ONEDIR bundle, and they create no
notice obligation for the distributed build. They are listed for completeness.

- **Qt AI Skills** (`TheQtCompanyRnD/agent-skills`, commit
  `6b14b705c2cda548cf7d40d0473320ffea5bb642`, plugin 1.9.0) - Copyright (c)
  2026 The Qt Company Ltd. Offered under `LicenseRef-Qt-Commercial OR
  BSD-3-Clause`; Auraloom uses the BSD-3-Clause option. Use of the skills is
  subject to the Qt AI Services Terms & Conditions
  (<https://www.qt.io/terms-conditions/ai-services-2025-06>).
- **auraloom-liquid-glass** - project-owned UI skill (own content), covered by
  the Auraloom code licence decision, which is still pending.
- Details and transitive dependencies: `Documentation/LEGAL/UI_SKILLS_LICENSES.md`.

## Development tooling (not part of the product)

The following is used only by developers/agents in the repository and is
**not** included in the Auraloom application bundle or the user ONEDIR build.

- **Qt AI agentic skills** - `.opencode/skills/qt-*` - from
  <https://github.com/TheQtCompanyRnD/agent-skills>, upstream commit
  `6b14b705c2cda548cf7d40d0473320ffea5bb642` (2026-12-01).
  Copyright (c) 2026 The Qt Company Ltd.
  Upstream licence: `LicenseRef-Qt-Commercial OR BSD-3-Clause`.
  Auraloom uses the **BSD-3-Clause** option; the full BSD-3-Clause text is
  kept as `LICENSE.txt` in each skill directory and the copyright headers in
  the scripts are preserved. Installed skills: `qt-ui-design`, `qt-qml`,
  `qt-qml-review`, `qt-qml-profiler`, `qt-qml-test`, `qt-qml-test-run`,
  `qt-qml-docs`. The Figma-related skills were deliberately not installed
  (the project has PNG references only, no Figma design system).
  These skills do not change the licensing of the product and are not
  redistributed to end users.

---

Questions about these notices: see the contact address on the product page.
