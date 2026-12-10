"""Stage 5 Direction A: real ASR -> MT E2E.

Uses the real faster-whisper large-v3-turbo and opus-mt-ru-es weights that are
already in the local HF cache (no download, no copy). Stimuli are the Stage 4
RU speech renders of the frozen corpus (known ground truth), plus pause and
noise variants. Transcripts stay in this B: research artifact only.

Usage (engine venv, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_asr_mt.py --repeats 3
"""

from __future__ import annotations

import argparse
import os
import time
import unicodedata

import numpy as np

from stage5_full_pipeline_validation import stage5_common as S

CORPUS = {
    "ru_s1": "Привет, как дела?",
    "ru_s2": "Я тебя не слышу.",
    "ru_s3": "Подожди меня здесь.",
    "ru_m1": "Мы встретимся у старого моста через час.",
    "ru_m2": "Он сказал, что вернётся к вечеру.",
    "ru_m3": "Мне нужно купить хлеб и немного воды.",
    "ru_l1": "Вчера вечером мы долго шли по берегу реки, пока не нашли маленький дом, где можно было переночевать.",
    "ru_l2": "Если ты не успеешь к поезду, позвони мне, и я приеду за тобой на машине.",
    "ru_l3": "Старый рыбак рассказал нам, что в этой бухте всегда много рыбы, но выходить в море после заката очень опасно из-за сильного ветра.",
}
SHORT = ["ru_s1", "ru_s2", "ru_s3"]
MEDIUM = ["ru_m1", "ru_m2", "ru_m3"]
LONG = ["ru_l1", "ru_l2", "ru_l3"]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower().replace("ё", "е")
    text = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in text)
    return " ".join(text.split())


def edit_distance(ref: list, hyp: list) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def wer_cer(ref: str, hyp: str) -> dict:
    r, h = normalize(ref), normalize(hyp)
    rw, hw = r.split(), h.split()
    rc, hc = list(r.replace(" ", "")), list(h.replace(" ", ""))
    return {
        "wer": round(edit_distance(rw, hw) / max(1, len(rw)), 4),
        "cer": round(edit_distance(rc, hc) / max(1, len(rc)), 4),
        "ref_words": len(rw), "hyp_words": len(hw),
    }


def load_wav16(path: str) -> np.ndarray:
    import soundfile as sf
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != 16000:
        n = int(round(len(x) * 16000 / sr))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x.astype(np.float32)


def save_wav16(path: str, x: np.ndarray) -> None:
    import soundfile as sf
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sf.write(path, x.astype(np.float32), 16000, subtype="PCM_16")


def noise_variant(x: np.ndarray, snr_db: float = 10.0) -> np.ndarray:
    rng = np.random.default_rng(1234)
    noise = rng.standard_normal(x.size).astype(np.float32)
    speech_rms = float(np.sqrt(np.mean(x ** 2)) or 1e-9)
    noise_rms = float(np.sqrt(np.mean(noise ** 2)) or 1e-9)
    scale = speech_rms / (noise_rms * (10 ** (snr_db / 20.0)))
    return (x + noise * scale).astype(np.float32)


def pause_variant(x: np.ndarray, pause_s: float = 0.45) -> np.ndarray:
    mid = x.size // 2
    return np.concatenate([x[:mid], np.zeros(int(pause_s * 16000), np.float32),
                           x[mid:]])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute", default="float16")
    args = ap.parse_args()
    S.setup_hf_env()
    os.makedirs(S.AUDIO_DIR, exist_ok=True)

    import torch
    from faster_whisper import WhisperModel
    from transformers import MarianMTModel, MarianTokenizer

    mem0 = {**S.process_memory(), **S.torch_memory()}
    asr_mem0 = S.nvidia_smi()
    t0 = time.perf_counter()
    asr = WhisperModel(S.ASR_SNAPSHOT, device=args.device,
                       compute_type=args.compute)
    asr_load_ms = round((time.perf_counter() - t0) * 1000, 1)
    asr_mem1 = S.nvidia_smi()

    mt = MarianMTModel.from_pretrained(S.MT_WORK_DIR).eval()
    tok = MarianTokenizer.from_pretrained(S.MT_WORK_DIR)
    rev = rev_tok = None
    try:
        rev = MarianMTModel.from_pretrained(S.MT_REV_WORK_DIR).eval()
        rev_tok = MarianTokenizer.from_pretrained(S.MT_REV_WORK_DIR)
    except Exception:  # noqa: BLE001 - reverse is optional for round-trip only
        pass

    def asr_run(x: np.ndarray) -> dict:
        t = time.perf_counter()
        segs, info = asr.transcribe(x, language="ru", beam_size=5,
                                   vad_filter=False)
        text = " ".join(s.text for s in segs).strip()
        return {"text": text, "ms": round((time.perf_counter() - t) * 1000, 1),
                "lang": info.language,
                "lang_prob": round(info.language_probability, 3)}

    def mt_run(text: str, model, tokenizer) -> dict:
        ids = tokenizer(text, return_tensors="pt")
        t = time.perf_counter()
        with torch.no_grad():
            out = model.generate(**ids, max_new_tokens=128)
        return {"text": tokenizer.decode(out[0], skip_special_tokens=True).strip(),
                "ms": round((time.perf_counter() - t) * 1000, 1)}

    # Warm-up (kernel capture / first CUDA run is cold by nature).
    warm = load_wav16(os.path.join(S.STAGE4_AUDIO, "q_ru_s1_prefix.wav"))
    asr_run(warm)
    mt_run("Привет, как дела?", mt, tok)

    stimuli = []
    for pid in SHORT + MEDIUM + LONG:
        wav = os.path.join(S.STAGE4_AUDIO, f"q_{pid}_prefix.wav")
        if os.path.exists(wav):
            stimuli.append({"id": pid, "bucket": ("short" if pid in SHORT else
                                                  "medium" if pid in MEDIUM else "long"),
                            "variant": "clean", "wav": wav,
                            "ref": CORPUS[pid]})
    base = os.path.join(S.STAGE4_AUDIO, "q_ru_m2_prefix.wav")
    if os.path.exists(base):
        x = load_wav16(base)
        for name, arr in (("pauses", pause_variant(x)),
                          ("noise10db", noise_variant(x, 10.0))):
            path = os.path.join(S.AUDIO_DIR, f"stage5_ru_m2_{name}.wav")
            save_wav16(path, arr)
            stimuli.append({"id": f"ru_m2_{name}", "bucket": "medium",
                            "variant": name, "wav": path, "ref": CORPUS["ru_m2"]})

    rows = []
    for stim in stimuli:
        x = load_wav16(stim["wav"])
        asr_runs = [asr_run(x) for _ in range(args.repeats)]
        # sequential ASR->MT, fresh from the ASR result
        seq = []
        for _ in range(args.repeats):
            t = time.perf_counter()
            a = asr_run(x)
            m = mt_run(a["text"], mt, tok)
            seq.append(round((time.perf_counter() - t) * 1000, 1))
        text = asr_runs[-1]["text"]
        mt_runs = [mt_run(text, mt, tok) for _ in range(args.repeats)]
        row = {
            "id": stim["id"], "bucket": stim["bucket"], "variant": stim["variant"],
            "audio_s": round(x.size / 16000, 3),
            "asr_ms": [r["ms"] for r in asr_runs],
            "asr_median_ms": round(float(np.median([r["ms"] for r in asr_runs])), 1),
            "asr_lang": asr_runs[-1]["lang"],
            "asr_lang_prob": asr_runs[-1]["lang_prob"],
            "asr_text": text,
            "wer_cer": wer_cer(stim["ref"], text),
            "mt_ms": [r["ms"] for r in mt_runs],
            "mt_median_ms": round(float(np.median([r["ms"] for r in mt_runs])), 1),
            "mt_text": mt_runs[-1]["text"],
            "asr_mt_seq_ms": seq,
            "asr_mt_seq_median_ms": round(float(np.median(seq)), 1),
        }
        if rev is not None and mt_runs[-1]["text"]:
            back = mt_run(mt_runs[-1]["text"], rev, rev_tok)
            row["back_translation"] = back["text"]
            row["roundtrip_wer_cer"] = wer_cer(stim["ref"], back["text"])
        rows.append(row)
        print(f"{row['id']:12s} asr={row['asr_median_ms']:7.1f} ms "
              f"mt={row['mt_median_ms']:6.1f} ms seq={row['asr_mt_seq_median_ms']:7.1f} ms "
              f"wer={row['wer_cer']['wer']:.3f} cer={row['wer_cer']['cer']:.3f}")

    result = {
        "harness": "stage5_asr_mt.py",
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "models": {
            "asr": {"id": S.ASR_ID, "snapshot": S.ASR_SNAPSHOT,
                    "device": args.device, "compute_type": args.compute,
                    "load_ms": asr_load_ms},
            "mt": {"id": S.MT_ID, "path": S.MT_WORK_DIR, "device": "cpu",
                   "framework": "transformers"},
            "mt_reverse": {"id": S.MT_REV_ID, "loaded": rev is not None},
        },
        "memory": {"before_load": mem0, "driver_before": asr_mem0,
                   "driver_after_asr_load": asr_mem1,
                   "after_all": {**S.process_memory(), **S.torch_memory()}},
        "summary": {
            "asr_ms": S.summary(r["asr_median_ms"] for r in rows),
            "mt_ms": S.summary(r["mt_median_ms"] for r in rows),
            "asr_mt_seq_ms": S.summary(r["asr_mt_seq_median_ms"] for r in rows),
            "wer": S.summary(r["wer_cer"]["wer"] for r in rows),
            "cer": S.summary(r["wer_cer"]["cer"] for r in rows),
            "by_bucket": {
                bucket: {
                    "asr_ms": S.summary(r["asr_median_ms"] for r in rows if r["bucket"] == bucket),
                    "mt_ms": S.summary(r["mt_median_ms"] for r in rows if r["bucket"] == bucket),
                    "asr_mt_seq_ms": S.summary(r["asr_mt_seq_median_ms"] for r in rows if r["bucket"] == bucket),
                    "wer": S.summary(r["wer_cer"]["wer"] for r in rows if r["bucket"] == bucket),
                } for bucket in ("short", "medium", "long")
            },
            "by_variant": {
                variant: {
                    "asr_ms": S.summary(r["asr_median_ms"] for r in rows if r["variant"] == variant),
                    "wer": S.summary(r["wer_cer"]["wer"] for r in rows if r["variant"] == variant),
                } for variant in sorted({r["variant"] for r in rows})
            },
        },
        "rows": rows,
    }
    S.write_json(os.path.join(S.RAW_DIR, "asr_mt_e2e.json"), result)
    print("\nSUMMARY")
    print(f"ASR P50 {result['summary']['asr_ms']['p50']} ms  "
          f"MT P50 {result['summary']['mt_ms']['p50']} ms  "
          f"ASR+MT P50 {result['summary']['asr_mt_seq_ms']['p50']} ms")
    print(f"WER P50 {result['summary']['wer']['p50']}  CER P50 {result['summary']['cer']['p50']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
