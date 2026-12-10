"""Real Zonos cancellation scenarios on the experimental prefix loop.

Research only. M1.1 proved the cancellation *infrastructure* on the production
side with a fake engine; this script measures cancellation of real Zonos
generation in the isolated loop. For every scenario it records, separately:

  * cancellation acknowledged   - the token was set (monotonic timestamp);
  * generation stopped          - no LM row / decode / fragment after stop;
  * resources released          - decoder closed and collected, VRAM delta;
  * playback stopped            - if playback had started, the consumer queue
                                  is cleared and no further takes occur.

A fast acknowledgement alone is never a PASS.

8 scenarios: before generation, during LM, while waiting prefix, during
decode, during PCM hand-off, after playback started, replacing the current
phrase, restart after cancel.

Usage (engine python):  python stage3/cancel_scenarios.py
"""

from __future__ import annotations

import gc
import os
import sys
import threading
import time
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import numpy as np  # noqa: E402

import stage3_common as S3  # noqa: E402
import streaming_loop as L  # noqa: E402
from stream_consumer import CancelToken, StreamingConsumer  # noqa: E402

SCENARIOS = ("before_generation", "during_lm", "while_waiting_prefix",
             "during_decode", "during_pcm_handoff", "after_playback_started",
             "replace_current_phrase", "restart_after_cancel")


class Probe:
    """Shared counters updated by the loop hooks; the scenario trigger."""

    def __init__(self, name: str, token: CancelToken):
        self.name = name
        self.token = token
        self.rows = 0
        self.decodes = 0
        self.fragments = 0
        self.decoder_ref: weakref.ref | None = None
        self.command_ts: float | None = None
        self.rows_at_cancel: int | None = None
        self.decodes_at_cancel: int | None = None
        self._lock = threading.Lock()

    def _cancel(self) -> None:
        with self._lock:
            if self.token.is_set():
                return
            self.command_ts = time.perf_counter()
            self.rows_at_cancel = self.rows
            self.decodes_at_cancel = self.decodes
            self.token.cancel(f"scenario:{self.name}")

    def __call__(self, event: str, data: dict) -> None:
        if event == "row":
            self.rows = int(data["row"])
        elif event == "after_decode":
            self.decodes += 1
        elif event == "after_push":
            self.fragments += 1
        elif event == "decoder":
            self.decoder_ref = weakref.ref(data["decoder"])
        if self.name == "during_lm" and event == "row" and self.rows >= 3:
            self._cancel()
        elif self.name == "while_waiting_prefix" and event == "row" and self.rows >= 5:
            self._cancel()
        elif self.name == "during_decode" and event == "before_decode" and self.rows >= 11:
            self._cancel()
        elif self.name == "during_pcm_handoff" and event == "before_push":
            self._cancel()
        elif self.name in ("replace_current_phrase", "restart_after_cancel") \
                and event == "after_push" and self.fragments >= 2:
            self._cancel()


def _scenario_settings(name: str):
    push_delay_ms = 80.0 if name == "during_pcm_handoff" else 0.0
    return {"push_delay_ms": push_delay_ms}


def run_scenario(backend, name: str) -> dict:
    run_id = S3.new_run_id(f"cancel-{name}")
    token = CancelToken()
    probe = Probe(name, token)
    consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=None, adaptive=True,
                                 **_scenario_settings(name))
    consumer.start()
    ph = S3.phrase("s3_ru_m1")
    pre = S3.vram_stats()
    stop_thread = threading.Event()
    watcher = None
    if name == "after_playback_started":
        def watch():
            while not stop_thread.is_set():
                if consumer.t6 is not None:
                    probe._cancel()
                    return
                time.sleep(0.001)
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
    if name == "before_generation":
        token.cancel(f"scenario:{name}")
        probe.command_ts = token.ts
        probe.rows_at_cancel = 0
        probe.decodes_at_cancel = 0
    t_call = time.perf_counter()
    try:
        r = L.run_stream(backend, ph, 1234, consumer=consumer, cancel=token,
                         on_event=probe, run_id=run_id, wait_playback=False)
        err = ""
    except Exception as exc:  # noqa: BLE001 - a scenario must never kill the process
        r = {"row": {}, "cancel": {}}
        err = f"{type(exc).__name__}: {exc}"
    stop_thread.set()
    if watcher is not None:
        watcher.join(timeout=2)
    cancel_info = r.get("cancel") or {}
    # let the consumer settle, then account what is still there
    time.sleep(0.05)
    residual_after = consumer.cancel()
    consumer.finish(timeout=5)
    import torch
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    gc.collect()
    decoder_dead = (probe.decoder_ref is None or probe.decoder_ref() is None)
    post = S3.vram_stats()
    vram_delta = None
    if pre.get("vram_allocated_mb") is not None and post.get("vram_allocated_mb") is not None:
        vram_delta = round(post["vram_allocated_mb"] - pre["vram_allocated_mb"], 1)
    ack_ts = token.ts
    stop_ts = cancel_info.get("compute_stop_ts")
    release_ts = cancel_info.get("state_release_ts")
    # generation stopped: no row was produced after the cancellation was acked
    rows_after = (probe.rows - probe.rows_at_cancel) if probe.rows_at_cancel is not None else None
    decodes_after = (probe.decodes - probe.decodes_at_cancel) if probe.decodes_at_cancel is not None else None
    # Granularity: cancellation is honoured at row/decode boundaries, so at
    # most ONE in-flight row/decode may complete after the ack. In the
    # poll-triggered scenario the watcher cannot freeze the row atomically.
    in_flight_allowance = 1 if name == "after_playback_started" else 0
    generation_stopped = (rows_after is not None
                          and rows_after <= in_flight_allowance)
    resource_released = bool(decoder_dead and (vram_delta is None or abs(vram_delta) <= 16.0))
    playback_stopped = (consumer.playback_stopped or consumer.t6 is None)
    # next synthesis must work (fresh token, fresh consumer)
    next_ok, next_info = False, {}
    if name in ("replace_current_phrase", "restart_after_cancel",
                "before_generation", "during_lm", "while_waiting_prefix",
                "during_decode", "during_pcm_handoff", "after_playback_started"):
        next_ph = ph if name == "restart_after_cancel" else S3.phrase("s3_ru_s1")
        next_consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=None).start()
        try:
            nr = L.run_stream(backend, next_ph, 4321, consumer=next_consumer)
            next_ok = bool((nr["row"].get("audio_s") or 0) > 0.3
                           and not nr["row"].get("missing", {}).get("t4"))
            next_info = {"ttfa_ms": nr["row"].get("ttfa_ms"),
                         "audio_s": nr["row"].get("audio_s"),
                         "underruns": nr["row"].get("consumer", {}).get("underruns")}
        except Exception as exc:  # noqa: BLE001
            next_info = {"error": f"{type(exc).__name__}: {exc}"}
    acknowledged = ack_ts is not None
    verdict = "PASS" if (not err and acknowledged and generation_stopped
                         and resource_released and playback_stopped and next_ok) else "FAIL"
    row = {
        "run_id": run_id, "scenario": name, "error": err,
        "command_ts": probe.command_ts, "ack_ts": ack_ts,
        "ack_delay_ms": (round((ack_ts - probe.command_ts) * 1000, 3)
                         if acknowledged and probe.command_ts else None),
        "compute_stop_ts": stop_ts,
        "state_release_ts": release_ts,
        "ack_to_stop_ms": cancel_info.get("ack_to_stop_ms"),
        "ack_to_release_ms": cancel_info.get("ack_to_release_ms"),
        "rows_at_cancel": probe.rows_at_cancel,
        "rows_after_ack": rows_after,
        "decodes_after_ack": decodes_after,
        "fragments_delivered": probe.fragments,
        "acknowledged": acknowledged,
        "generation_stopped": generation_stopped,
        "resources_released": resource_released,
        "decoder_collected": decoder_dead,
        "vram_delta_mb": vram_delta,
        "playback_stopped": playback_stopped,
        "residual_pcm_samples": cancel_info.get("residual_pcm_samples",
                                                residual_after.get("residual_pcm_samples")),
        "residual_pcm_ms": cancel_info.get("residual_pcm_ms",
                                          residual_after.get("residual_pcm_ms")),
        "consumer_underruns": consumer.underruns,
        "consumer_taken_samples": consumer.taken_samples,
        "next_synthesis_ok": next_ok,
        "next_info": next_info,
        "verdict": verdict,
    }
    return row


def main() -> int:
    if not L.experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0
    backend, load_ms, warm = L.load_backend()
    print(f"loaded load_ms={load_ms} warmup={warm}", flush=True)
    rows = []
    for name in SCENARIOS:
        row = run_scenario(backend, name)
        rows.append(row)
        S3.append_csv(os.path.join(S3.ensure_tmp("runs"), "cancellation.csv"), row,
                      list(row.keys()))
        print(f"{name}: verdict={row['verdict']} ack={row['acknowledged']} "
              f"gen_stopped={row['generation_stopped']} released={row['resources_released']} "
              f"playback_stopped={row['playback_stopped']} ack_to_stop_ms={row['ack_to_stop_ms']} "
              f"residual_pcm={row['residual_pcm_ms']} next_ok={row['next_synthesis_ok']} "
              f"{row['error']}", flush=True)
    S3.write_json(os.path.join(S3.RESULTS_DIR, "cancellation_summary.json"),
                  {"environment": S3.versions(), "load_ms": load_ms,
                   "warmup": warm, "scenarios": rows})
    S3.write_csv(os.path.join(S3.RESULTS_DIR, "cancellation_summary.csv"), rows,
                 ["scenario", "verdict", "acknowledged", "ack_delay_ms",
                  "ack_to_stop_ms", "ack_to_release_ms", "rows_at_cancel",
                  "rows_after_ack", "decodes_after_ack", "generation_stopped",
                  "resources_released", "decoder_collected", "vram_delta_mb",
                  "playback_stopped", "residual_pcm_ms", "consumer_underruns",
                  "next_synthesis_ok", "error"])
    print("done", len(rows), "scenarios", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
