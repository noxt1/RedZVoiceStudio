"""Real playback-start check (T6/T7) on the VB-CABLE test route.

Plays the fragments of one request on ``CABLE Input`` from a callback output
stream and loopback-records ``CABLE Output``. T6 is the first device callback
that actually pulls audio; T7 is the audible start, estimated by
cross-correlating the loopback recording with the exact samples written
(no calibration tone; capture delay is part of the stated uncertainty).
No system audio setting is changed.

Usage (engine python):
  python playback_check.py --mode proto --phrase ru_s1 --reps 3
  python playback_check.py --mode baseline --phrase ru_s1 --reps 3
"""

from __future__ import annotations

import argparse
import collections
import csv
import os
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools"))

import stage1_common as S  # noqa: E402


def resample_linear(x, sr_in, sr_out):
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    if sr_in == sr_out or x.size == 0:
        return x
    n = int(round(x.size * sr_out / sr_in))
    return np.interp(np.linspace(0, 1, n, endpoint=False),
                     np.linspace(0, 1, x.size, endpoint=False), x).astype(np.float32)


class LoopbackProbe:
    def __init__(self, substr="CABLE Output", sr=48000, block=512):
        import soundcard as sc
        mics = [m for m in sc.all_microphones(include_loopback=True)
                if substr.lower() in m.name.lower()]
        if not mics:
            raise RuntimeError(f"no loopback capture for {substr!r}")
        self.mic = mics[0]
        self.sr, self.block = sr, block
        self.blocks = []
        self._stop = threading.Event()
        self._thread = None

    def _run(self):
        with self.mic.recorder(samplerate=self.sr, channels=1, blocksize=self.block) as rec:
            while not self._stop.is_set():
                data = rec.record(numframes=self.block)
                self.blocks.append(np.asarray(data, dtype=np.float32).reshape(-1))

    def start(self):
        self.blocks.clear()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def signal(self):
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, np.float32)


class Player:
    """Callback output on the test route with underflow accounting and the
    exact samples written (for the correlation)."""

    def __init__(self, substr="CABLE Input", sr=48000, blocksize=1024):
        import sounddevice as sd
        self.sr, self.blocksize = sr, blocksize
        self.q = collections.deque()
        self.lock = threading.Lock()
        self.underruns = self.missing_frames = self.played_frames = 0
        self.total_written = 0
        self.written = []
        self.first_write_ts = None
        self.first_pull_ts = None
        devs = [d for d in sd.query_devices() if substr.lower() in d["name"].lower()
                and d["max_output_channels"] > 0]
        if not devs:
            raise RuntimeError(f"no output device matching {substr!r}")
        self.device = devs[0]["index"]
        self.device_name = devs[0]["name"]
        self.stream = sd.OutputStream(device=self.device, samplerate=sr, channels=1,
                                      dtype="float32", blocksize=blocksize,
                                      callback=self._cb)
        self.stream.start()

    def _cb(self, outdata, frames, time_info, status):
        try:
            if status and getattr(status, "output_underflow", False):
                self.underruns += 1
        except Exception:  # noqa: BLE001
            pass
        pos = 0
        with self.lock:
            while pos < frames and self.q:
                head = self.q[0]
                take = min(frames - pos, len(head))
                outdata[pos:pos + take, 0] = head[:take]
                if take < len(head):
                    self.q[0] = head[take:]
                else:
                    self.q.popleft()
                pos += take
                self.played_frames += take
        if pos and self.first_pull_ts is None:
            self.first_pull_ts = time.perf_counter()
        if pos < frames and self.first_write_ts is not None \
                and self.played_frames < self.total_written:
            # starvation only while audio is still expected: idle callbacks
            # after the take are not underruns
            outdata[pos:, 0] = 0.0
            self.missing_frames += frames - pos

    def reset(self):
        with self.lock:
            self.written.clear()
            self.first_write_ts = None
        self.first_pull_ts = None
        self.underruns = self.missing_frames = self.played_frames = 0

    def write(self, pcm, sr=None):
        data = resample_linear(pcm, int(sr or self.sr), self.sr)
        with self.lock:
            if self.first_write_ts is None:
                self.first_write_ts = time.perf_counter()
                self.first_fragment = data.copy()
            self.q.append(data)
            self.written.append(data)
            self.total_written += len(data)
        return time.perf_counter()

    def written_pcm(self):
        with self.lock:
            parts = list(self.written)
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)

    def wait_played(self, timeout=10.0):
        total = int(sum(len(x) for x in self.written))
        end = time.perf_counter() + timeout
        while self.played_frames < total and time.perf_counter() < end:
            time.sleep(0.02)

    def close(self):
        self.stream.stop()
        self.stream.close()


def estimate_delay(rec, played, sr=48000, max_seconds=3.0):
    rec = np.asarray(rec, dtype=np.float32).reshape(-1)
    played = np.asarray(played, dtype=np.float32).reshape(-1)[:int(max_seconds * sr)]
    if played.size == 0 or rec.size < played.size:
        return {"delay_ms": None, "peak": None, "reason": "recording shorter than played"}
    n = rec.size + played.size - 1
    corr = np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(played, n)), n)
    k = int(np.argmax(corr))
    energy = float(np.sqrt((played.astype(np.float64) ** 2).sum()
                           * (rec.astype(np.float64) ** 2).sum()))
    return {"delay_ms": round(k * 1000.0 / sr, 2),
            "peak": round(float(corr[k]) / energy, 4) if energy else None,
            "reason": ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("proto", "baseline"), default="proto")
    ap.add_argument("--phrase", default="ru_s1")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--prebuffer-ms", type=float, default=400.0,
                    help="accumulate this much audio before the first device write "
                         "(without it the device starves between fragments and the "
                         "whole-take correlation is biased)")
    ap.add_argument("--out", default=os.path.join(S.OUT_DIR, "playback_check.csv"))
    args = ap.parse_args()

    from tts_backends import Zonos3Backend
    backend = Zonos3Backend()
    backend.load(S.REF_WAV)
    backend.warmup("ru")
    player = Player()
    probe = LoopbackProbe()
    sr = player.sr
    fields = ["mode", "phrase_id", "rep", "t0", "buffer_ready_ms", "t5_push_ms",
              "t6_first_pull_ms", "t7_playback_start_ms", "t7_source", "delay_ms", "peak",
              "delay_whole_ms", "peak_whole",
              "underruns", "missing_frames", "played_frames", "audio_s", "error"]
    for rep in range(args.reps):
        time.sleep(0.8)
        player.reset()
        probe.start()
        err = ""
        t0 = time.perf_counter()
        buffer_ready, audio_s = None, None
        try:
            if args.mode == "proto":
                from proto_prefix import run_proto, stream_settings
                ph = S.phrase(args.phrase)
                t0 = time.perf_counter()
                frag_times = []

                # run the prototype with a sink that writes to the real device
                class Sink:
                    last_play_ts = None
                    def __init__(self):
                        self.first = None
                        self.pending = []
                        self.buffered = 0
                        self.started = False
                        self.start_ts = None
                        self.sr = S.ZONOS_NATIVE_SR
                    def _write(self, pcm):
                        ts = player.write(pcm, self.sr)
                        frag_times.append((ts, len(pcm)))
                        if self.first is None:
                            self.first = ts
                        return ts
                    def push(self, pcm):
                        if self.started:
                            return self._write(pcm)
                        self.pending.append(pcm)
                        self.buffered += len(pcm) / self.sr
                        if self.buffered * 1000.0 >= args.prebuffer_ms:
                            self.started = True
                            self.start_ts = time.perf_counter()
                            for p in self.pending:
                                self._write(p)
                            self.pending = []
                        return time.perf_counter()
                    def finish(self, timeout=0.0):
                        if not self.started and self.pending:
                            self.started = True
                            self.start_ts = time.perf_counter()
                            for p in self.pending:
                                self._write(p)
                            self.pending = []
                sink = Sink()
                # run_proto hands fragments to the sink synchronously
                r = run_proto(backend, ph, 1234 + rep, settings=stream_settings(),
                              consumer=sink)
                buffer_ready = r["metrics"].get("first_chunk_ready_ms")
                audio_s = r["metrics"].get("audio_s")
            else:
                ph = S.phrase(args.phrase)
                t0 = time.perf_counter()
                frag_times = []
                gen = backend.stream(ph["text"], ph["lang"], {})
                first = None
                while True:
                    try:
                        part = next(gen)
                    except StopIteration:
                        break
                    ts = player.write(part, S.SAMPLE_RATE)
                    frag_times.append((ts, len(part)))
                    if first is None:
                        first = ts
                buffer_ready = round((first - t0) * 1000, 2) if first else None
                audio_s = round(sum(n for _, n in frag_times) / S.SAMPLE_RATE, 3)
            player.wait_played(timeout=20)
            time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            err = f"{type(exc).__name__}: {exc}"
        probe.stop()
        # T7 must align the gap-free start: correlate ONLY the first fragment.
        # (A whole-take correlation is biased when the device starves between
        # fragments - the recorded timeline then has silence the write
        # timeline does not.)
        first = getattr(player, "first_fragment", None)
        est = estimate_delay(probe.signal(), first if first is not None
                             else player.written_pcm(), sr)
        est_whole = estimate_delay(probe.signal(), player.written_pcm(), sr)
        # Choose the unbiased estimate: the whole-take one only when the device
        # never starved (continuous playback); otherwise the first-fragment one
        # only if its correlation peak is strong enough to trust.
        if player.missing_frames == 0 and est_whole["delay_ms"] is not None:
            est, est_source = est_whole, "whole"
        elif est["peak"] is not None and est["peak"] >= 0.3:
            est_source = "first_fragment"
        else:
            est, est_source = {"delay_ms": None, "peak": est["peak"]}, "not_measured"
        t7 = None
        if est["delay_ms"] is not None and player.first_write_ts is not None:
            t7 = round((player.first_write_ts + est["delay_ms"] / 1000.0 - t0) * 1000, 1)
        row = {"mode": args.mode, "phrase_id": args.phrase, "rep": rep,
               "t0": round(t0, 6), "buffer_ready_ms": buffer_ready,
               "t5_push_ms": round((player.first_write_ts - t0) * 1000, 1) if player.first_write_ts else None,
               "t6_first_pull_ms": round((player.first_pull_ts - t0) * 1000, 1) if player.first_pull_ts else None,
               "t7_playback_start_ms": t7, "delay_ms": est["delay_ms"],
               "peak": est["peak"], "t7_source": est_source,
               "delay_whole_ms": est_whole["delay_ms"], "peak_whole": est_whole["peak"],
               "underruns": player.underruns,
               "missing_frames": player.missing_frames,
               "played_frames": player.played_frames, "audio_s": audio_s, "error": err}
        S.append_csv(args.out, row, fields)
        print(row, flush=True)
    player.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
