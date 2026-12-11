"""60-minute memory attribution soak for the new Streaming Engine (2026-12-11).

One controlled real-model workload (two sessions, Zonos + whisper + opus-mt)
with SEPARATE telemetry sources instead of one working-set number:

* RSS (Windows working set) and Private Bytes (committed) from psapi,
  with their peaks;
* tracemalloc (15 frames) - Python allocations only; snapshots at phase
  edges, diff by line and by file;
* gc object census by type at the same points (count, shallow size, numpy
  bytes);
* CUDA allocator: allocated / reserved / active / segments / retries / OOMs;
* pinned host allocator: ``torch.cuda.host_memory_stats()``;
* device VRAM: ``torch.cuda.mem_get_info()`` (whole device) plus the
  allocator's reserved bytes;
* thread count (Python and process);
* queues, active requests, completed/cancelled/errors per direction;
* TTS stream gauge, Zonos ``model.generate`` gauge and chunk counters, so a
  cancellation can be proven to land mid-generation.

Phases (all marked in the CSV): warm-up (excluded from steady state),
sustained load, queue drain, idle release. Cancellation probes alternate
between the two directions during the load phase.

Raw CSV, JSON summary, event JSONL and logs go to
``B:\\Auraloom-Memory-Attribution-2026-12-11`` (temp on B:, never user data).
Nothing here changes a product default.

Run (engine venv):
    "%LOCALAPPDATA%\\Auraloom\\engine\\Scripts\\python.exe" ^
        experiments\\streaming_engine_memory_attribution_2026-12-11\\attribution.py ^
        --mode new --minutes 60
    ... --mode old --minutes 12
"""

from __future__ import annotations

import argparse
import collections
import csv
import gc
import json
import os
import sys
import threading
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_DIR = os.path.join(os.path.dirname(HERE),
                       "streaming_engine_real_models_2026-12-11")
sys.path.insert(0, REAL_DIR)

import numpy as np  # noqa: E402

import corpus  # noqa: E402
import real_models as rm  # noqa: E402

OUT_ROOT = os.environ.get(
    "AURALOOM_ATTR_OUT", r"B:\Auraloom-Memory-Attribution-2026-12-11")
SR = rm.SR_TTS
SINKS = ("cable_out", "monitor_out")
BUFFER_STATE = ("_pushed", "_played", "_pending_rid", "_floor", "_ended",
                "_cancelled", "_live", "_retired", "_entries")


def log(message: str) -> None:
    print(message, flush=True)


# ---------------------------------------------------------------------------
# Process memory (RSS and Private Bytes are different questions)
# ---------------------------------------------------------------------------


def _make_memory_reader():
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

    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wt.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wt.HANDLE, ctypes.POINTER(Counters), wt.DWORD]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    handle = kernel32.GetCurrentProcess()
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)

    def read() -> dict:
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters),
                                          counters.cb):
            raise ctypes.WinError()
        return {
            # On Windows RSS is the working set; kept as two names because
            # the task asks for both and they must not be conflated with
            # Private Bytes (committed, includes paged-out pages).
            "rss_mb": round(counters.WorkingSetSize / 2**20, 1),
            "working_set_mb": round(counters.WorkingSetSize / 2**20, 1),
            "peak_working_set_mb": round(
                counters.PeakWorkingSetSize / 2**20, 1),
            "private_mb": round(counters.PrivateUsage / 2**20, 1),
            "peak_private_mb": round(counters.PeakPagefileUsage / 2**20, 1),
        }

    return read


_read_process_memory = _make_memory_reader() if os.name == "nt" else None

BASE_FIELDS = ["rss_mb", "working_set_mb", "peak_working_set_mb",
               "private_mb", "peak_private_mb"]
TORCH_FIELDS = [
    "cuda_allocated_mb", "cuda_reserved_mb", "cuda_peak_allocated_mb",
    "cuda_active_mb", "cuda_inactive_split_mb", "cuda_segments",
    "cuda_alloc_retries", "cuda_ooms",
    "host_allocated_mb", "host_reserved_mb", "host_reserved_peak_mb",
    "host_segments", "host_alloc_retries", "host_ooms",
    "vram_device_used_mb", "vram_device_total_mb",
]
DIR_FIELDS = []
for _prefix in ("out", "in"):
    DIR_FIELDS += [f"q_{_prefix}", f"active_{_prefix}",
                   f"{_prefix}_submitted", f"{_prefix}_accepted",
                   f"{_prefix}_rejected_full", f"{_prefix}_processed",
                   f"{_prefix}_completed", f"{_prefix}_cancelled",
                   f"{_prefix}_errors", f"{_prefix}_tts_chunks",
                   f"{_prefix}_audio_frames"]
TTS_FIELDS = ["tts_active_out", "tts_active_in", "tts_started",
              "tts_finished", "tts_chunks", "tts_chunks_after_cancel",
              "zonos_generate_active", "zonos_generate_started",
              "zonos_generate_finished"]
BUF_FIELDS = []
for _sink in ("cable", "monitor"):
    BUF_FIELDS += [f"buf_retired_{_sink}", f"buf_live_{_sink}",
                   f"buf_pushed_{_sink}", f"buf_played_{_sink}",
                   f"buf_pending_rid_{_sink}", f"buf_entries_{_sink}",
                   f"pending_ms_{_sink}", f"underruns_{_sink}"]
RUN_FIELDS = ["t_s", "phase", "threads_py", "threads_proc", "sessions",
              "accepted_total", "submitted_total", "rejected_total",
              "traced_mb", "traced_peak_mb", "tracemalloc_mb",
              "metrics_live", "metrics_finished_total"]
SAMPLE_FIELDS = (RUN_FIELDS + BASE_FIELDS + TORCH_FIELDS + DIR_FIELDS
                 + TTS_FIELDS + BUF_FIELDS)


def memory() -> dict:
    data = (_read_process_memory() if _read_process_memory
            else {key: 0.0 for key in BASE_FIELDS})
    try:
        import torch

        if torch.cuda.is_available():
            free, total = torch.cuda.mem_get_info()
            data["vram_device_used_mb"] = round((total - free) / 2**20, 1)
            data["vram_device_total_mb"] = round(total / 2**20, 1)
            stats = torch.cuda.memory_stats()
            for key, name in (
                    ("allocated_bytes.all.current", "cuda_allocated_mb"),
                    ("reserved_bytes.all.current", "cuda_reserved_mb"),
                    ("allocated_bytes.all.peak", "cuda_peak_allocated_mb"),
                    ("active_bytes.all.current", "cuda_active_mb"),
                    ("inactive_split_bytes.all.current",
                     "cuda_inactive_split_mb"),
                    ("segment.all.current", "cuda_segments"),
                    ("num_alloc_retries", "cuda_alloc_retries"),
                    ("num_ooms", "cuda_ooms")):
                value = stats.get(key)
                if value is not None and "bytes" in key:
                    value = round(value / 2**20, 1)
                data[name] = value
            host = torch.cuda.host_memory_stats()
            for key, name in (
                    ("allocated_bytes.all.current", "host_allocated_mb"),
                    ("reserved_bytes.all.current", "host_reserved_mb"),
                    ("reserved_bytes.all.peak", "host_reserved_peak_mb"),
                    ("segment.all.current", "host_segments"),
                    ("num_alloc_retries", "host_alloc_retries"),
                    ("num_ooms", "host_ooms")):
                value = host.get(key)
                if value is not None and "bytes" in key:
                    value = round(value / 2**20, 1)
                data[name] = value
    except Exception:  # noqa: BLE001 - memory evidence is optional per source
        pass
    return data


# ---------------------------------------------------------------------------
# gc census / tracemalloc (same methodology as the 2026-12-11 soak)
# ---------------------------------------------------------------------------

_REFERRER_SKIP = {"builtins.int", "builtins.str", "builtins.NoneType",
                  "builtins.bool", "builtins.float", "builtins.bytes",
                  "builtins.tuple", "builtins.dict", "builtins.list"}


def type_census() -> dict:
    names: dict[type, str] = {}
    counts: collections.Counter = collections.Counter()
    sizes: collections.Counter = collections.Counter()
    pcm_bytes: collections.Counter = collections.Counter()
    samples: dict[str, object] = {}
    for obj in gc.get_objects():
        cls = type(obj)
        name = names.get(cls)
        if name is None:
            name = f"{cls.__module__}.{cls.__qualname__}"
            names[cls] = name
        counts[name] += 1
        try:
            sizes[name] += sys.getsizeof(obj)
        except Exception:  # noqa: BLE001
            pass
        if isinstance(obj, np.ndarray):
            pcm_bytes[name] += int(obj.nbytes)
        if name not in samples:
            samples[name] = obj
    return {"counts": counts, "sizes": sizes, "numpy_bytes": pcm_bytes,
            "samples": samples}


def census_diff(before: dict, after: dict, limit: int = 25) -> list[dict]:
    rows = []
    names = set(before["counts"]) | set(after["counts"])
    for name in names:
        delta = after["counts"].get(name, 0) - before["counts"].get(name, 0)
        if delta <= 0:
            continue
        rows.append({
            "type": name,
            "count_delta": delta,
            "count_end": after["counts"].get(name, 0),
            "shallow_kb_delta": round(
                (after["sizes"].get(name, 0)
                 - before["sizes"].get(name, 0)) / 1024.0, 1),
            "numpy_mb_end": round(after["numpy_bytes"].get(name, 0) / 2**20, 2),
        })
    rows.sort(key=lambda row: row["shallow_kb_delta"], reverse=True)
    return rows[:limit]


def referrer_summary(obj) -> dict:
    try:
        refs = gc.get_referrers(obj)
    except Exception:  # noqa: BLE001
        return {}
    summary: collections.Counter = collections.Counter()
    for ref in refs[:50]:
        cls = type(ref)
        summary[f"{cls.__module__}.{cls.__qualname__}"] += 1
    return dict(summary.most_common(10))


def tm_diff(before, after, limit: int = 30) -> list[dict]:
    if before is None or after is None:
        return []
    rows = []
    for stat in after.compare_to(before, "lineno")[:limit * 2]:
        if stat.size_diff <= 0:
            continue
        frame = stat.traceback[0]
        rows.append({"site": f"{frame.filename}:{frame.lineno}",
                     "size_kb": round(stat.size_diff / 1024.0, 1),
                     "count": stat.count_diff})
        if len(rows) >= limit:
            break
    return rows


def tm_by_file(before, after, limit: int = 15) -> list[dict]:
    if before is None or after is None:
        return []
    rows = []
    for stat in after.compare_to(before, "filename")[:limit]:
        if stat.size_diff <= 0:
            continue
        rows.append({"file": stat.traceback[0].filename,
                     "size_kb": round(stat.size_diff / 1024.0, 1)})
    return rows


# ---------------------------------------------------------------------------
# TTS / Zonos gauges
# ---------------------------------------------------------------------------


class TtsProbe:
    """Wraps the TTS adapter: stream gauge, chunk counter, Zonos gauge."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self._lock = threading.Lock()
        self._active = {"outgoing": 0, "incoming": 0}
        self.started = 0
        self.finished = 0
        self.chunks = 0
        self.chunks_after_cancel = 0
        self.generate_active = 0
        self.generate_started = 0
        self.generate_finished = 0

    @staticmethod
    def direction(lang: str) -> str:
        return "outgoing" if (lang or "") == "es" else "incoming"

    def stream(self, text, lang, params, token):
        key = self.direction(lang)
        with self._lock:
            self._active[key] += 1
            self.started += 1
        try:
            for chunk in self.inner.stream(text, lang, params, token):
                with self._lock:
                    self.chunks += 1
                    if token.is_set():
                        self.chunks_after_cancel += 1
                yield chunk
        finally:
            with self._lock:
                self._active[key] -= 1
                self.finished += 1

    def wrap_zonos(self, backend) -> bool:
        """Wrap ``model.generate`` so mid-generation is observable."""
        try:
            model = backend.model
            original = model.generate

            def generate_probe(*args, **kwargs):
                with self._lock:
                    self.generate_active += 1
                    self.generate_started += 1
                try:
                    return original(*args, **kwargs)
                finally:
                    with self._lock:
                        self.generate_active -= 1
                        self.generate_finished += 1

            model.generate = generate_probe
            return True
        except Exception:  # noqa: BLE001 - gauge is evidence, not a gate
            return False

    def active(self, direction) -> int:
        with self._lock:
            return self._active[getattr(direction, "value", direction)]

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "tts_active_out": self._active["outgoing"],
                "tts_active_in": self._active["incoming"],
                "tts_started": self.started,
                "tts_finished": self.finished,
                "tts_chunks": self.chunks,
                "tts_chunks_after_cancel": self.chunks_after_cancel,
                "zonos_generate_active": self.generate_active,
                "zonos_generate_started": self.generate_started,
                "zonos_generate_finished": self.generate_finished,
            }


# ---------------------------------------------------------------------------
# Pump (same as the 2026-12-11 soak)
# ---------------------------------------------------------------------------


class Pump(threading.Thread):
    def __init__(self, engine, sample_rate: int, block: int = 1024) -> None:
        super().__init__(daemon=True, name="attribution-pump")
        self.engine = engine
        self.block = block
        self.period = block / float(sample_rate)
        self.stop_event = threading.Event()

    def run(self) -> None:
        deadline = time.monotonic()
        while not self.stop_event.is_set():
            self.engine.pump(self.block)
            deadline += self.period
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                deadline = time.monotonic()


# ---------------------------------------------------------------------------
# Aggregation helpers
# ---------------------------------------------------------------------------


def slope_per_min(samples: list[dict], key: str,
                  start_s: float = 0.0, end_s: float | None = None) -> float:
    rows = [(s["t_s"], s[key]) for s in samples
            if s.get(key) is not None and s["t_s"] >= start_s
            and (end_s is None or s["t_s"] <= end_s)]
    n = len(rows)
    if n < 3:
        return 0.0
    mx = sum(t for t, _ in rows) / n
    my = sum(v for _, v in rows) / n
    denom = sum((t - mx) ** 2 for t, _ in rows)
    if denom == 0:
        return 0.0
    return sum((t - mx) * (v - my) for t, v in rows) / denom * 60.0


def window_medians(samples: list[dict], key: str, window_s: int = 300) -> list:
    if not samples:
        return []
    rows = []
    start = 0.0
    end = samples[-1]["t_s"]
    while start <= end:
        values = [s[key] for s in samples
                  if start <= s["t_s"] < start + window_s
                  and s.get(key) is not None]
        if values:
            values.sort()
            rows.append({"window": f"{int(start)}-{int(start + window_s)}s",
                         "n": len(values),
                         "median": round(values[len(values) // 2], 1),
                         "min": round(values[0], 1),
                         "max": round(values[-1], 1)})
        start += window_s
    return rows


def phase_samples(samples: list[dict], phase: str) -> list[dict]:
    return [s for s in samples if s.get("phase") == phase]


def _stats(samples: list[dict], key: str) -> dict:
    if not samples:
        return {}
    values = [s[key] for s in samples if s.get(key) is not None]
    if not values:
        return {}
    half = len(values) // 2
    return {
        "first": values[0], "last": values[-1],
        "min": min(values), "max": max(values),
        "slope_first_half_mb_per_min": round(
            slope_per_min(samples[:len(samples) // 2], key), 3),
        "slope_second_half_mb_per_min": round(
            slope_per_min(samples[len(samples) // 2:], key), 3),
        "windows": window_medians(samples, key),
    }


# ---------------------------------------------------------------------------
# Stage stand-ins for the isolation runs (memory attribution only)
# ---------------------------------------------------------------------------


class FakeAsr:
    TEXTS = {"ru": "Привет, как дела? Подожди меня здесь.",
             "es": "Hola, ¿qué tal? Espera un momento."}

    def transcribe(self, pcm, sample_rate, language, partial, token):
        from auraloom_stream.core.adapters import AsrResult

        token.raise_if_cancelled()
        lang = language or "ru"
        return AsrResult(text=self.TEXTS.get(lang, self.TEXTS["ru"]),
                         lang=lang, duration_ms=1)


class FakeMt:
    def translate(self, text, src, dst, context, token):
        token.raise_if_cancelled()
        return text


class FakeTts:
    def stream(self, text, lang, params, token):
        from auraloom_stream.core.types import AudioChunk

        for index in range(4):
            if token.is_set():
                return
            yield AudioChunk(pcm=np.full(2400, 0.05, dtype=np.float32),
                             sample_rate=SR, seq=index, final=index == 3)


# ---------------------------------------------------------------------------
# New engine run
# ---------------------------------------------------------------------------


class NewRun:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.tag = args.tag or f"new_{int(args.minutes)}min"
        self.samples: list[dict] = []
        self.events: list[dict] = []
        self.snapshots: dict[str, dict] = {}
        self.submitted = 0
        self.accepted = 0
        self.rejected = 0
        self.index = 0
        self.phase = "warmup"
        self.measured_start = 0.0
        self.last_sample = 0.0
        self._csv = None
        self._csv_writer = None
        self._events_path = None

    # ---------- output ----------
    def event(self, payload: dict) -> None:
        payload = {"wall": time.strftime("%H:%M:%S"), **payload}
        self.events.append(payload)
        with open(self._events_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False,
                                    default=str) + "\n")
        log(f"[attr] {payload.get('event')}: "
            + json.dumps({k: v for k, v in payload.items()
                          if k not in ('event', 'wall')},
                         ensure_ascii=False, default=str)[:400])

    # ---------- setup ----------
    def setup(self) -> None:
        from auraloom_stream.core.adapters import AdapterSet
        from auraloom_stream.core.runtime import (EngineConfig,
                                                  StreamingEngineCore)

        isolate = getattr(self.args, "isolate", "none")
        want_asr = isolate in ("none", "asr_mt", "asr")
        want_mt = isolate in ("none", "asr_mt", "mt")
        want_tts = isolate in ("none", "tts")
        log(f"[attr] loading real models (isolate={isolate})")
        self.models = rm.RealModels(
            log=log, asr=want_asr, mt=want_mt, tts=want_tts)
        base = rm.make_adapters(self.models)
        if want_tts:
            self.tts_probe = TtsProbe(base.tts)
            self.zonos_wrapped = self.tts_probe.wrap_zonos(self.models.tts)
            tts_adapter = self.tts_probe
        else:
            self.tts_probe = None
            self.zonos_wrapped = False
            tts_adapter = FakeTts()
        log(f"[attr] Zonos generate gauge installed: {self.zonos_wrapped}")
        adapters = AdapterSet(
            asr=base.asr if want_asr else FakeAsr(),
            mt=base.mt if want_mt else FakeMt(),
            tts=tts_adapter, echo=base.echo)
        self.engine = StreamingEngineCore(
            adapters, EngineConfig(sample_rate=SR, queue_capacity=32))
        log("[attr] preloading corpus audio")
        self.ru_pool = [rm.read_wav(item["path"])
                        for item in corpus.ru_items(self.models)]
        self.es_pool = [rm.read_wav(item["path"]) for item in corpus.es_items()]
        self.engine.start()
        self.pump = Pump(self.engine, SR)
        self.pump.start()
        self.memory_after_load = memory()

    # ---------- workload ----------
    def submit_one(self) -> bool:
        from auraloom_stream.core.session import Direction

        direction = (Direction.OUTGOING if self.index % 2 == 0
                     else Direction.INCOMING)
        pool = self.ru_pool if direction is Direction.OUTGOING else self.es_pool
        audio, sr = pool[self.index % len(pool)]
        self.index += 1
        self.submitted += 1
        if self.engine.submit(direction, audio, sr) is not None:
            self.accepted += 1
            return True
        self.rejected += 1
        return False

    def idle(self) -> bool:
        if any(s.queue_depth or s.active_requests
               for s in self.engine.sessions.values()):
            return False
        return all(self.engine.playback.buffer(sink).pending_ms() <= 0
                   for sink in SINKS)

    # ---------- sampling ----------
    def _metrics_state(self) -> tuple[int, int]:
        metrics = self.engine.metrics
        with metrics._lock:  # read-only research probe
            return len(metrics._live), len(metrics._finished)

    def sample(self) -> dict:
        now = time.monotonic()
        row: dict = {"t_s": round(now - self.measured_start, 1),
                     "phase": self.phase}
        row.update(memory())
        row["threads_py"] = threading.active_count()
        row["threads_proc"] = self._thread_count()
        row["sessions"] = len(self.engine.sessions)
        row["accepted_total"] = self.accepted
        row["submitted_total"] = self.submitted
        row["rejected_total"] = self.rejected
        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
            row["traced_mb"] = round(current / 2**20, 2)
            row["traced_peak_mb"] = round(peak / 2**20, 2)
            row["tracemalloc_mb"] = round(
                tracemalloc.get_tracemalloc_memory() / 2**20, 2)
        live, finished = self._metrics_state()
        row["metrics_live"] = live
        row["metrics_finished_total"] = finished
        for direction, prefix in ((self._direction("OUTGOING"), "out"),
                                  (self._direction("INCOMING"), "in")):
            session = self.engine.sessions[direction]
            row[f"q_{prefix}"] = session.queue_depth
            row[f"active_{prefix}"] = session.active_requests
            stats = session.stats.as_dict()
            for name in ("submitted", "accepted", "rejected_full",
                         "processed", "completed", "cancelled", "errors",
                         "tts_chunks", "audio_frames"):
                row[f"{prefix}_{name}"] = stats.get(name)
        if self.tts_probe is not None:
            row.update(self.tts_probe.snapshot())
        for sink in SINKS:
            short = "cable" if sink == "cable_out" else "monitor"
            try:
                buf = self.engine.playback.buffer(sink)
            except Exception:  # noqa: BLE001
                continue
            row[f"buf_retired_{short}"] = len(buf._retired)
            row[f"buf_live_{short}"] = len(buf._live)
            row[f"buf_pushed_{short}"] = len(buf._pushed)
            row[f"buf_played_{short}"] = len(buf._played)
            row[f"buf_pending_rid_{short}"] = len(buf._pending_rid)
            row[f"buf_entries_{short}"] = len(buf._entries)
            row[f"pending_ms_{short}"] = round(buf.pending_ms(), 1)
            row[f"underruns_{short}"] = buf.underruns()
        self._csv_writer.writerow(row)
        self._csv.flush()
        self.samples.append(row)
        self.last_sample = now
        return row

    @staticmethod
    def _direction(name: str):
        from auraloom_stream.core.session import Direction

        return Direction[name]

    @staticmethod
    def _thread_count() -> int:
        try:
            import psutil

            return psutil.Process().num_threads()
        except Exception:  # noqa: BLE001
            return 0

    def tick(self) -> None:
        if time.monotonic() - self.last_sample >= self.args.sample:
            self.sample()

    # ---------- snapshots ----------
    def snapshot_point(self, name: str) -> None:
        gc.collect()
        snap = tracemalloc.take_snapshot() if tracemalloc.is_tracing() else None
        census = type_census()
        mem = memory()
        entry = {"event": "snapshot", "name": name,
                 "t_s": round(time.monotonic() - self.measured_start, 1),
                 "phase": self.phase, "memory": mem}
        if self._snap0 is not None and snap is not None:
            entry["tracemalloc_top"] = tm_diff(self._snap0, snap, limit=20)
            entry["tracemalloc_by_file"] = tm_by_file(self._snap0, snap)
        if self._census0 is not None:
            entry["census_growth"] = census_diff(self._census0, census,
                                                limit=20)
        self.event({key: entry[key] for key in entry
                    if key in ("event", "name", "t_s", "phase", "memory")})
        self.snapshots[name] = entry
        self._last_snap = snap
        self._last_census = census
        # Keep the CSV dense: take one sample right at the phase edge.
        self.sample()

    # ---------- cancellation probe ----------
    def cancel_probe(self, direction_name: str) -> None:
        direction = self._direction(direction_name)
        other = self._direction(
            "INCOMING" if direction_name == "OUTGOING" else "OUTGOING")
        session = self.engine.sessions[direction]
        other_session = self.engine.sessions[other]
        self.phase = "cancel"
        if self.tts_probe is None:
            return
        deadline = time.monotonic() + self.args.cancel_wait
        mid_generation = False
        while time.monotonic() < deadline:
            self.tick()
            if (session.active_requests > 0
                    and self.tts_probe.active(direction) > 0
                    and self.tts_probe.snapshot(
                    )["zonos_generate_active"] > 0):
                mid_generation = True
                break
            time.sleep(0.05)
        before = session.stats.as_dict()
        active_before = session.active_requests
        other_before = other_session.stats.processed
        gauge = self.tts_probe.snapshot()
        chunks_before = gauge["tts_chunks"]
        t0 = time.monotonic()
        discarded = self.engine.cancel(direction)
        quiesced = False
        while time.monotonic() - t0 < self.args.quiesce_timeout:
            self.tick()
            if session.active_requests == 0 and session.queue_depth == 0:
                quiesced = True
                break
            time.sleep(0.05)
        elapsed = time.monotonic() - t0
        after = session.stats.as_dict()
        gauge_end = self.tts_probe.snapshot()
        self.event({
            "event": "cancel_probe", "direction": direction_name,
            "mid_zonos_generation": mid_generation,
            "zonos_generate_active_at_cancel": gauge["zonos_generate_active"],
            "tts_active_at_cancel": gauge[f"tts_active_{'out' if direction_name == 'OUTGOING' else 'in'}"],
            "discarded_queued": discarded,
            "quiesced": quiesced, "quiesce_s": round(elapsed, 2),
            "processed_delta": after["processed"] - before["processed"],
            "cancelled_delta": after["cancelled"] - before["cancelled"],
            "chunks_delta": gauge_end["tts_chunks"] - chunks_before,
            "chunks_after_cancel_total":
                gauge_end["tts_chunks_after_cancel"],
            "other_direction_processed_delta":
                other_session.stats.processed - other_before,
            "active_at_cancel": active_before,
        })
        session.reset()
        self.phase = "load"

    # ---------- main ----------
    def run(self) -> dict:
        args = self.args
        os.makedirs(OUT_ROOT, exist_ok=True)
        self._events_path = os.path.join(OUT_ROOT, f"{self.tag}_events.jsonl")
        open(self._events_path, "w", encoding="utf-8").close()
        self._csv_path = os.path.join(OUT_ROOT, f"{self.tag}.csv")
        self._csv = open(self._csv_path, "w", encoding="utf-8", newline="")
        self._csv_writer = csv.DictWriter(
            self._csv, fieldnames=SAMPLE_FIELDS, extrasaction="ignore",
            restval="")
        self._csv_writer.writeheader()
        self._snap0 = None
        self._census0 = None
        self._last_snap = None
        self._last_census = None

        self.setup()
        try:
            # ---- warm-up (excluded from steady state) ----
            warm_start = time.monotonic()
            warm_end = warm_start + args.warmup
            while time.monotonic() < warm_end:
                if not self.submit_one():
                    time.sleep(0.05)
            log(f"[attr] warm-up done: submitted={self.submitted} "
                f"accepted={self.accepted} rejected={self.rejected}")

            # ---- measurement start ----
            gc.collect()
            mem0 = memory()
            tracemalloc.start(15)
            self._snap0 = tracemalloc.take_snapshot()
            self._census0 = type_census()
            self.measured_start = time.monotonic()
            self.last_sample = self.measured_start
            self.phase = "load"
            self.event({"event": "measured_start",
                        "warmup_s": round(time.monotonic() - warm_start, 1),
                        "memory_after_models": self.memory_after_load,
                        "memory_start": mem0})
            self.sample()

            load_end = self.measured_start + args.load * 60.0
            drain_deadline = load_end + args.drain
            total_end = self.measured_start + args.minutes * 60.0
            next_cancel = self.measured_start + args.cancel_every
            cancel_index = 0
            mid_done = False
            drained = False
            drain_gave_up = False
            release_start = None
            while time.monotonic() < total_end:
                now = time.monotonic()
                if now < load_end:
                    self.phase = "load"
                    if not self.submit_one():
                        time.sleep(0.05)
                    if now >= next_cancel:
                        direction = ("OUTGOING" if cancel_index % 2 == 0
                                     else "INCOMING")
                        cancel_index += 1
                        self.cancel_probe(direction)
                        next_cancel = time.monotonic() + args.cancel_every
                    if (not mid_done
                            and now - self.measured_start >= args.load * 30.0):
                        mid_done = True
                        self.snapshot_point("mid_load")
                elif not drained and now < drain_deadline:
                    self.phase = "drain"
                    if self.idle():
                        drained = True
                        self.event({"event": "drained",
                                    "t_s": round(now - self.measured_start, 1),
                                    "memory": memory()})
                        self.snapshot_point("after_drain")
                        release_start = time.monotonic()
                    else:
                        time.sleep(0.1)
                elif not drained and not drain_gave_up:
                    # The drain budget expired: cancel the backlog so the
                    # release phase still measures an idle engine, and say so.
                    drain_gave_up = True
                    self.phase = "drain_timeout"
                    for direction in list(self.engine.sessions):
                        self.engine.cancel(direction)
                    gave_up_deadline = time.monotonic() + 180
                    while (time.monotonic() < gave_up_deadline
                           and not self.idle()):
                        self.tick()
                        time.sleep(0.1)
                    idle_after = self.idle()
                    for direction in list(self.engine.sessions):
                        self.engine.sessions[direction].reset()
                    self.event({"event": "drain_timeout",
                                "idle_after_cancel": idle_after,
                                "t_s": round(now - self.measured_start, 1),
                                "memory": memory()})
                    self.snapshot_point("after_drain_cancel")
                    release_start = time.monotonic()
                else:
                    self.phase = "release"
                    if release_start is None:
                        release_start = time.monotonic()
                        self.event({"event": "release_start",
                                    "drained": drained,
                                    "t_s": round(now - self.measured_start, 1),
                                    "memory": memory()})
                    time.sleep(0.1)
                self.tick()

            # ---- end of release ----
            self.phase = "release"
            end_memory = memory()
            self.event({"event": "measured_end",
                        "t_s": round(time.monotonic() - self.measured_start, 1),
                        "memory": end_memory,
                        "underruns": {sink: self.engine.playback.buffer(
                            sink).underruns() for sink in SINKS}})
            self.snapshot_point("end_release")

            # ---- trim while idle: resident pages vs committed ----
            self.phase = "trim"
            trim_before = memory()
            self._trim()
            time.sleep(3)
            trim_after = memory()
            self.event({"event": "trim_idle", "before": trim_before,
                        "after": trim_after})

            # ---- teardown: engine, then models ----
            self.pump.stop_event.set()
            self.pump.join(3)
            stuck = self.engine.stop()
            engine_stopped = memory()
            self.models.close()
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:  # noqa: BLE001
                pass
            teardown = memory()
            self._trim()
            time.sleep(2)
            teardown_trimmed = memory()
            self.event({"event": "teardown", "stuck_threads": stuck,
                        "engine_stopped": engine_stopped,
                        "after_models_close": teardown,
                        "after_trim": teardown_trimmed})
        finally:
            if not self._csv.closed:
                self._csv.close()
            if tracemalloc.is_tracing():
                tracemalloc.stop()

        return self.summary(mem0, end_memory, trim_before, trim_after,
                            engine_stopped, teardown, teardown_trimmed)

    @staticmethod
    def _trim() -> None:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.SetProcessWorkingSetSize.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        handle = kernel32.GetCurrentProcess()
        kernel32.SetProcessWorkingSetSize(
            handle, ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)

    # ---------- summary ----------
    def summary(self, mem0, end_memory, trim_before, trim_after,
                engine_stopped, teardown, teardown_trimmed) -> dict:
        load = phase_samples(self.samples, "load")
        drain = phase_samples(self.samples, "drain")
        release = phase_samples(self.samples, "release")
        cancel = phase_samples(self.samples, "cancel")
        keys = ("rss_mb", "private_mb", "host_reserved_mb",
                "cuda_reserved_mb", "traced_mb")
        ref = load[0] if load else mem0

        def delta(a, b, key):
            if a is None or b is None or a.get(key) is None or b.get(key) is None:
                return None
            return round(a[key] - b[key], 1)

        def residual(end, start):
            if not end or not start or end.get("private_mb") is None \
                    or start.get("private_mb") is None:
                return None
            value = end["private_mb"] - start["private_mb"]
            value -= ((end.get("host_reserved_mb") or 0)
                      - (start.get("host_reserved_mb") or 0))
            value -= ((end.get("traced_mb") or 0)
                      - (start.get("traced_mb") or 0))
            return round(value, 1)

        attribution = {}
        for key in keys:
            attribution[key] = {
                "start": ref.get(key),
                "load_end": load[-1].get(key) if load else None,
                "release_end": release[-1].get(key) if release else None,
                "delta_load_mb": delta(load[-1] if load else None, ref, key),
                "delta_release_mb": (delta(release[-1], load[-1], key)
                                     if release and load else None),
            }
        residual_load = residual(load[-1] if load else None, ref)
        residual_release = (residual(release[-1], load[-1])
                            if release and load else None)
        last10_start = (load[-1]["t_s"] - 600) if load else 0
        plateau = {
            "load_last_10min_slope": {
                key: round(slope_per_min(load, key, last10_start), 3)
                for key in ("private_mb", "rss_mb", "host_reserved_mb",
                            "cuda_reserved_mb", "traced_mb")},
            "release_slope": {
                key: round(slope_per_min(release, key), 3)
                for key in ("private_mb", "rss_mb", "host_reserved_mb",
                            "cuda_reserved_mb", "traced_mb")},
        }
        summary = {
            "mode": "new", "tag": self.tag, "date": "2026-12-11",
            "branch": "fix/streaming-memory-attribution-2026-12-11",
            "base": "be76ef6", "args": vars(self.args),
            "csv": self._csv_path, "events": self._events_path,
            "zonos_generate_gauge": self.zonos_wrapped,
            "counters": {"submitted": self.submitted,
                         "accepted": self.accepted,
                         "rejected": self.rejected},
            "memory_after_models": self.memory_after_load,
            "memory_start": mem0, "memory_end_release": end_memory,
            "trim_idle": {"before": trim_before, "after": trim_after},
            "teardown": {"engine_stopped": engine_stopped,
                         "after_models_close": teardown,
                         "after_trim": teardown_trimmed},
            "attribution": attribution,
            "residual_estimate_mb": {"load": residual_load,
                                     "release": residual_release},
            "steady_state": {key: _stats(load, key) for key in keys},
            "drain": {key: _stats(drain, key) for key in keys},
            "release": {key: _stats(release, key) for key in keys},
            "cancel": {key: _stats(cancel, key) for key in keys},
            "plateau": plateau,
            "samples": len(self.samples),
            "snapshots": self.snapshots,
            "events": self.events,
        }
        path = os.path.join(OUT_ROOT, f"{self.tag}.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=1,
                      default=str)
        log(f"[attr] saved {path}")
        return summary


# ---------------------------------------------------------------------------
# Old engine control (real process over IPC)
# ---------------------------------------------------------------------------


def run_old(args: argparse.Namespace) -> dict:
    import psutil

    from old_engine import OldEngineProcess

    tag = args.tag or f"old_{int(args.minutes)}min"
    os.makedirs(OUT_ROOT, exist_ok=True)
    log_dir = os.path.join(OUT_ROOT, "logs")
    ru_paths = [os.path.join(rm.WORK_DIR, "ru_sources", f"{entry['id']}.wav")
                for entry in corpus.RU_ITEMS]
    es_items = corpus.es_items()
    es_paths = [item["path"] for item in es_items]
    es_texts = [item["text"] for item in es_items]
    for path in ru_paths:
        if not os.path.isfile(path):
            raise SystemExit(f"missing cached RU source: {path}")

    proc = OldEngineProcess(rm.REFERENCE, log_dir=log_dir, tag="old")
    samples: list[dict] = []
    engine_stats: list[dict] = []
    stop = threading.Event()
    process = None

    def resolve_process():
        root = psutil.Process(proc.proc.pid)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            children = root.children(recursive=True)
            if children:
                return max(children, key=lambda c: c.memory_info().rss)
            time.sleep(0.5)
        return root

    def sampler() -> None:
        started = time.monotonic()
        while not stop.is_set():
            try:
                info = process.memory_info()
                samples.append({
                    "t_s": round(time.monotonic() - started, 1),
                    "rss_mb": round(info.rss / 2**20, 1),
                    "private_mb": round(info.private / 2**20, 1),
                    "threads": process.num_threads(),
                })
            except Exception:  # noqa: BLE001
                return
            stop.wait(args.sample)

    commands = 0
    events: collections.Counter = collections.Counter()
    try:
        proc.load(timeout=900)
        process = resolve_process()
        log(f"[attr] old engine measured pid={process.pid} "
            f"rss={process.memory_info().rss / 2**20:.1f} MB")
        thread = threading.Thread(target=sampler, daemon=True)
        thread.start()
        deadline = time.monotonic() + args.minutes * 60.0
        next_stats = time.monotonic() + 30
        seq = 0
        while time.monotonic() < deadline:
            audio, sr = rm.read_wav(ru_paths[seq % len(ru_paths)])
            proc.translate(rm.to_int16_bytes(audio), sr, seq)
            events["translate"] += 1
            audio, sr = rm.read_wav(es_paths[seq % len(es_paths)])
            peer = proc.peer(rm.to_int16_bytes(audio), sr, seq)
            events["peer"] += 1
            peer_text = (peer.get("peer_text") or {}).get("ru") or ""
            text = peer_text or es_texts[seq % len(es_texts)]
            proc.incoming_speak(text, seq)
            events["incoming_speak"] += 1
            commands += 3
            seq += 1
            if time.monotonic() >= next_stats:
                next_stats += 30
                try:
                    proc.send({"cmd": "stats"})
                    event = proc.collect(
                        lambda e: e.get("event") == "stats", 10, label="stats")
                    engine_stats.append({"t_s": round(
                        time.monotonic() - (deadline - args.minutes * 60.0),
                        1), **event[-1]})
                except Exception as exc:  # noqa: BLE001
                    log(f"[attr] stats probe failed: {exc}")
                proc._pending.clear()  # driver-side retention, not the engine
    finally:
        stop.set()
        time.sleep(0.2)
        proc.close()

    csv_path = os.path.join(OUT_ROOT, f"{tag}.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["t_s", "rss_mb",
                                                   "private_mb", "threads"],
                               extrasaction="ignore")
        writer.writeheader()
        writer.writerows(samples)
    rss = [s["rss_mb"] for s in samples]
    private = [s["private_mb"] for s in samples]
    summary = {
        "mode": "old", "tag": tag, "date": "2026-12-11",
        "branch": "fix/streaming-memory-attribution-2026-12-11",
        "base": "be76ef6", "args": vars(args), "csv": csv_path,
        "commands": commands, "events": dict(events),
        "samples": len(samples),
        "rss_mb": _stats(samples, "rss_mb"),
        "private_mb": _stats(samples, "private_mb"),
        "threads": {"first": samples[0]["threads"] if samples else None,
                    "last": samples[-1]["threads"] if samples else None},
        "engine_stats": engine_stats,
        "stderr_log": proc.log_path,
    }
    path = os.path.join(OUT_ROOT, f"{tag}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1, default=str)
    log(f"[attr] saved {path}")
    return summary


# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("new", "old"), default="new")
    parser.add_argument("--minutes", type=float, default=60.0,
                        help="measured minutes (new: whole measured run)")
    parser.add_argument("--warmup", type=float, default=180.0)
    parser.add_argument("--load", type=float, default=40.0,
                        help="minutes of sustained load before the drain")
    parser.add_argument("--drain", type=float, default=900.0,
                        help="seconds allowed for the queue drain")
    parser.add_argument("--sample", type=float, default=5.0)
    parser.add_argument("--cancel-every", type=float, default=360.0,
                        help="seconds between cancellation probes")
    parser.add_argument("--cancel-wait", type=float, default=90.0,
                        help="seconds to wait for a mid-generation target")
    parser.add_argument("--quiesce-timeout", type=float, default=180.0)
    parser.add_argument("--isolate",
                        choices=("none", "tts", "asr_mt", "asr", "mt"),
                        default="none",
                        help="memory attribution only: swap stages for "
                             "stand-ins to isolate a source")
    parser.add_argument("--tag", default="")
    args = parser.parse_args()

    os.makedirs(OUT_ROOT, exist_ok=True)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    result = run_old(args) if args.mode == "old" else NewRun(args).run()
    if args.mode == "old":
        print(json.dumps({key: result[key] for key in result
                          if key not in ("engine_stats",)},
                         ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
