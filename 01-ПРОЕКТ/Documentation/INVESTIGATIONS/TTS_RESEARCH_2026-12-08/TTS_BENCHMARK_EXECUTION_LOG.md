# TTS Benchmark Execution Log

- Date: 2026-12-08 (local), Windows, RTX 5080 16 GB, driver 621.47
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified with `git rev-parse HEAD`; untracked user audit directories left untouched).
- All artifacts under `B:\Auraloom-TTS-Research-2026-12-08\`. Nothing was installed globally, nothing pushed or merged, no existing data deleted or moved.
- Environment variables used for installs: `UV_CACHE_DIR=B:\Auraloom-TTS-Research-2026-12-08\uv-cache`, `HF_HOME=B:\Auraloom-TTS-Research-2026-12-08\models\hf`.

## Disk space

| When | B: free | C: free | Note |
|---|---|---|---|
| Task statement | ~141.9 GB | ~90.6 GB | values given in the task |
| Start, measured | 101.6 GB | 71.0 GB | measured with `Get-PSDrive` - **less free than the task statement**; recorded, not assumed |
| After venvs + Zonos weights | see final line below | | |

No step was blocked for space; the largest new download (Zonos upstream weights, ~10.3 GB) was re-checked immediately before it started.

## Steps and commands

### 1. Repository and environment verification

```
git -C C:\Users\cyril\Downloads\123\redz_mx_soundboard rev-parse HEAD        -> 8e63854f3bb6680e7de18c170a5de032fdb9eb90
git -C ... branch --show-current                                             -> perf/latency-diagnosis-2026-12-07
git -C ... status --short    -> only untracked user audit directories (DEEP_AUDIT_*, STORAGE_CLEANUP_*) - left untouched
nvidia-smi   -> NVIDIA GeForce RTX 5080, 16303 MiB, driver 621.47
python --version  -> 3.14.7 (system; not used for the model venvs)
uv --version      -> 0.12.16
```

Read before starting: root `AGENTS.md`; `01-ПРОЕКТ/Documentation/README.md`; `B:\Auraloom-TTS-Research-2026-12-08\{COSYVOICE3_STREAMING_AUDIT,ZONOS_STREAMING_AUDIT,XTTS_BENCHMARK_VALIDATION,AURALOOM_STREAMING_ENGINE_ARCHITECTURE}.md`.

### 2. CosyVoice environment (`env\cosyvoice3-venv`)

Base interpreter: `B:\...\pythons\cpython-3.10-windows-x86_64-none` (Python 3.10.22).
The existing working `env\cosyvoice` venv was used only as the source of the resolved package set (`uv pip freeze` -> `env\cosyvoice3-venv.lock.txt`, 116 pins).

```
uv venv B:\...\env\cosyvoice3-venv --python B:\...\pythons\cpython-3.10-windows-x86_64-none\python.exe
uv pip install -r env\cosyvoice3-venv.lock.txt --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
    -> ERROR: openai-whisper 20231117 build fails: ModuleNotFoundError: No module named 'pkg_resources'
uv pip install setuptools wheel
uv pip install -r env\cosyvoice3-venv.lock.txt --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match --no-build-isolation
    -> installed 118 distributions
```

Key versions: Python 3.10.22, torch 2.7.0+cu128, torchaudio 2.7.0+cu128, transformers 4.51.3, numpy 1.26.4, onnxruntime 1.18.0 (CPU provider only), HyperPyYAML 1.2.3, conformer 0.3.2, diffusers 0.29.0, lightning 2.2.4, pydantic 2.7.0, wetext 0.0.4, inflect 7.3.1, openai-whisper 20231117, librosa 0.10.2, soundfile 0.14.0.

GPU check:

```
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
-> 2.7.0+cu128 True NVIDIA GeForce RTX 5080 ; matmul on cuda OK; capability (12, 0)
python -c "import cosyvoice"  (with src\CosyVoice and third_party\Matcha-TTS on sys.path)  -> OK
```

Note on the pinned requirements: upstream `src\CosyVoice\requirements.txt` pins `torch==2.3.1`/`torchaudio==2.3.1` with a cu121 index. That build does not support the RTX 5080 (sm_120). The resolved working set above uses torch 2.7.0+cu128; this deviation is recorded and is the same set the earlier working venv used.

### 3. CosyVoice weights

Already present on B: from earlier work (`models\Fun-CosyVoice3-0.5B`, ~7.5 GB). Download metadata confirms the required revision:

```
models\Fun-CosyVoice3-0.5B\.cache\huggingface\download\llm.pt.metadata
  -> 29e01c4e8d000f4bcd70751be16fa94bf3d85a18   (the task's revision 29e01c4)
```

No new CosyVoice download was needed. Files: llm.pt 1930.9 MB, llm.rl.pt 1930.9 MB, flow.pt 1267.5 MB, flow.decoder.estimator.fp32.onnx 1264.8 MB, speech_tokenizer_v3.onnx 924.5 MB, hift.pt 79.3 MB, CosyVoice-BlankEN/model.safetensors 942.3 MB, campplus.onnx 27 MB.

### 4. Zonos environment (`env\zonos-venv`) and upstream

```
uv python install 3.12   (UV_PYTHON_INSTALL_DIR=B:\...\pythons)  -> Python 3.12.14
uv venv B:\...\env\zonos-venv --python 3.12
uv pip install torch==2.9.1 torchaudio==2.9.1 --index-url https://download.pytorch.org/whl/cu128
uv pip install transformers==4.57.3 huggingface_hub pyyaml omegaconf numpy soundfile tokenizers lmdb fastapi pydantic
uv pip install zyphra-textnorm==0.3.2 descript-audio-codec==1.0.0
uv pip install -e B:\...\src\ZONOS3-Mini\model --no-deps
uv pip install imageio-ffmpeg           # ffmpeg binary: reference-audio decoding needs it
uv pip install soundcard sounddevice psutil
```

Key versions: Python 3.12.14, torch 2.9.1+cu128, torchaudio 2.9.1+cu128, transformers 4.57.3, descript-audio-codec 1.0.0, zyphra-textnorm 0.3.2, numpy 2.5.5, soundfile 0.14.0, lmdb 3.0.0, fastapi 0.165.2, pydantic 2.14.4.

GPU check: `2.9.1+cu128 True NVIDIA GeForce RTX 5080`, CUDA matmul OK, capability (12, 0).

Not installed: `kernels`, `fusealign-hub`, `pyicu-wheels` (not imported by the reference path); the Mini-SGLang server stack (flashinfer/tilelang) is Linux-only and was not attempted.

Upstream checkout:

```
git clone --filter=blob:none https://github.com/Zyphra/ZONOS3-Mini B:\...\src\ZONOS3-Mini
git -C ... checkout 77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74
git -C ... rev-parse HEAD  -> 77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74
```

Weights (HF `Zyphra/ZONOS3-Mini`, Apache-2.0) - space re-checked immediately before: B: 89.6 GB free.

```
python scripts\fetch_zonos_upstream.py   (snapshot_download, retry loop)
  allow: lm/zonos3_mini/{model.pth,params.json,tokenizer/*,text_rows/*}, autoencoder/generator.pt,
         autoencoder/heads/keep2_plain/*, speaker_encoders/ownmect_s2/*, registries/*
  first attempt: ChunkedEncodingError (IncompleteRead) on a 518 MB head file
  retry: "Fetching 13 files ... SNAPSHOT B:\...\models\hf\hub\models--Zyphra--ZONOS3-Mini\snapshots\2921b8821772b0bd10a04456863d21abf9d2f283"
```

Downloaded footprint: generator.pt 7960.6 MB, LM model.pth 1772.4 MB, keep2_plain head 518.5 MB, speaker encoder 50.3 MB, text rows/tokenizer small - ~10.3 GB. The HF port snapshot `e39d30df...` (in `B:\Auraloom-Backup-2026-12-06`) was not copied and not used.

### 5. Zonos reference run (whole utterance)

```
python -m zonos3.reference --model <snapshot>\lm\zonos3_mini --text "Hello from the reference." -o audio\zonos_upstream\cli_test.wav --device cuda
  first: FileNotFoundError (output directory did not exist) - created it
  then: 4.00 s, seed 1339348688, 68 rows, eos frame 57 -> cli_test.wav
```

### 6. Zonos streaming benchmark (`scripts\bench_stream_zonos.py`, upstream reference with on_audio prefix stream)

```
python scripts\bench_stream_zonos.py --mode cold --out results\zonos_upstream_cold.csv     (x3 processes)
python scripts\bench_stream_zonos.py --mode warm --reps 2 --out results\zonos_upstream_warmtest.csv
python scripts\bench_stream_zonos.py --mode warm --reps 10 --out results\zonos_upstream_warm.csv
```

Results: 3 cold runs and 80 warm runs, 0 errors. Warm first-chunk P50 219-587 ms by condition; RTF P50 0.52-0.77. Cold first-chunk P50 19 436 ms. Details: `ZONOS_UPSTREAM_BENCHMARK_RESULTS.md`.

### 7. ASR-based language evaluation

```
uv pip install faster-whisper soundfile   (into env\tools, Python 3.12.9)
python -c "from faster_whisper import WhisperModel; WhisperModel('Systran/faster-whisper-medium', device='cuda', compute_type='float16')"
  -> model downloaded to B:\...\models\hf and loaded on CUDA
uv pip install -U av            # faster-whisper's PyAV path was incompatible; then avoided PyAV entirely
python scripts\eval_asr.py results\smoke_cosyvoice3.json results\smoke_cosyvoice3_asr.json
  first attempt: TypeError: open() got an unexpected keyword argument 'metadata_errors' (PyAV version)
  fix: read PCM16 with the stdlib `wave` module and linearly resample to 16 kHz, pass a numpy array
  second attempt: UnicodeEncodeError printing Chinese/Russian to the cp1251 console -> write UTF-8 files instead
```

### 8. CosyVoice language smoke + benchmark

```
python scripts\smoke_cosyvoice3.py    -> 30/30 WAVs in audio\smoke\cosyvoice3, results\smoke_cosyvoice3.json
python scripts\eval_asr.py ...        -> results\smoke_cosyvoice3_asr.json
python scripts\bench_stream_cosyvoice.py --mode warm --reps 10 --out results\cosyvoice3_warm.csv
python scripts\bench_stream_cosyvoice.py --mode cold --out results\cosyvoice3_cold.csv   (x3 processes)
```

### 9. Real playback on the VB-CABLE test route

Route discovery (`soundcard.all_speakers()`, no system setting changed): `CABLE Input (VB-Audio Virtual Cable)` for output, its loopback for capture. `scripts\playback_probe.py` opens a private output stream on that device, records its loopback, and cross-correlates the recording with the exact samples played to estimate the device delay.

First attempts used a calibration tone and a threshold onset detector:
- `PortAudioError: Can't write to a callback stream` - calibration tried to write to the callback stream; fixed by calibrating through the Player.
- calibration was unstable (+333 ms, -101 ms across runs) and the onset detector fired on residual audio from the previous take (playback_start estimates below the buffer-ready time, which is impossible). Those attempts are rejected; the final method uses correlation with the played signal and no calibration tone.

## Errors seen and how they were handled

| Error | Where | Resolution |
|---|---|---|
| `ModuleNotFoundError: pkg_resources` (openai-whisper build) | cosyvoice3-venv install | install setuptools/wheel, retry with `--no-build-isolation` |
| `ChunkedEncodingError: IncompleteRead` | Zonos weights download | resumable retry loop (`fetch_zonos_upstream.py`), completed |
| `FileNotFoundError` for the output WAV | `zonos3.reference` CLI | created `audio\zonos_upstream` |
| `ValueError: Reference file must contain an audio stream supported by ffmpeg` | Zonos speaker conditioning | no `ffmpeg` on PATH; installed imageio-ffmpeg and exposed `ffmpeg.exe` at `B:\...\tools\ffmpeg` |
| `TypeError: open() got an unexpected keyword argument 'metadata_errors'` | faster-whisper via PyAV | bypass PyAV: stdlib `wave` + numpy resample |
| `UnicodeEncodeError: 'charmap' codec` | console prints of RU/ZH text | write UTF-8 files and read them with the file tool |
| `PortAudioError: Can't write to a callback stream` | playback calibration | calibrate through the `Player` (write + played-frames wait), not the raw callback stream |
| Playback-start estimates below the buffer-ready time (impossible) | threshold onset detection | rejected those attempts; final method cross-correlates the loopback recording with the exact played samples |
| Correlation delays inflated / `missing_frames` large | drain loop compared 48 kHz played frames against native-rate chunk samples; `played_frames` was not reset per rep | reset counters per rep and drain on the resampled written frames |

## Final state

- Documents: the 11 required documents exist in `B:\Auraloom-TTS-Research-2026-12-08\` (see the list at the end).
- Raw data: `results\zonos_upstream_{cold,warm}.csv` (3 + 80 runs), `results\cosyvoice3_{cold,warm}.csv` (3 + 80 runs), playback CSVs, chunk timelines in `results\raw_chunks\{zonos_upstream,cosyvoice3}\`, aggregate summaries (`*_summary.json`, `TTS_COMPARISON_METRICS.csv`), licence scans (`licenses_*`), ASR evaluations (`smoke_*_asr.json`, tables).
- Kept audio: `audio\smoke\{cosyvoice3,zonos3-upstream}\` (30 + 30 WAVs), `audio\zonos_upstream\`, `audio\cosyvoice3_bench\`, blind pack `quality_pack\blinded\` (60 WAVs + `key.csv`), reference copies `audio\ref\`.
- Disk: B: free went 101.6 -> 78.0 GB during the task (~23.6 GB used). The research directory is 82.1 GB in total, of which ~23.6 GB is new in this pass: cosyvoice3-venv ~6.8 GB, zonos-venv ~4.8 GB, Zonos upstream weights ~10.3 GB, Whisper-medium ~1.5 GB, ffmpeg ~80 MB, audio/results < 0.5 GB. This exceeds the task's ~15 GB guidance for the combined footprint; the largest single download (Zonos, ~10.3 GB) was below it, free space was re-checked and never below 78 GB, and no step was blocked for space. Flagged for the parent to decide.
- Empty header-only CSVs (`results\cosyvoice3.csv`, `results\zonos_upstream.csv`) are leftovers from the first playback attempts; the real playback data is in `*_playback.csv`.
- Deviations: torch cu128 instead of the CosyVoice requirements' cu121 pin (RTX 5080 needs sm_120); skips of `kernels`, `fusealign-hub`, `pyicu-wheels`, and the Linux-only Mini-SGLang server stack for Zonos.
- Unresolved: per-run playback start could not be established directly (route latency is measured, playback start is an estimate); no human listening; ASR/MT not re-measured.
- 30-minute load tests: Zonos 684 requests, 0 errors, TTFA P50 322 ms / P90 538 ms; CosyVoice 342 requests, 0 errors, TTFA P50 4 401 ms / P90 6 012 ms (`results\*_load_summary.csv`).
