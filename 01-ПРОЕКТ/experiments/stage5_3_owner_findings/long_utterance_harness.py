"""Stage 5.3: воспроизводимый прогон длинной речи через реальный конвейер.

Строит тестовые записи ОДИН раз (реальный TTS по текстам матрицы), затем
прогоняет каждую через настоящий `Engine.process_outgoing` указанного дерева
проекта и печатает ТОЛЬКО метрики этапов: длительность, число слов/предложений,
WER ASR, полноту MT, длительность и число чанков TTS. Тексты фраз в вывод не
попадают.

Матрица длин: 2–3 с, 8–12 с, 20–30 с, 45–60 с (последняя — склейка готовых
записей того же голоса), плюс варианты без пауз и с паузами задаются текстом.

    set AURALOOM_REFERENCE=<ваш reference.wav>
    python long_utterance_harness.py <project_dir> <tag> [key1,key2]

Требует установленный движок Auraloom (torch, faster-whisper, transformers) и
модели в кэше HuggingFace. Записи создаются в ``wavs/`` рядом со скриптом и
переиспользуются всеми вариантами, поэтому сравнение old/new идёт на ОДНИХ И
ТЕХ ЖЕ исходниках. Пользовательские данные не изменяются: reference
копируется в temp, рабочая папка приложения подменяется локальной.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WAVDIR = os.path.join(HERE, "wavs")
REF = os.path.join(HERE, "reference_copy.wav")

TEXTS = {
    "t1_short": "Привет, как у тебя дела?",
    "t2_medium": "Мы встретились у старого моста. Поезд опоздал на двадцать минут.",
    "t3_long": "Мария спросила, где находится гостиница? Цена билета триста рублей. Мы подождали ещё десять минут и пошли к площади.",
    "t4_compound": "Сначала мы вышли из дома и повернули налево. Потом я вспомнил, что забыл ключи, и пришлось вернуться. Мария позвонила и сказала, что поезд уже пришёл. Мы бежали через мост, потому что времени оставалось мало. На вокзале мы купили билеты за триста рублей. Проводник проверил документы и показал наш вагон. Наконец мы сели и поехали в сторону города.",
}


def norm_words(text: str) -> list[str]:
    text = (text or "").lower().replace("ё", "е")
    text = re.sub(r"[^0-9a-zа-я ]+", " ", text)
    return [w for w in text.split() if w]


def edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, wa in enumerate(a, 1):
        cur = [i]
        for j, wb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (wa != wb)))
        prev = cur
    return prev[-1]


def sentences(text: str) -> int:
    return len([p for p in re.split(r"(?<=[.!?…])\s+", (text or "").strip())
                if p.strip()])


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    proj, tag = sys.argv[1], sys.argv[2]
    sys.path.insert(0, os.path.join(proj, "tools"))
    sys.path.insert(0, proj)
    os.environ["AURALOOM_WORKSPACE"] = os.path.join(HERE, "ws_" + tag)
    os.makedirs(os.environ["AURALOOM_WORKSPACE"], exist_ok=True)

    import numpy as np
    import soundfile as sf
    import live_translate as lt
    import tts_backends as tb

    events: list[dict] = []
    lt.emit = lambda payload: events.append(payload)  # noqa: E731

    if not os.path.isfile(REF):
        source = os.environ.get("AURALOOM_REFERENCE", "")
        if not source or not os.path.isfile(source):
            print("нужен AURALOOM_REFERENCE=<reference.wav>", file=sys.stderr)
            return 2
        import shutil
        shutil.copy2(source, REF)

    eng = lt.Engine()
    meta_path = os.path.join(WAVDIR, "meta.json")
    os.makedirs(WAVDIR, exist_ok=True)
    if not os.path.isfile(meta_path):
        eng.load(REF)
        meta = {}
        for key, text in TEXTS.items():
            parts = list(eng.tts_backend.stream(text, "ru", {}))
            audio = (np.concatenate(parts).astype(np.float32) if parts
                     else np.zeros(0, np.float32))
            sf.write(os.path.join(WAVDIR, key + ".wav"), audio,
                     tb.SAMPLE_RATE, subtype="PCM_16")
            meta[key] = {"text": text, "sr": int(tb.SAMPLE_RATE),
                         "sec": round(len(audio) / float(tb.SAMPLE_RATE), 2)}
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
    else:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        if "t5_composite" not in meta:
            parts = []
            sr = int(meta["t4_compound"]["sr"])
            for key in ("t4_compound", "t3_long", "t2_medium"):
                data, sr = sf.read(os.path.join(WAVDIR, key + ".wav"),
                                   dtype="float32", always_2d=False)
                parts.append(data if data.ndim == 1 else data.mean(axis=1))
            audio = np.concatenate(parts)
            sf.write(os.path.join(WAVDIR, "t5_composite.wav"), audio, sr,
                     subtype="PCM_16")
            meta["t5_composite"] = {
                "text": " ".join(TEXTS[k] for k in
                                 ("t4_compound", "t3_long", "t2_medium")),
                "sr": sr, "sec": round(len(audio) / float(sr), 2)}
            with open(meta_path, "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False, indent=1)
        eng.load(REF)

    wanted = sys.argv[3].split(",") if len(sys.argv) > 3 else list(TEXTS)
    results = {}
    sr_tts = int(getattr(lt, "SR_TTS", tb.SAMPLE_RATE) or tb.SAMPLE_RATE)
    for key in [k for k in wanted if k in meta]:
        audio, sr = sf.read(os.path.join(WAVDIR, key + ".wav"),
                            dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
        events.clear()
        t0 = time.time()
        eng.process_outgoing(pcm, int(sr), 0.0, seq=1, op_id="longtest")
        wall = time.time() - t0
        text_ev = next((e for e in events if e.get("event") == "text"), {})
        chunks = [e for e in events if e.get("event") == "chunk"]
        tts_sec = sum(len(base64.b64decode(e.get("pcm") or "")) / 2.0
                      for e in chunks) / sr_tts
        err = next((e for e in events if e.get("event") in
                    ("operation_error", "tts_error")), {})
        src_words = norm_words(meta[key]["text"])
        asr_words = norm_words(text_ev.get("ru", ""))
        results[key] = {
            "src_sec": meta[key]["sec"],
            "src_words": len(src_words),
            "asr_words": len(asr_words),
            "asr_wer": round(edit_distance(src_words, asr_words) /
                             max(1, len(src_words)), 3),
            "src_sent": sentences(meta[key]["text"]),
            "asr_sent": sentences(text_ev.get("ru", "")),
            "mt_total": int(text_ev.get("total", 0) or 0),
            "mt_translated": int(text_ev.get("translated", 0) or 0),
            "mt_partial": bool(text_ev.get("partial", False)),
            "es_sent": sentences(text_ev.get("es", "")),
            "tts_sec": round(tts_sec, 2),
            "tts_chunks": len(chunks),
            "asr_ms": int(text_ev.get("asr_ms", 0) or 0),
            "mt_ms": int(text_ev.get("tr_ms", 0) or 0),
            "wall_s": round(wall, 1),
            "error": str(err.get("message", ""))[:120],
        }
    print("LONGUTT " + json.dumps({"tag": tag, "results": results},
                                 ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
