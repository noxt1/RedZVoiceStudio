"""The Stage 3 research loop: LM rows -> prefix decoder -> PCM -> consumer.

Research only. Reuses the Stage 1 HF-port pieces (row loop, stateful codec
stream, prefix decoder) and the production ``Zonos3Backend`` as the model
loader; it never imports the product pipeline and never touches production
playback.

Two modes:
  * ``prefix``   - row-driven LM, incremental stateful decode, fragment per
                   ready prefix, handed to the experimental consumer;
  * ``baseline`` - installed HF full synthesis (``model.generate`` whole take,
                   same text/seed/reference/params) and whole decode, then the
                   same consumer. This is the A side of the paired A/B.
"""

from __future__ import annotations

import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, EXPERIMENT)
sys.path.insert(0, os.path.join(os.path.dirname(EXPERIMENT), "tools"))

import stage1_common as S1  # noqa: E402  (pure helpers only)
import stage3_common as S3  # noqa: E402
from hf_prefix import (HFISTFTStream, PrefixDecoder, UPSTREAM_AVAILABLE,  # noqa: E402
                       experiment_enabled, generate_rows_iter, make_sampling,
                       stream_settings)
from proto_prefix import build_prompt, load_backend  # noqa: E402
from stream_consumer import CancelToken, Cancelled  # noqa: E402

_PERF = time.perf_counter


def _need(dec, settings) -> int:
    return min(settings.chunk, settings.first_chunk + dec.emitted - dec.prefill)


def _make_decoder(model, settings, prefill_rows, codebooks=None, first_only=False):
    hop = int(model.config.codec["hop"])
    return PrefixDecoder(
        HFISTFTStream(model.codec),
        n_codebooks=int(model.config.lm["n_codebooks"]),
        audio_pad_id=int(model.config.lm["audio_pad_id"]),
        hop=hop,
        prefill=0 if prefill_rows is None else len(prefill_rows),
        context_codes=None,
        settings=settings,
        codebooks=codebooks,
        first_only=first_only,
    )


def _default_max_new_frames(model, prompt_len: int) -> int:
    c = model.config.lm
    return int(min(c["max_seqlen"], c["max_seqlen"] - prompt_len))


def _wait_for(predicate, timeout: float) -> bool:
    end = _PERF() + timeout
    while _PERF() < end:
        if predicate():
            return True
        time.sleep(0.001)
    return False


def _close_quietly(obj) -> None:
    try:
        if obj is not None:
            obj.close()
    except Exception:  # noqa: BLE001
        pass


def run_stream(backend, ph: dict, seed: int, *, consumer, cancel: CancelToken | None = None,
               settings=None, codebooks: int | None = None, first_only: bool = False,
               max_new_frames: int | None = None, collect_pcm: bool = True,
               run_id: str | None = None, wait_playback: bool = True,
               playback_timeout: float = 120.0, on_event=None,
               decoder_factory=None) -> dict:
    """One prefix-streaming take with the full T0..T9 (T5b) timeline.

    ``on_event(name, payload)`` is a research hook used by the cancellation
    scenarios to inject a cancel at an exact point; it never changes the
    audio path by itself.
    """
    def _ev(name: str, **data) -> None:
        if on_event is not None:
            on_event(name, data)

    model = backend.model
    settings = settings or stream_settings()
    tl = S3.Timeline(run_id or S3.new_run_id("prefix"), "prefix", ph["id"], seed)
    parts: list[np.ndarray] = []
    frags: list[dict] = []
    dec = None
    source = None
    cancel_info: dict = {}
    rows_seen = 0
    tl.t0 = _PERF()
    try:
        if cancel is not None:
            cancel.check()                     # scenario: cancel before any work
        cond, twin, silence, normalized = build_prompt(model, backend, ph, seed)
        tl.t1 = _PERF()
        dec = (decoder_factory() if decoder_factory is not None
               else _make_decoder(model, settings, silence, codebooks, first_only))
        _ev("decoder", decoder=dec)
        buffer = [[int(v) for v in row[:model.config.lm["n_codebooks"]].tolist()]
                  for row in silence]
        prefill_frames = len(buffer)
        prompt_len = len(cond.rows) + (0 if twin is None else len(twin.rows))
        source = generate_rows_iter(
            model, cond, twin, cfg_scale=1.0, sampling=make_sampling(model, {}),
            seed=seed,
            max_new_frames=int(max_new_frames if max_new_frames is not None
                               else _default_max_new_frames(model, prompt_len)))
        eos: int | None = None
        tl.t2 = _PERF()                        # LM generation starts (prefill next)
        _ev("t2", t2=tl.t2)
        for row, eos_frame, finished in source:
            if cancel is not None:
                cancel.check()
            rows_seen += 1
            head = row[:model.config.lm["n_codebooks"]]
            codes = [int(v) for v in (head.tolist() if hasattr(head, "tolist") else head)]
            buffer.append(codes)
            candidates = []
            if eos_frame is not None:
                candidates.append(max(0, int(eos_frame)) + (len(buffer) - rows_seen))
            cols = [i for i, tok in enumerate(codes)
                    if tok == int(model.config.lm["eoa_id"])]
            if cols:
                candidates.append(max(0, len(buffer) - 1 - max(cols)))
            if candidates:
                observed = min(candidates)
                eos = observed if eos is None else min(eos, observed)
            target = len(buffer) - (model.config.lm["n_codebooks"] - 1)
            if eos is not None:
                target = min(target, eos)
            _ev("row", row=rows_seen, target=target)
            if tl.t3 is None and hasattr(dec, "ready"):
                decodable = dec.ready(buffer, target, eos) - settings.hold_back
                if decodable - dec.emitted >= _need(dec, settings):
                    tl.t3 = _PERF()            # prefix tokens are available
            if cancel is not None:
                cancel.check()                 # before this decode
            _ev("before_decode", row=rows_seen)
            if finished:
                pcm = dec.finish(buffer, target)
            else:
                pcm = dec.step(buffer, target, eos)
            _ev("after_decode", row=rows_seen, samples=int(pcm.size))
            if cancel is not None and pcm.size:
                cancel.check()                 # decode done, PCM not delivered
            if pcm.size:
                if tl.t4 is None:
                    tl.t4 = _PERF()
                    if tl.t3 is None:          # upstream decoder without ready()
                        tl.t3 = tl.t4
                _ev("before_push", row=rows_seen, samples=int(pcm.size))
                t_push = consumer.push(pcm, cancel=cancel)
                _ev("after_push", row=rows_seen, t_push=t_push)
                if tl.t5 is None:
                    tl.t5 = t_push
                if tl.t5b is None:
                    tl.t5b = consumer.t5b
                if collect_pcm:
                    parts.append(pcm)
                frags.append({"row": rows_seen, "samples": int(len(pcm)),
                              "t_pcm": tl.t4, "t_push": t_push})
            if finished:
                break
        tl.t8 = _PERF()
    except Cancelled as exc:
        stop_ts = _PERF()
        ack_ts = exc.ack_ts if exc.ack_ts is not None else (cancel.ts if cancel else None)
        cancel_info = {
            "cancelled": True,
            "reason": exc.reason,
            "ack_ts": ack_ts,
            "compute_stop_ts": stop_ts,
            "ack_to_stop_ms": (round((stop_ts - ack_ts) * 1000, 2)
                               if ack_ts is not None else None),
            "rows_seen": rows_seen,
            "fragments_delivered": len(frags),
        }
    finally:
        _close_quietly(source)
        _close_quietly(dec)
        if cancel_info:                       # only when actually cancelled
            cancel_info["state_release_ts"] = _PERF()
            if cancel_info.get("ack_ts") is not None:
                cancel_info["ack_to_release_ms"] = round(
                    (cancel_info["state_release_ts"] - cancel_info["ack_ts"]) * 1000, 2)
            cancel_info.update(consumer.cancel())
    tl.t6 = consumer.t6
    if tl.t5b is None:
        tl.t5b = consumer.t5b
    if wait_playback and not cancel_info:
        tl.t9 = consumer.finish(timeout=playback_timeout)
        if tl.t6 is None:
            tl.t6 = consumer.t6
        if tl.t5b is None:
            tl.t5b = consumer.t5b
    pcm = np.concatenate(parts) if parts else np.zeros(0, np.float32)
    audio_s = len(pcm) / float(S3.ZONOS_NATIVE_SR)
    tl.extra.update({
        "upstream_package": bool(UPSTREAM_AVAILABLE),
        "prefill_frames": prefill_frames if "prefill_frames" in locals() else 0,
        "fragments": len(frags),
        "first_fragment_samples": frags[0]["samples"] if frags else 0,
        "audio_s": round(audio_s, 3),
        "rtf": (round((tl.t8 - tl.t2) / audio_s, 3)
                if audio_s and tl.t2 is not None and tl.t8 is not None else None),
        "vram": S3.vram_stats(),
        "consumer": consumer.summary(),
        "cancel": cancel_info,
    })
    return {"timeline": tl, "row": tl.row(), "pcm": pcm,
            "fragments": frags, "parts": parts, "cancel": cancel_info}


def run_baseline(backend, ph: dict, seed: int, *, consumer,
                 cancel: CancelToken | None = None, run_id: str | None = None,
                 wait_playback: bool = True, playback_timeout: float = 120.0) -> dict:
    """Installed HF full synthesis (one whole take) + whole decode + consumer."""
    import torch

    model = backend.model
    tl = S3.Timeline(run_id or S3.new_run_id("baseline"), "baseline", ph["id"], seed)
    cancel_info: dict = {}
    pcm = np.zeros(0, np.float32)
    tl.t0 = _PERF()
    try:
        if cancel is not None:
            cancel.check()
        lang = model._language(ph["lang"])
        normalized = model.normalize_text(ph["text"], lang, True)
        tl.t1 = _PERF()
        g = model.config.generation
        tl.t2 = _PERF()
        out = model.generate(
            normalized, language=lang, speaker_embedding=backend._emb, seed=seed,
            silence_prefill_frames=int(g["silence_prefill_frames"]),
            temperature=g["temperature"], topk=g["topk"], top_p=g["top_p"],
            min_p=g["min_p"], repetition_penalty=g["repetition_penalty"],
            repetition_window=g["repetition_window"],
            repetition_codebooks=g["repetition_codebooks"])
        with torch.inference_mode():
            raw = out.waveform.detach().cpu().float().reshape(-1).numpy()
        tl.t3 = tl.t4 = _PERF()                 # whole synthesis has no early fragment
        for i in range(0, len(raw), S3.ZONOS_NATIVE_SR // 2):  # 0.5 s chunks
            if cancel is not None:
                cancel.check()
            part = raw[i:i + S3.ZONOS_NATIVE_SR // 2]
            if not part.size:
                continue
            t_push = consumer.push(part, cancel=cancel)
            if tl.t5 is None:
                tl.t5 = t_push
            pcm = np.concatenate([pcm, part])
        tl.t8 = _PERF()
    except Cancelled as exc:
        stop_ts = _PERF()
        ack_ts = exc.ack_ts if exc.ack_ts is not None else (cancel.ts if cancel else None)
        cancel_info = {"cancelled": True, "reason": exc.reason, "ack_ts": ack_ts,
                       "compute_stop_ts": stop_ts,
                       "ack_to_stop_ms": (round((stop_ts - ack_ts) * 1000, 2)
                                          if ack_ts is not None else None)}
        cancel_info.update(consumer.cancel())
    tl.t5b = consumer.t5b
    tl.t6 = consumer.t6
    if wait_playback and not cancel_info:
        tl.t9 = consumer.finish(timeout=playback_timeout)
        if tl.t6 is None:
            tl.t6 = consumer.t6
        if tl.t5b is None:
            tl.t5b = consumer.t5b
    audio_s = len(pcm) / float(S3.ZONOS_NATIVE_SR)
    tl.extra.update({
        "audio_s": round(audio_s, 3),
        "rtf": (round((tl.t8 - tl.t2) / audio_s, 3)
                if audio_s and tl.t2 is not None and tl.t8 is not None else None),
        "vram": S3.vram_stats(),
        "consumer": consumer.summary(),
        "cancel": cancel_info,
    })
    return {"timeline": tl, "row": tl.row(), "pcm": pcm, "cancel": cancel_info}
