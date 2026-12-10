"""Stage 4 prefix-vs-whole parity: are the generated rows identical, and how far
apart are the decoded waveforms (best-lag correlation, not sample-aligned)?

Both modes use the same request, seed and sampling parameters. If the rows are
identical, any waveform difference is the streaming decoder state, not the
model. If the rows differ, the comparison is not a decode question and is
reported as such.
"""
from __future__ import annotations

import base64
import io
import json
import os

import numpy as np
import torch

from stage4_runtime_validation import stage4_common as S

OUT = S.OUT_ROOT


def best_lag_corr(a: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    from scipy.signal import correlate
    a = a.astype(np.float64)
    b = b.astype(np.float64)
    a -= a.mean()
    b -= b.mean()
    corr = correlate(a, b, mode="full", method="fft")
    energy_a = np.sqrt(np.convolve(a ** 2, np.ones(b.size), mode="full"))
    norm = corr / np.maximum(energy_a * (np.linalg.norm(b) or 1e-9), 1e-9)
    best = int(np.argmax(np.abs(norm)))
    lag = best - (b.size - 1)
    return float(norm[best]), lag


def main() -> int:
    S.setup_env()
    from zonos3.reference.synth import synthesize
    from zonos3.tts.stream import StreamSettings

    shared = S.SharedModel().ensure()
    lm, assets = shared.lm, shared.assets
    device = torch.device("cuda")
    # conditioning through the contract adapter (real artifact)
    backend = S.make_backend(shared, "prefix")
    artifact = backend.prepare_conditioning(S.reference_input())
    emb = artifact.payload["embedding"].numpy()
    buf = io.BytesIO()
    np.save(buf, emb)
    emb_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    rows = []
    for idx, phrase in enumerate(S.corpus()[:3]):
        request = {"text": phrase["text"], "language": phrase["lang"],
                   "speaker_embedding_base64": emb_b64,
                   "speaker_mode": "embedding", "seed": 7000 + idx}
        prefix_pcm = []
        res_prefix = synthesize(lm, request, assets=assets, device=device,
                                on_audio=lambda pcm: prefix_pcm.append(pcm.copy()),
                                stream=StreamSettings())
        res_whole = synthesize(lm, {**request, "stream_decode": "whole"},
                               assets=assets, device=device)
        rp = torch.stack([torch.as_tensor(r) for r in res_prefix.rows]) if res_prefix.rows else torch.zeros(0, 11)
        rw = torch.stack([torch.as_tensor(r) for r in res_whole.rows]) if res_whole.rows else torch.zeros(0, 11)
        same_rows = bool(rp.shape == rw.shape and torch.equal(rp.to(torch.int64), rw.to(torch.int64)))
        pcm_prefix = np.concatenate(prefix_pcm) if prefix_pcm else np.zeros(0, np.float32)
        pcm_whole = res_whole.pcm
        corr, lag = (best_lag_corr(pcm_prefix, pcm_whole)
                     if pcm_prefix.size and pcm_whole.size else (0.0, 0))
        n = min(pcm_prefix.size, pcm_whole.size)
        rows.append({
            "phrase_id": phrase["id"],
            "rows_prefix": int(rp.shape[0]), "rows_whole": int(rw.shape[0]),
            "rows_identical": same_rows,
            "first_row_prefix": rp[0].tolist() if rp.shape[0] else None,
            "first_row_whole": rw[0].tolist() if rw.shape[0] else None,
            "pcm_prefix_s": round(pcm_prefix.size / 44100, 3),
            "pcm_whole_s": round(pcm_whole.size / 44100, 3),
            "best_lag_corr": round(corr, 4), "lag_samples": lag,
            "lag_ms": round(lag / 44.1, 1),
            "sample_aligned_corr": round(float(np.corrcoef(
                pcm_prefix[:n], pcm_whole[:n])[0, 1]), 4) if n else None,
        })
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    S.write_json(os.path.join(S.RAW_DIR, "prefix_parity.json"), {"rows": rows})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
