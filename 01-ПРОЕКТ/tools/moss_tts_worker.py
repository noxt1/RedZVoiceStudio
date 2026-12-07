"""MOSS-TTS-Realtime в отдельном процессе.

Зачем отдельный процесс: модели нужен `transformers==5.0.0`, а движок
Auraloom работает на 4.57 (на нём держатся XTTS и Qwen3-TTS). Обновлять
transformers в движке нельзя — сломаются остальные движки. Поэтому MOSS
живёт в своём процессе, а `tts_backends.MossRealtimeBackend` общается с ним
по stdin/stdout JSON-строками.

Протокол:

    -> {"cmd": "speak", "text": "...", "lang": "es", ...параметры}
    <- {"event": "audio", "pcm": "<base64 int16 24 кГц mono>", "ms": 1234}
    -> {"cmd": "quit"}

Запуск (пути передаёт движок):

    PYTHONPATH=<moss-py> python tools/moss_tts_worker.py \
        --root <MOSS-TTS> --model <snapshot> --codec <snapshot> \
        --reference <tts_ref/*.wav> --device cuda
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time

import numpy as np
import soundfile as sf
import torch
import torchaudio

SAMPLE_RATE = 24_000


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _patch_audio_loader() -> None:
    """torchaudio.load падает на несовпадении torchcodec; грузим soundfile."""
    import inferencer

    def _load_audio(self, audio_path, target_sample_rate):
        wav, sr = sf.read(audio_path, dtype="float32", always_2d=True)
        tensor = torch.from_numpy(wav.T.copy())
        if sr != target_sample_rate:
            tensor = torchaudio.functional.resample(tensor, sr,
                                                    target_sample_rate)
        if tensor.ndim == 2 and tensor.shape[0] > 1:
            tensor = tensor.mean(dim=0, keepdim=True)
        return tensor

    inferencer.MossTTSRealtimeInference._load_audio = _load_audio


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="папка MOSS-TTS из GitHub")
    ap.add_argument("--model", required=True)
    ap.add_argument("--codec", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()

    for path in (os.path.join(args.root, "moss_tts_realtime"), args.root):
        if path not in sys.path:
            sys.path.insert(0, path)
    _patch_audio_loader()

    from transformers import AutoModel, AutoTokenizer
    from transformers.utils import logging as hf_logging
    from mossttsrealtime.modeling_mossttsrealtime import MossTTSRealtime
    from inferencer import MossTTSRealtimeInference

    hf_logging.disable_progress_bar()
    hf_logging.set_verbosity_error()

    device = args.device
    if device != "cpu" and not torch.cuda.is_available():
        device = "cpu"
    dtype = torch.bfloat16 if device == "cuda" else torch.float32

    t0 = time.time()
    model = MossTTSRealtime.from_pretrained(
        args.model, attn_implementation="sdpa", torch_dtype=dtype)
    model = model.to(device).eval()
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    codec = AutoModel.from_pretrained(
        args.codec, trust_remote_code=True).eval().to(device)
    inferencer = MossTTSRealtimeInference(
        model, tokenizer, max_length=5000, codec=codec,
        codec_sample_rate=SAMPLE_RATE,
        codec_encode_kwargs={"chunk_duration": 8})
    vram = (torch.cuda.memory_allocated() / (1024 * 1024)
            if device == "cuda" else 0)
    emit({"event": "ready", "load_ms": int((time.time() - t0) * 1000),
          "device": device, "vram_mb": round(vram, 1)})

    def decode(tokens) -> np.ndarray:
        out = torch.tensor(tokens).to(device)
        decoded = codec.decode(out.permute(1, 0), chunk_duration=8)
        audio = decoded["audio"] if isinstance(decoded, dict) \
            else getattr(decoded, "audio", decoded)
        audio = audio[0] if isinstance(audio, (list, tuple)) else audio
        if hasattr(audio, "detach"):
            audio = audio.detach().cpu().float().numpy()
        audio = np.asarray(audio, dtype=np.float32)
        if audio.ndim > 1:
            axis = 0 if audio.shape[0] <= audio.shape[1] else -1
            audio = audio.mean(axis=axis)
        return audio.reshape(-1)

    def pick(msg: dict, key: str, default, cast):
        value = msg.get(key)
        return default if value is None else cast(value)

    def speak(msg: dict) -> None:
        t0 = time.time()
        audio = np.zeros(0, dtype=np.float32)
        for tokens in inferencer.generate(
                text=[msg.get("text", "")],
                reference_audio_path=[msg.get("reference") or args.reference],
                max_length=pick(msg, "max_length", 5000, int),
                temperature=pick(msg, "temperature", 0.8, float),
                top_p=pick(msg, "top_p", 0.6, float),
                top_k=pick(msg, "top_k", 30, int),
                repetition_penalty=pick(msg, "repetition_penalty", 1.1, float),
                repetition_window=50, device=device):
            audio = np.concatenate((audio, decode(tokens)))
        if device == "cuda":
            torch.cuda.synchronize()
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        emit({"event": "audio", "ms": int((time.time() - t0) * 1000),
              "audio_seconds": round(len(audio) / float(SAMPLE_RATE), 3),
              "pcm": base64.b64encode(pcm.tobytes()).decode("ascii")})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception as exc:  # noqa: BLE001
            emit({"event": "error", "message": f"bad json: {exc}"})
            continue
        if not isinstance(msg, dict):
            emit({"event": "error",
                  "message": f"expected JSON object, got {type(msg).__name__}"})
            continue
        cmd = msg.get("cmd")
        if cmd == "quit":
            break
        if cmd != "speak":
            emit({"event": "error", "message": f"unknown cmd: {cmd!r}"})
            continue
        try:
            speak(msg)
        except Exception as exc:  # noqa: BLE001
            emit({"event": "error",
                  "message": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
