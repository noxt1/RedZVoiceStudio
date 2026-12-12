# TTS Final License Matrix

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Sources: primary licence files and model cards read in this and the earlier audits (`COSYVOICE3_STREAMING_AUDIT.md`, `ZONOS_STREAMING_AUDIT.md`), plus the installed-metadata scan of both benchmark venvs (`results\licenses_cosyvoice3-venv.csv`, `results\licenses_zonos-venv.csv`).
- This is a technical inventory, **not legal advice**. `LEGAL REVIEW REQUIRED` marks rows where a lawyer must decide, `UNVERIFIED` marks rows where no primary evidence was found.

Status vocabulary: `VERIFIED` = primary licence text/metadata read; `DECLARED` = the model card declares it but no separate licence file covers the component; `ASSUMPTION` = the component is bundled in a repo whose card covers it, but its own provenance document is missing; `UNVERIFIED` = no primary evidence; `EXCLUDED` = not in the commercial product.

## 1. Models and weights

| Component | Version / revision | Source | Code licence | Weights licence | Commercial use | Redistribution obligations | Status |
|---|---|---|---|---|---|---|---|
| CosyVoice 3 code | commit `074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc` | github.com/FunAudioLLM/CosyVoice (redirects to QwenAudio/CosyVoice) | Apache-2.0 | - | Yes | Keep `LICENSE`, copyright notices; state modifications | VERIFIED (repo LICENSE) |
| CosyVoice 3 checkpoint (`llm.pt`, `llm.rl.pt`, `flow.pt`, `flow.decoder.estimator.fp32.onnx`, `hift.pt`, `campplus.onnx`, `speech_tokenizer_v3.onnx`, `CosyVoice-BlankEN/*`, tokenizer files) | HF revision `29e01c4e8d000f4bcd70751be16fa94bf3d85a18` | `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` | - | Apache-2.0 (card frontmatter) | Yes | Same Apache-2.0 notices | DECLARED - **no LICENSE file in the checkpoint repo**; ModelScope mirror has an empty licence field |
| CosyVoice speech tokenizer (v3 ONNX) | bundled | same checkpoint | - | card coverage | Yes | as above | ASSUMPTION - FunASR/FunCodec lineage credited, no separate document |
| CosyVoice speaker encoder (`campplus.onnx`) | bundled | same checkpoint | - | card coverage | Yes | as above | ASSUMPTION - CAM++/3D-Speaker lineage, upstream licence not separately verified |
| CosyVoice vocoder (`hift.pt`, CausalHiFTGenerator) | bundled | same checkpoint | - | card coverage | Yes | as above | ASSUMPTION |
| CosyVoice Qwen2 backbone (`CosyVoice-BlankEN`) | bundled | same checkpoint | Qwen2 family Apache-2.0 | card | Yes | as above | DECLARED - exact base model/version not stated |
| CosyVoice text frontend | wetext 0.0.4, inflect 7.3.1, openai-whisper 20231117, Qwen BPE | PyPI + checkpoint | wetext: PyPI declares Apache-2.0 (`license_expression`, 2026-12-08); inflect MIT; whisper MIT | - | Yes | Keep notices | pyworld 0.3.4 has no declared licence (UNVERIFIED); ttsfrd optional binary is Linux-only and not usable on Windows |
| CosyVoice training data | not released | - | - | - | - | - | UNVERIFIED (1 M hours, 9 languages claimed; provenance undisclosed) |
| Matcha-TTS submodule | `dd9105b34bf2be2230f4aa1e4769fb586a3c824e` | github.com/shivammehta25/Matcha-TTS | MIT | - | Yes | Include MIT notice | VERIFIED |
| ZONOS3-Mini code | commit `77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74` | github.com/Zyphra/ZONOS3-Mini | MIT | - | Yes | Include MIT notice | VERIFIED (LICENSE at the pin) |
| ZONOS3-Mini weights (`lm/zonos3_mini`, codec `autoencoder/*`, decoder heads, `ownmect_s2` speaker encoder, registries) | snapshot `2921b882...` (2026-12-08) | HF `Zyphra/ZONOS3-Mini` | - | Apache-2.0 | Yes | Apache-2.0 notices | DECLARED (card + HF metadata); individual codec/speaker sub-weights have no separate document |
| ZONOS3-Mini-hf port (remote code) | snapshot `e39d30df...` | HF `Zyphra/ZONOS3-Mini-hf` | ported from the MIT repo (card) | Apache-2.0 | Yes | MIT + Apache notices | DECLARED; the port's own code licence text was not in the snapshot |
| AntSpeaker (inside Zonos) | bundled | upstream `licenses/antspeaker-Apache-2.0.txt` | Apache-2.0 | - | Yes | Keep notice | VERIFIED |
| Qwen3-Next components (via HF Transformers) | transformers 4.57.3 | PyPI | Apache-2.0 | - | Yes | - | VERIFIED (package metadata) |
| torchaudio | 2.9.1 | PyPI | BSD-2-Clause | - | Yes | - | VERIFIED (licence file in upstream `licenses/`) |

## 2. Runtime dependencies actually installed in the benchmark venvs

Metadata scanned with `scripts\license_scan.py` (full lists in the two CSV files). Selected rows:

| Package | cosyvoice3-venv | zonos-venv | Declared licence |
|---|---|---|---|
| torch / torchaudio | 2.7.0+cu128 | 2.9.1+cu128 | BSD-3-Clause |
| transformers | 4.51.3 | 4.57.3 | Apache-2.0 |
| numpy | 1.26.4 | 2.5.5 | BSD-3-Clause (plus 0BSD, MIT, Zlib, CC0-1.0 in 2.5.5) |
| onnxruntime | 1.18.0 | - | MIT |
| HyperPyYAML / omegaconf | 1.2.3 / 2.3.1 | - | Apache-2.0 / BSD-3-Clause |
| conformer | 0.3.2 | - | MIT |
| diffusers | 0.29.0 | - | Apache-2.0 |
| lightning | 2.2.4 | - | Apache-2.0 |
| librosa | 0.10.2 | 1.0.1 | ISC |
| soundfile | 0.14.0 | 0.14.0 | BSD-3-Clause |
| descript-audio-codec | - | 1.0.0 | MIT |
| zyphra-textnorm | - | 0.3.2 | MIT AND Apache-2.0 AND Unicode-3.0 |
| lmdb | - | 3.0.0 | OLDAP-2.8 |
| fastapi / pydantic | - | 0.165.2 / 2.14.4 | MIT |
| sounddevice / SoundCard / psutil | 0.5.6 / 0.4.6 / 7.2.2 | same | MIT / BSD-3-Clause / BSD-3-Clause |
| imageio-ffmpeg | - | 0.8.2 | BSD-2-Clause |
| wetext | 0.0.4 | - | Apache-2.0 (PyPI license_expression) |
| pyworld | 0.3.4 | - | no declared licence - UNVERIFIED |

Full-DLL/binary bundles (e.g. CUDA runtime inside the torch wheel) are covered by the torch wheel terms; the NVIDIA CUDA runtime itself has its own EULA and is not relicensed by torch.

## 3. Product context (Auraloom, from the repo documentation)

| Component | Status | Licence | Note |
|---|---|---|---|
| ZONOS3-Mini (default TTS) | active | Apache-2.0 weights, MIT code | the main deployment target |
| Qwen3-TTS 0.6B/1.7B | active test build | Apache-2.0 | attribution in `THIRD_PARTY_NOTICES.md` per project docs |
| MOSS-TTS-Realtime | experimental | CONDITIONAL | conditions not verified |
| faster-whisper (ASR) | active | MIT (code); Whisper weights MIT | - |
| opus-mt RU-ES (MT) | active | CC-BY-4.0 (Helsinki-NLP model card) | attribution required |
| Silero VAD | active | code MIT; weights UNVERIFIED | open question in the project docs |
| XTTS-v2 | EXCLUDED | CPML, non-commercial | not in the commercial product |
| Qt / PySide6 | build | LGPLv3 | ONEDIR keeps the DLLs replaceable |
| VB-CABLE | user-installed | donationware | not redistributed |

## 4. Summary

- **Both benchmarked models permit commercial use on paper**: CosyVoice 3 (Apache-2.0 code and card-declared weights), ZONOS3-Mini (MIT code, Apache-2.0 weights).
- **The weak spots are the same for both**: bundled sub-weights (codec, speaker encoder, speech tokenizer, extra decoder heads) are covered only by the top-level model card, not by separate provenance documents; training data is undisclosed for CosyVoice and not documented in this pass for Zonos.
- **LEGAL REVIEW REQUIRED** before shipping: (1) whether the CosyVoice checkpoint card's Apache-2.0 declaration covers every bundled ONNX/PT file; (2) the CosyVoice README "academic purposes only" disclaimer versus its Apache-2.0 LICENSE; (3) wetext 0.0.4 and pyworld metadata; (4) Silero VAD weights (existing product question).
- No licence conflict was found that would forbid benchmarking either model locally.
