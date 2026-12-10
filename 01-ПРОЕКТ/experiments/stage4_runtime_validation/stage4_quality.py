"""Stage 4 quality pack: same phrases in every mode, objective proxies, blind pack.

For each phrase the same seed and parameters are used in all three modes. The
pack measures duration ratio, seam discontinuity, dropouts, level jumps,
trailing silence and prefix-vs-baseline agreement (max abs diff, correlation).
ASR round-trip WER needs ASR weights that are not present locally - recorded as
BLOCKED, never faked.

The blind listening pack gets neutral names, a shuffled order and a key stored
separately; human scores (naturalness / intelligibility / intonation /
artifacts) stay EMPTY until the owner listens.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import shutil

import numpy as np

from stage4_runtime_validation import stage4_common as S

PHRASES = 12


def objective(pcm: np.ndarray, chunks: list[np.ndarray]) -> dict:
    if pcm.size == 0:
        return {"empty": True}
    rms = float(np.sqrt(np.mean(pcm ** 2)))
    # seam discontinuity: the first sample after a chunk boundary vs its
    # neighbours inside the chunks
    seams = []
    offset = 0
    for part in chunks[:-1]:
        offset += part.size
        if 0 < offset < pcm.size:
            step = abs(float(pcm[offset]) - float(pcm[offset - 1]))
            local = np.max(np.abs(np.diff(part[-64:]))) if part.size > 2 else 0.0
            seams.append({"step": round(step, 6),
                          "local_max": round(float(local), 6),
                          "suspicious": bool(step > max(0.05, 5 * float(local)))})
    # dropouts: runs of exact zeros >= 20 ms
    silent = np.abs(pcm) < 1e-7
    min_run = int(0.02 * S_NATIVE_SR)
    runs = []
    count = 0
    for value in silent:
        if value:
            count += 1
        else:
            if count >= min_run:
                runs.append(count)
            count = 0
    if count >= min_run:
        runs.append(count)
    # trailing silence
    loud = np.flatnonzero(np.abs(pcm) > 2e-3)
    trailing = (pcm.size - int(loud[-1]) - 1) / S_NATIVE_SR if loud.size else pcm.size / S_NATIVE_SR
    # level jumps between chunks
    level = [float(np.sqrt(np.mean(c ** 2))) for c in chunks if c.size]
    jumps = [abs(level[i] - level[i - 1]) for i in range(1, len(level))] if len(level) > 1 else []
    return {
        "rms": round(rms, 5),
        "duration_s": round(pcm.size / S_NATIVE_SR, 3),
        "seams": seams,
        "suspicious_seams": sum(1 for s in seams if s["suspicious"]),
        "dropout_runs": len(runs),
        "dropout_total_ms": round(sum(runs) / S_NATIVE_SR * 1000, 1),
        "trailing_silence_s": round(float(trailing), 3),
        "level_jump_max": round(max(jumps), 4) if jumps else 0.0,
        "peak": round(float(np.max(np.abs(pcm))), 4),
    }


S_NATIVE_SR = 44_100


def main() -> int:
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams

    shared = S.SharedModel()
    adapters = {mode: S.make_backend(shared, mode)
                for mode in ("prefix", "streaming", "baseline")}
    artifact = adapters["prefix"].prepare_conditioning(S.reference_input())
    for backend in adapters.values():
        backend.load(artifact)
    adapters["prefix"].warmup("ru")
    os.makedirs(S.AUDIO_DIR, exist_ok=True)
    phrases = [p for p in S.corpus()][:PHRASES]
    rows = []
    for idx, phrase in enumerate(phrases):
        seed = 5000 + idx
        pcm_by_mode = {}
        for mode, backend in adapters.items():
            chunks = []
            try:
                for chunk in backend.stream(phrase["text"], phrase["lang"],
                                            SynthParams.from_dict({"seed": seed}),
                                            CancelToken()):
                    chunks.append(chunk.pcm)
            except Exception as exc:  # noqa: BLE001
                rows.append({"phrase_id": phrase["id"], "mode": mode,
                             "error": type(exc).__name__})
                continue
            pcm = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
            pcm_by_mode[mode] = pcm
            entry = {"phrase_id": phrase["id"], "lang": phrase["lang"],
                     "bucket": phrase["bucket"], "mode": mode, "seed": seed,
                     "chunks": len(chunks), **objective(pcm, chunks)}
            if pcm.size:
                import soundfile as sf
                name = f"q_{phrase['id']}_{mode}.wav"
                sf.write(os.path.join(S.AUDIO_DIR, name), pcm, S_NATIVE_SR)
                entry["wav"] = name
            rows.append(entry)
        if "prefix" in pcm_by_mode and "baseline" in pcm_by_mode:
            a, b = pcm_by_mode["prefix"], pcm_by_mode["baseline"]
            n = min(a.size, b.size)
            if n:
                aa, bb = a[:n].astype(np.float64), b[:n].astype(np.float64)
                corr = float(np.dot(aa, bb) /
                             (np.linalg.norm(aa) * np.linalg.norm(bb) + 1e-12))
                from scipy.signal import correlate
                x = a.astype(np.float64); x -= x.mean()
                y = b.astype(np.float64); y -= y.mean()
                raw = correlate(x, y, mode="full", method="fft")
                energy = np.sqrt(np.convolve(x ** 2, np.ones(y.size), mode="full"))
                norm = raw / np.maximum(energy * (np.linalg.norm(y) or 1e-9), 1e-9)
                best = int(np.argmax(np.abs(norm)))
                lag = best - (y.size - 1)
                rows.append({"phrase_id": phrase["id"], "mode": "prefix_vs_baseline",
                             "sample_aligned_corr": round(corr, 5),
                             "best_lag_corr": round(float(norm[best]), 5),
                             "lag_ms": round(lag / 44.1, 1),
                             "max_abs_diff": round(float(np.max(np.abs(aa - bb))), 5),
                             "len_ratio": round(a.size / max(1, b.size), 4)})

    # --- blind listening pack -------------------------------------------
    os.makedirs(S.LISTEN_DIR, exist_ok=True)
    wavs = [r for r in rows if r.get("wav")]
    rng = random.Random(20261210)
    order = list(range(len(wavs)))
    rng.shuffle(order)
    key_rows = []
    for n, pos in enumerate(order):
        row = wavs[pos]
        neutral = f"clip_{n + 1:02d}.wav"
        shutil.copyfile(os.path.join(S.AUDIO_DIR, row["wav"]),
                        os.path.join(S.LISTEN_DIR, neutral))
        key_rows.append({"file": neutral, "phrase_id": row["phrase_id"],
                         "mode": row["mode"]})
    with open(os.path.join(S.LISTEN_DIR, "key.csv"), "w", newline="",
              encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["file", "phrase_id", "mode"])
        writer.writeheader()
        writer.writerows(key_rows)
    with open(os.path.join(S.LISTEN_DIR, "SCORES_TEMPLATE.csv"), "w", newline="",
              encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "file", "naturalness_1_5", "intelligibility_1_5",
            "intonation_1_5", "artifacts_1_5", "listener", "notes"])
        writer.writeheader()
        for row in key_rows:
            writer.writerow({"file": row["file"]})
    manifest = {}
    for name in sorted(os.listdir(S.LISTEN_DIR)):
        path = os.path.join(S.LISTEN_DIR, name)
        manifest[name] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    S.write_json(os.path.join(S.LISTEN_DIR, "manifest_sha256.json"), manifest)

    asr_status = {"status": "BLOCKED",
                  "reason": "faster-whisper model weights are 0-byte placeholders "
                            "in the local HF cache; no download is allowed"}
    summary = {"phrases": len(phrases), "rows": rows, "asr_roundtrip": asr_status,
               "human_listening": {"status": "OPEN",
                                   "pack": S.LISTEN_DIR,
                                   "scales": "naturalness/intelligibility/intonation/artifacts"}}
    S.write_json(os.path.join(S.RAW_DIR, "quality.json"), summary)
    print(json.dumps({"phrases": len(phrases), "rows": len(rows),
                      "pack": S.LISTEN_DIR, "files": len(key_rows),
                      "asr_roundtrip": asr_status}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
