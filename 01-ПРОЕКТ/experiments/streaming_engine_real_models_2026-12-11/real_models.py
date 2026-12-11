"""Real-model pieces shared by the Streaming Engine real-model validation.

This module is research code (not imported by the product). It loads the same
weights the product uses on this machine:

* ASR  - faster-whisper ``mobiuslabsgmbh/faster-whisper-large-v3-turbo``,
         ``int8_float16`` on CUDA, beam 1, no VAD - the product's Balanced ASR.
* MT   - Helsinki-NLP ``opus-mt-ru-es`` and ``opus-mt-es-ru`` on CPU, beam 1.
* TTS  - the product's own ``Zonos3Backend`` (``zonos3-mini``) at 24 kHz,
         conditioned on the owner's reference copy on B:.

Every stage is wrapped in a lock because the product has one GPU model stack:
two sessions may queue concurrently but never run two model calls at once.
The locks are part of what the real engine would see, not an artefact.

All PCM is mono float32 in [-1, 1]. Nothing here writes user data.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time

import numpy as np

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))
TOOLS = os.path.join(PROJECT, "tools")
for _path in (PROJECT, TOOLS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

OUT_ROOT = os.environ.get(
    "AURALOOM_REAL_MODELS_OUT",
    r"B:\Auraloom-Streaming-RealModels-2026-12-11")
WORK_DIR = os.path.join(OUT_ROOT, "work")
REFERENCE = os.path.join(WORK_DIR, "reference.wav")
USER_REFERENCE = os.path.join(
    os.environ.get("LOCALAPPDATA", ""), "Auraloom", "workspace",
    "reference.wav")

ENGINE_PYTHON = os.path.join(
    os.environ.get("LOCALAPPDATA", ""), "Auraloom", "engine", "Scripts",
    "python.exe")
LIVE_TRANSLATE = os.path.join(TOOLS, "live_translate.py")

ASR_MODEL = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
MT_MODELS = {"ru-es": "Helsinki-NLP/opus-mt-ru-es",
             "es-ru": "Helsinki-NLP/opus-mt-es-ru"}
TTS_ENGINE = "zonos3-mini"
SR_ASR = 16000
SR_TTS = 24000


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------


def resample_linear(audio: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if sr_from == sr_to or audio.size == 0:
        return audio
    n = int(round(audio.size * sr_to / float(sr_from)))
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    return np.interp(np.linspace(0.0, audio.size - 1, n),
                     np.arange(audio.size), audio).astype(np.float32)


def read_wav(path: str) -> tuple[np.ndarray, int]:
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return np.asarray(audio, dtype=np.float32).reshape(-1), int(sr)


def write_wav(path: str, audio: np.ndarray, sr: int) -> None:
    import soundfile as sf

    os.makedirs(os.path.dirname(path), exist_ok=True)
    sf.write(path, np.asarray(audio, dtype=np.float32), int(sr),
             subtype="PCM_16")


def to_int16_bytes(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


def from_int16_bytes(raw: bytes) -> np.ndarray:
    return (np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            / 32768.0)


# ---------------------------------------------------------------------------
# Text metrics
# ---------------------------------------------------------------------------

_TOKEN = re.compile(r"[^\w]+", re.UNICODE)


def normalize_text(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    text = _TOKEN.sub(" ", text)
    return " ".join(text.split())


def _edit_distance(ref: list, hyp: list) -> int:
    if not ref:
        return len(hyp)
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        current = [i]
        for j, h in enumerate(hyp, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (r != h)))
        previous = current
    return previous[-1]


def wer(reference: str, hypothesis: str) -> float:
    ref = normalize_text(reference).split()
    hyp = normalize_text(hypothesis).split()
    return _edit_distance(ref, hyp) / float(max(1, len(ref)))


def cer(reference: str, hypothesis: str) -> float:
    ref = list(normalize_text(reference).replace(" ", ""))
    hyp = list(normalize_text(hypothesis).replace(" ", ""))
    return _edit_distance(ref, hyp) / float(max(1, len(ref)))


def chrf(reference: str, hypothesis: str, n: int = 6) -> float:
    """Character n-gram F-score (chrF-like, n=6); 0..1, higher is better."""
    ref = normalize_text(reference)
    hyp = normalize_text(hypothesis)
    if not ref or not hyp:
        return 0.0
    scores = []
    for size in range(1, n + 1):
        ref_grams = [ref[i:i + size] for i in range(max(0, len(ref) - size + 1))]
        hyp_grams = [hyp[i:i + size] for i in range(max(0, len(hyp) - size + 1))]
        if not ref_grams or not hyp_grams:
            continue
        from collections import Counter

        common = Counter(ref_grams) & Counter(hyp_grams)
        hits = sum(common.values())
        precision = hits / float(len(hyp_grams))
        recall = hits / float(len(ref_grams))
        if precision + recall:
            scores.append(2 * precision * recall / (precision + recall))
    return float(sum(scores) / len(scores)) if scores else 0.0


# ---------------------------------------------------------------------------
# Process memory / VRAM
# ---------------------------------------------------------------------------


def process_memory_mb() -> dict:
    if os.name != "nt":
        return {"working_set_mb": 0.0, "private_mb": 0.0}
    import ctypes
    import ctypes.wintypes as wt

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wt.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wt.HANDLE, ctypes.POINTER(Counters), wt.DWORD]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(),
                                      ctypes.byref(counters),
                                      counters.cb):
        raise ctypes.WinError()
    return {"working_set_mb": round(counters.WorkingSetSize / 2**20, 1),
            "private_mb": round(counters.PrivateUsage / 2**20, 1)}


def vram_mb() -> dict:
    try:
        import torch

        if not torch.cuda.is_available():
            return {}
        return {
            "allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
            "reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1),
            "peak_allocated_mb": round(
                torch.cuda.max_memory_allocated() / 2**20, 1),
        }
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------------------
# Call recorder
# ---------------------------------------------------------------------------


class Calls:
    """Thread-safe per-key record of model calls (latency + text output).

    Bounded: only the last ``MAX_PER_KEY`` calls per key are kept, so a long
    soak cannot grow memory through the recorder itself.
    """

    MAX_PER_KEY = 2000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, list[dict]] = {}

    def add(self, key: str, **fields) -> None:
        with self._lock:
            bucket = self._data.setdefault(key, [])
            bucket.append(fields)
            if len(bucket) > self.MAX_PER_KEY:
                del bucket[:len(bucket) - self.MAX_PER_KEY]

    def last(self, key: str) -> dict:
        with self._lock:
            items = self._data.get(key) or []
            return dict(items[-1]) if items else {}

    def all(self, key: str) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._data.get(key, [])]

    def count(self, key: str) -> int:
        with self._lock:
            return len(self._data.get(key, []))


# ---------------------------------------------------------------------------
# Real models
# ---------------------------------------------------------------------------


class RealModels:
    """One loaded copy of ASR + MT + TTS, serialized like the product."""

    def __init__(self, reference: str = REFERENCE,
                 asr: bool = True, mt: bool = True, tts: bool = True,
                 log=print) -> None:
        self.log = log
        self.calls = Calls()
        self.locks = {"asr": threading.Lock(), "mt": threading.Lock(),
                      "tts": threading.Lock()}
        self.asr_model = None
        self.mt: dict[str, tuple] = {}
        self.tts = None
        self.reference = reference
        self.load_times: dict[str, float] = {}
        # Last synthesized audio per language (serialized TTS -> per direction).
        self.last_audio: dict[str, np.ndarray] = {}
        if asr:
            self._load_asr()
        if mt:
            self._load_mt()
        if tts:
            self._load_tts(reference)

    # ---------- loading ----------
    def _load_asr(self) -> None:
        from faster_whisper import WhisperModel

        started = time.time()
        self.asr_model = WhisperModel(ASR_MODEL, device="cuda",
                                      compute_type="int8_float16")
        self.load_times["asr_s"] = round(time.time() - started, 1)
        self.log(f"[real] ASR loaded in {self.load_times['asr_s']} s")

    def _load_mt(self) -> None:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        started = time.time()
        for pair, name in MT_MODELS.items():
            tokenizer = AutoTokenizer.from_pretrained(name)
            model = AutoModelForSeq2SeqLM.from_pretrained(
                name, dtype=torch.float32).eval()
            self.mt[pair] = (tokenizer, model)
        self.load_times["mt_s"] = round(time.time() - started, 1)
        self.log(f"[real] MT loaded in {self.load_times['mt_s']} s")

    def _load_tts(self, reference: str) -> None:
        import tts_backends

        started = time.time()
        self.tts = tts_backends.create(TTS_ENGINE)
        self.tts.load(reference)
        self.load_times["tts_s"] = round(time.time() - started, 1)
        self.log(f"[real] TTS loaded in {self.load_times['tts_s']} s")

    # ---------- stages ----------
    def transcribe(self, audio: np.ndarray, sr: int,
                   language: str | None) -> dict:
        audio = resample_linear(audio, int(sr), SR_ASR)
        peak = float(np.abs(audio).max()) if audio.size else 0.0
        if peak > 1e-4:
            audio = audio / peak * 0.7
        started = time.monotonic()
        with self.locks["asr"]:
            segs, info = self.asr_model.transcribe(
                audio, language=language, beam_size=1, vad_filter=False,
                condition_on_previous_text=False, temperature=0.0,
                compression_ratio_threshold=2.4, no_speech_threshold=0.6,
                log_prob_threshold=-1.0)
            items = list(segs)
        ms = int((time.monotonic() - started) * 1000)
        speech = [s for s in items
                  if getattr(s, "no_speech_prob", 0.0) < 0.6
                  and getattr(s, "avg_logprob", -1.0) > -1.2
                  and getattr(s, "compression_ratio", 0.0) <= 2.4]
        text = " ".join(s.text.strip() for s in speech).strip()
        detected = (getattr(info, "language", "") or "").lower()
        result = {"text": text, "lang": detected or (language or ""),
                  "ms": ms, "duration_ms": int(audio.size / SR_ASR * 1000)}
        self.calls.add(f"asr:{language}", **result)
        return result

    def translate(self, text: str, pair: str) -> dict:
        import torch

        tokenizer, model = self.mt[pair]
        started = time.monotonic()
        with self.locks["mt"]:
            batch = tokenizer([text], return_tensors="pt", padding=True)
            words = max(1, len(text.split()))
            with torch.inference_mode():
                out = model.generate(
                    **batch, max_new_tokens=max(128, min(512, 4 * words + 32)),
                    num_beams=1)
            result = tokenizer.batch_decode(
                out, skip_special_tokens=True)[0].strip()
        ms = int((time.monotonic() - started) * 1000)
        record = {"text": result, "src": text, "ms": ms}
        self.calls.add(f"mt:{pair}", **record)
        return record

    def synthesize(self, text: str, lang: str, params: dict | None = None):
        """Yield 24 kHz AudioChunk objects from the real Zonos backend."""
        from auraloom_stream.core.types import AudioChunk

        if params is None:
            import live_translate as lt

            _tone, params = lt._tone_params(text, "", 2)
        started = time.monotonic()
        first_ms = None
        total_frames = 0
        index = 0
        collected: list[np.ndarray] = []
        with self.locks["tts"]:
            for part in self.tts.stream(text, lang, params or {}):
                part = np.asarray(part, dtype=np.float32).reshape(-1)
                if part.size == 0:
                    continue
                if first_ms is None:
                    first_ms = int((time.monotonic() - started) * 1000)
                total_frames += int(part.size)
                collected.append(part)
                yield AudioChunk(pcm=part, sample_rate=SR_TTS, seq=index,
                                 final=False)
                index += 1
        total_ms = int((time.monotonic() - started) * 1000)
        self.last_audio[lang] = (np.concatenate(collected) if collected
                                 else np.zeros(0, dtype=np.float32))
        self.calls.add(f"tts:{lang}", text=text, first_ms=first_ms,
                       total_ms=total_ms, frames=total_frames,
                       chunks=index)

    def close(self) -> None:
        try:
            if self.tts is not None:
                self.tts.unload()
        except Exception:  # noqa: BLE001
            pass
        self.tts = None
        self.asr_model = None
        self.mt.clear()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Adapters for auraloom_stream
# ---------------------------------------------------------------------------


def make_adapters(models: RealModels):
    from auraloom_stream.core.adapters import AdapterSet, AsrResult

    class Asr:
        def transcribe(self, pcm, sample_rate, language, partial, token):
            token.raise_if_cancelled()
            result = models.transcribe(pcm, sample_rate, language)
            token.raise_if_cancelled()
            return AsrResult(text=result["text"], lang=result["lang"],
                             duration_ms=result["duration_ms"])

    class Mt:
        def translate(self, text, src, dst, context, token):
            token.raise_if_cancelled()
            pair = f"{src}-{dst}"
            if pair not in models.mt:
                pair = "ru-es" if src == "ru" else "es-ru"
            result = models.translate(text, pair)
            token.raise_if_cancelled()
            return result["text"]

    class Tts:
        def stream(self, text, lang, params, token):
            for chunk in models.synthesize(text, lang, params.to_dict()
                                           if hasattr(params, "to_dict")
                                           else params):
                if token.is_set():
                    return
                yield chunk

    return AdapterSet(asr=Asr(), mt=Mt(), tts=Tts())


__all__ = [
    "PROJECT", "TOOLS", "OUT_ROOT", "WORK_DIR", "REFERENCE",
    "USER_REFERENCE", "ENGINE_PYTHON", "LIVE_TRANSLATE", "ASR_MODEL",
    "MT_MODELS", "TTS_ENGINE", "SR_ASR", "SR_TTS", "resample_linear",
    "read_wav", "write_wav", "to_int16_bytes", "from_int16_bytes",
    "normalize_text", "wer", "cer", "chrf", "process_memory_mb", "vram_mb",
    "Calls", "RealModels", "make_adapters",
]
