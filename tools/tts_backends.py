"""Единый слой TTS-движков Auraloom.

Зачем отдельный модуль: XTTS-v2 и Qwen3-TTS устроены по-разному (разные
библиотеки, способы клонирования голоса, формат reference и параметры
синтеза), но живой перевод должен работать с ними одинаково.

Контракт движка (класс `TtsBackend`):

    load(reference, device)      — загрузить веса и подготовить голос;
    unload()                     — выгрузить модель, освободить RAM/VRAM;
    warmup(lang)                 — прогреть (первый синтез выбрасывается);
    stream(text, lang, params)   — итератор numpy float32 чанков 24 кГц;
    synth(text, lang, params)    — то же, но одним массивом;
    set_reference(reference)     — сменить голос без перезагрузки весов;
    supports(lang)               — поддерживает ли движок язык синтеза;
    stats()                      — время загрузки, VRAM, параметры.

Важно: reference пользователя НИКОГДА не перезаписывается. Для Qwen
готовится отдельный адаптированный wav в подпапке `tts_ref/`.

Лицензии:
  * XTTS-v2 — Coqui Public Model License (некоммерческая), веса не
    распространяются вместе с Auraloom, качаются из официального кэша HF.
  * Qwen3-TTS 0.6B/1.7B — Apache-2.0 (код и веса), распространение разрешено;
    модель всё равно ставится через официальный репозиторий с проверкой
    целостности, чтобы совпадала версия.
"""

from __future__ import annotations

import gc
import glob
import os
import time
from typing import Iterator

import numpy as np

SAMPLE_RATE = 24_000
# Qwen обучался на клонировании с 3+ секунд речи; берём с запасом, но не
# тащим в промпт полминуты (это только замедляет загрузку).
QWEN_REF_MAX_SEC = 20.0
QWEN_REF_MIN_SEC = 1.0


# ---------------------------------------------------------------------------
# Описание движков (единый источник правды для движка и Model Manager)
# ---------------------------------------------------------------------------

ENGINE_SPECS: dict[str, dict] = {
    "xtts": {
        "id": "xtts",
        "title": "XTTS-v2",
        "short": "XTTS-v2",
        "repo": "tts-hub/XTTS-v2",
        "kind": "xtts",
        "license": "Coqui Public Model License (некоммерческая)",
        "weights_redistributable": False,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "pl", "tr",
                      "nl", "cs", "ar", "zh", "hu", "ko", "ja", "hi"],
        "streaming": True,
        "clone": True,
        "size_mb": 1900,
        "ram_mb": 2600,
        "vram_mb": 2400,
        "devices": ["CUDA", "CPU"],
        "note": "Основной движок: клон голоса, потоковый синтез.",
    },
    "qwen3-tts-0.6b": {
        "id": "qwen3-tts-0.6b",
        "title": "Qwen3-TTS 0.6B",
        "short": "Qwen 0.6B",
        "repo": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "kind": "qwen",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja", "ko"],
        "streaming": False,
        "clone": True,
        "size_mb": 1400,
        "ram_mb": 2600,
        "vram_mb": 2200,
        "devices": ["CUDA", "CPU"],
        "extra_repos": ["Qwen/Qwen3-TTS-Tokenizer-12Hz"],
        "note": "Лёгкая версия Qwen3-TTS: клон по 3-секундному образцу.",
    },
    "qwen3-tts-1.7b": {
        "id": "qwen3-tts-1.7b",
        "title": "Qwen3-TTS 1.7B",
        "short": "Qwen 1.7B",
        "repo": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "kind": "qwen",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja", "ko"],
        "streaming": False,
        "clone": True,
        "size_mb": 3900,
        "ram_mb": 5200,
        "vram_mb": 3800,
        "devices": ["CUDA", "CPU"],
        "extra_repos": ["Qwen/Qwen3-TTS-Tokenizer-12Hz"],
        "note": "Старшая версия Qwen3-TTS: лучше интонация, больше VRAM.",
    },
}

ENGINE_IDS = tuple(ENGINE_SPECS)

# Языки Auraloom -> названия языков в API Qwen3-TTS.
QWEN_LANGS = {
    "ru": "Russian",
    "en": "English",
    "es": "Spanish",
    "de": "German",
    "fr": "French",
    "it": "Italian",
    "pt": "Portuguese",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
}

XTTS_LANG_CODES = {"zh": "zh-cn"}


def engine_spec(engine_id: str) -> dict:
    spec = ENGINE_SPECS.get(engine_id)
    if spec is None:
        raise RuntimeError(f"неизвестный TTS-движок: {engine_id!r}")
    return spec


def engine_ids() -> list[str]:
    return list(ENGINE_IDS)


def hf_hub_dir() -> str:
    env = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if env:
        return os.path.expanduser(env)
    home = os.environ.get("HF_HOME")
    if home:
        return os.path.join(os.path.expanduser(home), "hub")
    return os.path.expanduser(r"~\.cache\huggingface\hub")


def hf_snapshot(repo: str) -> str:
    """Локальная папка снапшота модели или пустая строка."""
    base = os.path.join(hf_hub_dir(), "models--" + repo.replace("/", "--"))
    snaps = sorted(glob.glob(os.path.join(base, "snapshots", "*")))
    for snap in reversed(snaps):
        if os.path.isdir(snap) and os.listdir(snap):
            return snap
    return ""


def model_installed(engine_id: str) -> bool:
    spec = engine_spec(engine_id)
    repos = [spec["repo"]] + list(spec.get("extra_repos") or [])
    return all(bool(hf_snapshot(repo)) for repo in repos)


def languages_for(engine_id: str) -> list[str]:
    return list(engine_spec(engine_id)["languages"])


# ---------------------------------------------------------------------------
# Reference
# ---------------------------------------------------------------------------

def _resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    n = max(1, int(round(len(audio) * dst / float(src))))
    x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def _energy_trim(audio: np.ndarray, sr: int) -> np.ndarray:
    """Срезать тишину по краям (Qwen не любит длинные паузы в промпте)."""
    if audio.size == 0:
        return audio
    frame = max(1, int(sr * 0.02))
    n = len(audio) // frame
    if n <= 2:
        return audio
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    if peak <= 0:
        return audio
    mask = rms >= max(peak * 0.03, 1e-4)
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return audio
    start = max(0, int(idx[0]) * frame - frame)
    end = min(len(audio), (int(idx[-1]) + 2) * frame)
    return audio[start:end]


def read_reference_text(path: str) -> str:
    """Текст, произнесённый в reference (если он сохранён рядом).

    Voice Studio не хранит расшифровку автоматически, поэтому:
      1. `<reference>.txt` рядом с образцом;
      2. `reference.txt` в той же папке;
      3. пустая строка — тогда Qwen клонирует только по эмбеддингу.
    """
    for candidate in (path + ".txt", os.path.join(os.path.dirname(path),
                                                  "reference.txt")):
        try:
            if os.path.isfile(candidate):
                with open(candidate, encoding="utf-8") as fh:
                    text = fh.read().strip()
                if text:
                    return text
        except Exception:
            continue
    return ""


def prepare_reference(src: str, engine_id: str,
                      max_seconds: float = QWEN_REF_MAX_SEC) -> dict:
    """Привести пользовательский образец к виду, который ждёт движок.

    Оригинал не изменяется. Результат — отдельный wav в `<папка>/tts_ref/`.
    Возвращает {"path", "text", "seconds", "adapted"} или бросает понятную
    ошибку, если образец непригоден.
    """
    import soundfile as sf

    if not src or not os.path.isfile(src):
        raise RuntimeError("нет файла образца голоса")
    audio, sr = sf.read(src, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size == 0 or int(sr or 0) <= 0:
        raise RuntimeError("образец голоса пустой или повреждён")
    audio = _resample(audio, int(sr), SAMPLE_RATE)
    audio = _energy_trim(audio, SAMPLE_RATE)
    seconds = len(audio) / float(SAMPLE_RATE)
    if seconds < QWEN_REF_MIN_SEC:
        raise RuntimeError(
            f"образец слишком короткий: {seconds:.2f} с, нужно не меньше "
            f"{QWEN_REF_MIN_SEC:.0f} с чистой речи")
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    if peak < 1e-4:
        raise RuntimeError("в образце нет звука (тишина)")
    limit = int(max_seconds * SAMPLE_RATE)
    clipped = len(audio) > limit
    if clipped:
        audio = audio[:limit]
    # Нормализуем, чтобы Qwen не зависел от громкости записи.
    audio = audio / max(peak, 1e-6) * 0.92
    out_dir = os.path.join(os.path.dirname(src) or ".", "tts_ref")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{engine_id}_reference.wav")
    sf.write(out, audio, SAMPLE_RATE, subtype="PCM_16")
    return {"path": out, "text": read_reference_text(src),
            "seconds": len(audio) / float(SAMPLE_RATE), "adapted": True,
            "source": src, "clipped": clipped}


def _ref_sig(path: str) -> tuple:
    try:
        st = os.stat(path)
        return (os.path.abspath(path), int(st.st_size), int(st.st_mtime))
    except OSError:
        return ("", 0, 0)


# ---------------------------------------------------------------------------
# Базовый класс
# ---------------------------------------------------------------------------

class TtsBackend:
    """Общий контракт. Наследники реализуют load/stream/set_reference."""

    kind = "base"

    def __init__(self, engine_id: str) -> None:
        self.spec = engine_spec(engine_id)
        self.id = engine_id
        self.title = self.spec["title"]
        self.sample_rate = SAMPLE_RATE
        self.model = None
        self.reference = ""
        self.reference_sig: tuple = ("", 0, 0)
        self.reference_seconds = 0.0
        self.reference_text = ""
        self.load_ms = 0
        self.unload_ms = 0
        self.warmup_ms = 0
        self.last_synth_ms = 0
        self.last_first_chunk_ms = 0
        self.last_audio_seconds = 0.0
        self._loaded = False

    # -- состояние ---------------------------------------------------------
    @property
    def loaded(self) -> bool:
        return bool(self._loaded and self.model is not None)

    def supports(self, lang: str) -> bool:
        return (lang or "") in self.spec["languages"]

    def stats(self) -> dict:
        vram = 0.0
        vram_alloc = 0.0
        try:
            import torch
            if torch.cuda.is_available():
                vram = torch.cuda.memory_reserved() / (1024.0 * 1024.0)
                vram_alloc = torch.cuda.memory_allocated() / (1024.0 * 1024.0)
        except Exception:
            pass
        return {
            "engine": self.id,
            "loaded": self.loaded,
            "load_ms": self.load_ms,
            "unload_ms": self.unload_ms,
            "warmup_ms": self.warmup_ms,
            "last_synth_ms": self.last_synth_ms,
            "first_chunk_ms": self.last_first_chunk_ms,
            "audio_seconds": round(self.last_audio_seconds, 2),
            "vram_mb": round(vram, 1),
            "vram_allocated_mb": round(vram_alloc, 1),
            "reference_seconds": round(self.reference_seconds, 2),
            "reference_text": bool(self.reference_text),
            "streaming": bool(self.spec.get("streaming")),
        }

    # -- обязательные методы ----------------------------------------------
    def load(self, reference: str, device: str = "cuda") -> None:
        raise NotImplementedError

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        raise NotImplementedError

    def synth(self, text: str, lang: str, params: dict | None = None
              ) -> np.ndarray:
        parts = list(self.stream(text, lang, params))
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32)

    def set_reference(self, reference: str) -> bool:
        raise NotImplementedError

    def warmup(self, lang: str) -> None:
        return None

    # -- общее -------------------------------------------------------------
    def _free(self) -> None:
        self.model = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass

    def unload(self) -> None:
        t0 = time.time()
        self._release()
        self.unload_ms = int((time.time() - t0) * 1000)
        self._loaded = False

    def _release(self) -> None:
        self.model = None
        gc.collect()


# ---------------------------------------------------------------------------
# XTTS-v2
# ---------------------------------------------------------------------------

class XttsBackend(TtsBackend):
    """Coqui XTTS-v2: клон голоса по reference.wav, потоковый синтез."""

    kind = "xtts"

    def __init__(self) -> None:
        super().__init__("xtts")
        self.gpt_latent = None
        self.spk_emb = None
        self._stream_chunk = 10

    def load(self, reference: str, device: str = "cuda") -> None:
        import glob as _glob
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        t0 = time.time()
        hf = hf_hub_dir()
        snaps = _glob.glob(os.path.join(
            hf, "models--tts-hub--XTTS-v2", "snapshots", "*"))
        if not snaps:
            raise RuntimeError(
                f"нет модели XTTS-v2 в кэше HuggingFace ({hf}). "
                "Установите модель на странице «Модели».")
        snap = snaps[0]
        try:
            import xtts_clone
            xtts_clone.patch_torchaudio()
        except Exception:
            pass
        cfg = XttsConfig()
        cfg.load_json(os.path.join(snap, "config.json"))
        self.model = Xtts.init_from_config(cfg)
        self.model.load_checkpoint(cfg, checkpoint_dir=snap,
                                   vocab_path=os.path.join(snap, "vocab.json"))
        try:
            import torch
            if torch.cuda.is_available():
                self.model.cuda()
            else:
                self.model.to("cpu")
        except Exception:
            pass
        self._apply_reference(reference)
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def _apply_reference(self, reference: str) -> None:
        if not reference or not os.path.isfile(reference):
            raise RuntimeError(f"reference не найден: {reference}")
        self.gpt_latent, self.spk_emb = self.model.get_conditioning_latents(
            audio_path=[reference])
        self.reference = reference
        self.reference_sig = _ref_sig(reference)
        try:
            import soundfile as sf
            info = sf.info(reference)
            self.reference_seconds = float(info.frames) / float(info.samplerate)
        except Exception:
            self.reference_seconds = 0.0
        self.reference_text = read_reference_text(reference)

    def set_reference(self, reference: str) -> bool:
        if not reference or not os.path.isfile(reference):
            return False
        if _ref_sig(reference) == self.reference_sig and self.spk_emb is not None:
            return True
        self._apply_reference(reference)
        return True

    def warmup(self, lang: str) -> None:
        t0 = time.time()
        try:
            code = XTTS_LANG_CODES.get(lang, lang or "es")
            for _chunk in self.model.inference_stream(
                    "Hola, ¿qué tal?", code, self.gpt_latent, self.spk_emb,
                    stream_chunk_size=self._stream_chunk,
                    overlap_wav_len=2048,
                    temperature=0.75, top_p=0.86, top_k=50,
                    speed=1.0, repetition_penalty=10.0):
                break
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded:
            raise RuntimeError("XTTS-v2 не загружен")
        code = XTTS_LANG_CODES.get(lang, lang or "es")
        kwargs = dict(params or {})
        t0 = time.time()
        first = None
        produced = 0
        for chunk in self.model.inference_stream(
                text, code, self.gpt_latent, self.spk_emb,
                stream_chunk_size=self._stream_chunk,
                overlap_wav_len=2048, **kwargs):
            audio = chunk.detach().cpu().numpy().astype(np.float32)
            if first is None:
                first = int((time.time() - t0) * 1000)
            produced += len(audio)
            yield audio
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(self.sample_rate)

    def _release(self) -> None:
        self.gpt_latent = None
        self.spk_emb = None
        super()._release()


# ---------------------------------------------------------------------------
# Qwen3-TTS
# ---------------------------------------------------------------------------

class QwenBackend(TtsBackend):
    """Qwen3-TTS Base: клон голоса через общий промпт.

    Официальный API: `Qwen3TTSModel.generate_voice_clone`. Если рядом с
    reference есть текст (`reference.txt`), используется точный режим;
    иначе — `x_vector_only_mode` (только эмбеддинг говорящего).
    """

    kind = "qwen"

    def __init__(self, engine_id: str) -> None:
        super().__init__(engine_id)
        self._prompt = None
        self._device = "cuda"
        # В qwen-tts 0.1.1 публичного потокового API нет: generate_voice_clone
        # возвращает готовый массив, поэтому отдаём его кусками по 0,5 с.
        self._supports_stream = False

    def load(self, reference: str, device: str = "cuda") -> None:
        try:
            from qwen_tts import Qwen3TTSModel
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "пакет qwen-tts не установлен в окружении движка: "
                f"{type(exc).__name__}: {exc}") from exc
        import torch

        t0 = time.time()
        self._device = device
        use_cuda = device != "cpu" and torch.cuda.is_available()
        dtype = torch.bfloat16 if use_cuda else torch.float32
        repo = self.spec["repo"]
        local = hf_snapshot(repo)
        kwargs = {"device_map": "cuda:0" if use_cuda else "cpu", "dtype": dtype}
        try:
            self.model = Qwen3TTSModel.from_pretrained(local or repo, **kwargs)
        except TypeError:
            kwargs.pop("device_map", None)
            self.model = Qwen3TTSModel.from_pretrained(local or repo, **kwargs)
        prepared = prepare_reference(reference, self.id)
        self._apply_prompt(prepared)
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def _apply_prompt(self, prepared: dict) -> None:
        text = prepared.get("text") or ""
        kwargs = {
            "ref_audio": prepared["path"],
            "x_vector_only_mode": not bool(text),
        }
        if text:
            kwargs["ref_text"] = text
        try:
            self._prompt = self.model.create_voice_clone_prompt(**kwargs)
        except TypeError:
            # В старых сборках пакета аргумента x_vector_only_mode нет.
            kwargs.pop("x_vector_only_mode", None)
            if not text:
                raise RuntimeError(
                    "Qwen3-TTS требует текст образца: положите "
                    "reference.txt рядом с reference.wav")
            self._prompt = self.model.create_voice_clone_prompt(**kwargs)
        self.reference = prepared["path"]
        self.reference_sig = _ref_sig(prepared["path"])
        self.reference_seconds = prepared.get("seconds") or 0.0
        self.reference_text = text

    def set_reference(self, reference: str) -> bool:
        try:
            prepared = prepare_reference(reference, self.id)
            self._apply_prompt(prepared)
            return True
        except Exception:
            return False

    def warmup(self, lang: str) -> None:
        code = QWEN_LANGS.get(lang)
        if not code:
            return
        t0 = time.time()
        try:
            for _ in self.stream("Hola, ¿qué tal?", lang,
                                 {"temperature": 0.7, "top_p": 0.9}):
                break
        except Exception:
            pass
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded or self._prompt is None:
            raise RuntimeError(f"{self.title} не загружен")
        code = QWEN_LANGS.get(lang)
        if not code:
            raise RuntimeError(
                f"{self.title} не поддерживает язык «{lang}»: доступны "
                + ", ".join(sorted(QWEN_LANGS)))
        kwargs = _qwen_params(params)
        t0 = time.time()
        first = None
        produced = 0
        # Официальный API поддерживает потоковую генерацию. Флаг `stream`
        # появился в определённой версии пакета, поэтому проверяем его
        # один раз и при отсутствии откатываемся на целый синтез.
        streamed = False
        if self._supports_stream is not False:
            try:
                chunks = self.model.generate_voice_clone(
                    text=text, language=code, voice_clone_prompt=self._prompt,
                    stream=True, **kwargs)
                if hasattr(chunks, "__iter__") and not isinstance(chunks, tuple):
                    streamed = True
                    self._supports_stream = True
                    for item in chunks:
                        audio = _as_audio(item)
                        if audio is None:
                            continue
                        if first is None:
                            first = int((time.time() - t0) * 1000)
                        produced += len(audio)
                        yield audio
            except TypeError:
                self._supports_stream = False
            except Exception:
                self._supports_stream = False
        if not streamed:
            wavs, sr = self.model.generate_voice_clone(
                text=text, language=code, voice_clone_prompt=self._prompt,
                **kwargs)
            audio = _as_audio((wavs[0] if isinstance(wavs, (list, tuple))
                               else wavs))
            if audio is not None:
                audio = _resample(audio, int(sr or self.sample_rate),
                                  self.sample_rate)
                # Отдаём кусками по 0,5 с, чтобы существующая очередь
                # аудиочанков работала одинаково для обоих движков.
                step = max(1, int(self.sample_rate * 0.5))
                first = int((time.time() - t0) * 1000)
                for start in range(0, len(audio), step):
                    part = audio[start:start + step]
                    produced += len(part)
                    yield part
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(self.sample_rate)

    def _release(self) -> None:
        self._prompt = None
        super()._release()


def _qwen_params(params: dict | None) -> dict:
    """Оставить только параметры, которые понимает Qwen/Transformers."""
    out: dict = {}
    for key in ("temperature", "top_p", "top_k", "repetition_penalty",
                "max_new_tokens"):
        if params and params.get(key) is not None:
            out[key] = params[key]
    return out


def _as_audio(item) -> np.ndarray | None:
    """Достать numpy-массив из ответа Qwen (ndarray/tuple/tensor)."""
    if item is None:
        return None
    if isinstance(item, tuple):
        for part in item:
            audio = _as_audio(part)
            if audio is not None:
                return audio
        return None
    if hasattr(item, "detach"):
        item = item.detach().cpu().numpy()
    audio = np.asarray(item, dtype=np.float32).reshape(-1)
    return audio if audio.size else None


# ---------------------------------------------------------------------------
# Фабрика
# ---------------------------------------------------------------------------

def create(engine_id: str) -> TtsBackend:
    spec = engine_spec(engine_id)
    if spec["kind"] == "xtts":
        return XttsBackend()
    if spec["kind"] == "qwen":
        return QwenBackend(engine_id)
    raise RuntimeError(f"движок {engine_id} не реализован")
