"""Instrumented bounded soak: isolate the host-memory drift (2026-12-11).

Repeats the real-model workload of the 30-minute soak with:

* tracemalloc snapshots at the warm start, middle and end (Python
  allocations only - torch/numpy C++ mallocs are NOT traced);
* a gc object census by type at the same points, with shallow sizes and a
  one-level referrer summary for the fastest-growing types;
* per-request state probes of the four ``MemoryPcmBuffer`` instances
  (``_pushed``/``_played``/``_pending_rid``/``_floor``/``_ended``/
  ``_cancelled``/``_live``/``_retired``/``_entries``) to check the LRU bound;
* working set, private committed bytes, CUDA allocated/reserved, threads,
  queue depth and buffer pending, every 5 s;
* an optional working-set trim at the end (``--trim``) to separate resident
  pages from committed-but-reclaimable memory.

Two modes use the same corpus and the same real models:

* ``new`` - ``StreamingEngineCore`` with both sessions, in-process;
* ``old`` - the real ``tools/live_translate.py`` process over JSON-lines
  IPC (``old_engine.OldEngineProcess``), one direction at a time like the
  old control plane.

Run (engine venv):
    "%LOCALAPPDATA%\\Auraloom\\engine\\Scripts\\python.exe" ^
        experiments\\streaming_engine_soak_memory_2026-12-11\\soak_memory.py ^
        --mode new --minutes 12
    ... --mode old --minutes 10

Results go to ``B:\\Auraloom-Soak-Memory-2026-12-11`` (temp on B:, never
user data). Nothing here changes a product default.
"""

from __future__ import annotations

import argparse
import collections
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
    "AURALOOM_SOAK_OUT", r"B:\Auraloom-Soak-Memory-2026-12-11")
SR = rm.SR_TTS

SINKS = ("cable_out", "monitor_out", "playback_out", "incoming_out")
BUFFER_STATE = ("_pushed", "_played", "_pending_rid", "_floor", "_ended",
                "_cancelled", "_live", "_retired", "_entries")

# Types whose referrer lists are enormous (interned values); skip them.
_REFERRER_SKIP = {"builtins.int", "builtins.str", "builtins.NoneType",
                  "builtins.bool", "builtins.float", "builtins.bytes",
                  "builtins.tuple", "builtins.dict", "builtins.list"}


def log(message: str) -> None:
    print(message, flush=True)


def _make_memory_reader():
    """Cached ctypes reader - class creation per sample is a leak itself."""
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
            "working_set_mb": round(counters.WorkingSetSize / 2**20, 1),
            "private_mb": round(counters.PrivateUsage / 2**20, 1),
        }

    return read


_read_process_memory = _make_memory_reader() if os.name == "nt" else None


def memory() -> dict:
    data = (_read_process_memory() if _read_process_memory
            else {"working_set_mb": 0.0, "private_mb": 0.0})
    data.update(rm.vram_mb())
    try:
        import torch

        if torch.cuda.is_available():
            host = torch.cuda.host_memory_stats()
            data["host_allocated_mb"] = round(
                host.get("allocated_bytes.all.current", 0) / 2**20, 1)
            data["host_reserved_mb"] = round(
                host.get("reserved_bytes.all.current", 0) / 2**20, 1)
            data["host_segments"] = host.get("segment.all.current")
    except Exception:  # noqa: BLE001 - host stats are optional evidence
        pass
    return data


# ---------------------------------------------------------------------------
# gc census
# ---------------------------------------------------------------------------


def type_census() -> dict:
    """One pass over gc.get_objects(): count, shallow size, numpy bytes."""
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
        except Exception:  # noqa: BLE001 - a weird __sizeof__ never kills
            pass
        if isinstance(obj, np.ndarray):
            pcm_bytes[name] += int(obj.nbytes)
        if name not in samples:
            samples[name] = obj
    return {"counts": counts, "sizes": sizes, "numpy_bytes": pcm_bytes,
            "samples": samples}


def census_diff(before: dict, after: dict, limit: int = 25,
                released: bool = False) -> list[dict]:
    rows = []
    names = set(before["counts"]) | set(after["counts"])
    for name in names:
        delta = after["counts"].get(name, 0) - before["counts"].get(name, 0)
        wanted = delta < 0 if released else delta > 0
        if not wanted:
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
    rows.sort(key=lambda row: row["shallow_kb_delta"],
              reverse=not released)
    return rows[:limit]


def referrer_summary(obj) -> dict:
    """One level of gc.get_referrers, summarised by type (evidence only)."""
    try:
        refs = gc.get_referrers(obj)
    except Exception:  # noqa: BLE001
        return {}
    summary: collections.Counter = collections.Counter()
    for ref in refs[:50]:
        cls = type(ref)
        summary[f"{cls.__module__}.{cls.__qualname__}"] += 1
    return dict(summary.most_common(10))


# ---------------------------------------------------------------------------
# tracemalloc
# ---------------------------------------------------------------------------


def tm_snapshot():
    return tracemalloc.take_snapshot() if tracemalloc.is_tracing() else None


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
# Samples
# ---------------------------------------------------------------------------


def buffer_probe(engine) -> dict:
    probe = {}
    for sink in SINKS:
        try:
            buf = engine.playback.buffer(sink)
        except Exception:  # noqa: BLE001
            continue
        entry = {}
        for name in BUFFER_STATE:
            value = getattr(buf, name, None)
            entry[name] = len(value) if value is not None else None
        probe[sink] = entry
    return probe


def engine_probe(engine) -> dict:
    return {
        "buffers": buffer_probe(engine),
        "queue": {d.value: engine.sessions[d].queue_depth
                  for d in engine.sessions},
        "stats": {d.value: engine.sessions[d].stats.as_dict()
                  for d in engine.sessions},
        "cancel_live": {d.value: engine.sessions[d].cancellation.live()
                        for d in engine.sessions},
        "metrics": engine.metrics.snapshot()["finished"],
        "pending_ms": {sink: round(engine.playback.buffer(sink).pending_ms(),
                                  1) for sink in SINKS},
        "tracked_requests": {
            sink: engine.playback.buffer(sink).snapshot()["tracked_requests"]
            for sink in SINKS},
        "underruns": {sink: engine.playback.buffer(sink).underruns()
                      for sink in SINKS},
    }


def slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom


def window_medians(samples: list[dict], key: str, window_s: int = 300) -> list:
    if not samples:
        return []
    rows = []
    start = 0.0
    end = samples[-1]["t_s"]
    while start <= end:
        values = [s[key] for s in samples
                  if start <= s["t_s"] < start + window_s and key in s]
        if values:
            values.sort()
            rows.append({"window": f"{int(start)}-{int(start + window_s)}s",
                         "n": len(values),
                         "median": round(values[len(values) // 2], 1),
                         "min": round(values[0], 1),
                         "max": round(values[-1], 1)})
        start += window_s
    return rows


# ---------------------------------------------------------------------------
# Pump (same as soak_real.py)
# ---------------------------------------------------------------------------


class Pump(threading.Thread):
    def __init__(self, engine, sample_rate: int, block: int = 1024) -> None:
        super().__init__(daemon=True, name="soak-memory-pump")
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
# New engine
# ---------------------------------------------------------------------------


class FakeAsr:
    """Numpy-only ASR stand-in for the prototype-isolation run."""

    def transcribe(self, pcm, sample_rate, language, partial, token):
        from auraloom_stream.core.adapters import AsrResult

        token.raise_if_cancelled()
        return AsrResult(text="hola mundo", lang=language or "es",
                         duration_ms=1)


class FakeMt:
    def translate(self, text, src, dst, context, token):
        token.raise_if_cancelled()
        return text


class FakeTts:
    """Four 2400-frame chunks per request: 0.4 s of playback at 24 kHz."""

    def stream(self, text, lang, params, token):
        from auraloom_stream.core.types import AudioChunk

        for index in range(4):
            if token.is_set():
                return
            yield AudioChunk(pcm=np.full(2400, 0.05, dtype=np.float32),
                             sample_rate=SR, seq=index,
                             final=index == 3)


def run_new(args: argparse.Namespace) -> dict:
    from auraloom_stream.core.runtime import (EngineConfig,
                                              StreamingEngineCore)
    from auraloom_stream.core.session import Direction

    models = None
    if args.mode == "fake":
        from auraloom_stream.core.adapters import AdapterSet

        adapters = AdapterSet(asr=FakeAsr(), mt=FakeMt(), tts=FakeTts())
        fake_audio = np.full(4800, 0.1, dtype=np.float32)
        ru_items = es_items = None
    else:
        models = rm.RealModels(log=log)
        adapters = rm.make_adapters(models)
        fake_audio = None
    engine = StreamingEngineCore(
        adapters, EngineConfig(sample_rate=SR, queue_capacity=32))
    if models is not None:
        ru_items = corpus.ru_items(models)
        es_items = corpus.es_items()
    engine.start()
    pump = Pump(engine, SR)
    pump.start()

    started = time.monotonic()
    warm_deadline = started + args.warmup
    deadline = warm_deadline + args.minutes * 60.0
    index = 0
    accepted = rejected = 0

    def submit_one() -> bool:
        nonlocal index
        direction = (Direction.OUTGOING if index % 2 == 0
                     else Direction.INCOMING)
        if fake_audio is not None:
            ok = engine.submit(direction, fake_audio, SR) is not None
        else:
            pool = ru_items if direction is Direction.OUTGOING else es_items
            item = pool[index % len(pool)]
            audio, sr = rm.read_wav(item["path"])
            ok = engine.submit(direction, audio, sr) is not None
        index += 1
        return ok

    try:
        while time.monotonic() < warm_deadline:
            if submit_one():
                accepted += 1
            else:
                rejected += 1
                time.sleep(0.05)
        log(f"[mem] warm-up done: submitted={index} accepted={accepted} "
            f"rejected={rejected}")

        # ---- measurement start ----
        gc.collect()
        mem0 = memory()
        if not args.no_tracemalloc:
            tracemalloc.start(15)
        snap_a = tm_snapshot()
        census_a = type_census() if not args.no_census else None
        samples: list[dict] = []
        census_mid = None
        snap_mid = None
        last_probe = time.monotonic()
        last_sample = time.monotonic()
        measured_start = time.monotonic()
        while time.monotonic() < deadline:
            if submit_one():
                accepted += 1
            else:
                rejected += 1
                time.sleep(0.05)
            now = time.monotonic()
            if now - last_probe >= 300:
                last_probe = now
                session = engine.sessions[Direction.INCOMING]
                before = session.stats.processed
                discarded = engine.cancel(Direction.INCOMING)
                wait_until = time.monotonic() + 120
                while time.monotonic() < wait_until:
                    if (session.active_requests == 0
                            and session.queue_depth == 0):
                        break
                    time.sleep(0.05)
                log(f"[mem] cancel probe: discarded={discarded} "
                    f"processed {before}->{session.stats.processed}")
                session.reset()
            if now - last_sample >= 5.0:
                last_sample = now
                sample = {"t_s": round(now - measured_start, 1),
                          "segments": index, **memory(),
                          "threads": threading.active_count()}
                if tracemalloc.is_tracing():
                    current, peak = tracemalloc.get_traced_memory()
                    sample["traced_mb"] = round(current / 2**20, 2)
                    sample["traced_peak_mb"] = round(peak / 2**20, 2)
                    sample["tracemalloc_mb"] = round(
                        tracemalloc.get_tracemalloc_memory() / 2**20, 2)
                sample.update(engine_probe(engine))
                samples.append(sample)
            if (not args.no_census and census_mid is None
                    and now - measured_start > args.minutes * 30):
                gc.collect()
                snap_mid = tm_snapshot()
                census_mid = type_census()

        # ---- drain (same as the 30-minute soak) ----
        underruns_at_measure_end = {
            sink: engine.playback.buffer(sink).underruns() for sink in SINKS}
        drain_deadline = time.monotonic() + 180
        while time.monotonic() < drain_deadline:
            if all(s.queue_depth == 0 and s.active_requests == 0
                   for s in engine.sessions.values()):
                break
            time.sleep(0.1)
        while any(engine.playback.buffer(sink).pending_ms() > 0
                  for sink in SINKS):
            if time.monotonic() > drain_deadline:
                break
            time.sleep(0.1)
        underruns_at_drain_end = {
            sink: engine.playback.buffer(sink).underruns() for sink in SINKS}

        # ---- retained-object snapshot before teardown ----
        gc.collect()
        mem_end = memory()
        snap_b = tm_snapshot()
        census_b = type_census() if not args.no_census else None
        probe_end = engine_probe(engine)
        snapshot_end = engine.snapshot()
    finally:
        pump.stop_event.set()
        pump.join(3)
        stuck = engine.stop()
        if models is not None:
            models.close()

    gc.collect()
    census_c = type_census() if not args.no_census else None
    mem_after_stop = memory()
    trim = {}
    if args.trim:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.SetProcessWorkingSetSize.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        handle = kernel32.GetCurrentProcess()
        before_trim = memory()
        kernel32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1).value,
                                         ctypes.c_size_t(-1).value)
        time.sleep(5)
        after_trim = memory()
        trim = {"before": before_trim, "after": after_trim}

    working = [s["working_set_mb"] for s in samples]
    private = [s["private_mb"] for s in samples]
    half = len(samples) // 2
    result = {
        "mode": args.mode, "date": "2026-12-11",
        "minutes": args.minutes, "warmup_s": args.warmup,
        "submitted": index, "accepted": accepted, "rejected": rejected,
        "tracemalloc": not args.no_tracemalloc,
        "samples": len(samples),
        "memory_start": mem0, "memory_end": mem_end,
        "memory_after_stop": mem_after_stop,
        "working_set_mb": {
            "first": working[0] if working else None,
            "last": working[-1] if working else None,
            "min": min(working) if working else None,
            "max": max(working) if working else None,
            "span": round(max(working) - min(working), 1) if working else None,
            "slope_mb_per_sample": round(slope(working), 5),
            "slope_second_half": round(slope(working[half:]), 5),
            "windows": window_medians(samples, "working_set_mb"),
        },
        "private_mb": {
            "first": private[0] if private else None,
            "last": private[-1] if private else None,
            "span": round(max(private) - min(private), 1) if private else None,
            "slope_mb_per_sample": round(slope(private), 5),
            "slope_second_half": round(slope(private[half:]), 5),
            "windows": window_medians(samples, "private_mb"),
        },
        "vram_mb": {
            "reserved_first": samples[0].get("reserved_mb") if samples else None,
            "reserved_last": samples[-1].get("reserved_mb") if samples else None,
            "allocated_first": (samples[0].get("allocated_mb")
                                if samples else None),
            "allocated_last": (samples[-1].get("allocated_mb")
                               if samples else None),
            "reserved_windows": window_medians(samples, "reserved_mb"),
        },
        "threads": {"first": samples[0]["threads"] if samples else None,
                    "last": samples[-1]["threads"] if samples else None},
        "tracemalloc_mb": {
            "first": samples[0].get("tracemalloc_mb") if samples else None,
            "last": samples[-1].get("tracemalloc_mb") if samples else None,
            "traced_first": samples[0].get("traced_mb") if samples else None,
            "traced_last": samples[-1].get("traced_mb") if samples else None,
        },
        "buffer_state_end": probe_end["buffers"],
        "tracked_requests_end": probe_end["tracked_requests"],
        "pending_ms_end": probe_end["pending_ms"],
        "underruns_end": probe_end["underruns"],
        "underruns_at_measure_end": underruns_at_measure_end,
        "underruns_drain_added": {
            sink: (underruns_at_drain_end[sink]
                   - underruns_at_measure_end[sink]) for sink in SINKS},
        "queue_end": probe_end["queue"],
        "stats": probe_end["stats"],
        "engine_snapshot_end": {
            "ids": snapshot_end["ids"],
            "errors": snapshot_end["errors"],
        },
        "stuck_threads": stuck,
        "trim": trim,
        "tracemalloc_top": tm_diff(snap_a, snap_b),
        "tracemalloc_mid": tm_diff(snap_a, snap_mid, limit=15),
        "tracemalloc_by_file": tm_by_file(snap_a, snap_b),
        "census_growth": (census_diff(census_a, census_b)
                          if census_a and census_b else []),
        "census_growth_mid": (census_diff(census_a, census_mid, limit=15)
                              if census_a and census_mid else []),
        "census_after_stop": (census_diff(census_b, census_c, limit=15,
                                          released=True)
                              if census_b and census_c else []),
        "referrers": {},
    }
    if census_a and census_b and not args.no_census:
        for row in result["census_growth"][:6]:
            name = row["type"]
            if name in _REFERRER_SKIP:
                continue
            obj = census_b["samples"].get(name)
            if obj is not None:
                result["referrers"][name] = referrer_summary(obj)
    result["samples_raw"] = samples
    return result


# ---------------------------------------------------------------------------
# Old engine (real process, process-level memory only)
# ---------------------------------------------------------------------------


def _resolve_real_process(proc):
    """The venv python.exe is a launcher: measure the interpreter child."""
    import psutil

    root = psutil.Process(proc.proc.pid)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        children = root.children(recursive=True)
        if children:
            return max(children, key=lambda c: c.memory_info().rss)
        time.sleep(0.5)
    return root


def run_old(args: argparse.Namespace) -> dict:
    import psutil

    from old_engine import OldEngineProcess

    log_dir = os.path.join(OUT_ROOT, "logs")
    ru_paths = [os.path.join(rm.WORK_DIR, "ru_sources",
                            f"{entry['id']}.wav")
                for entry in corpus.RU_ITEMS]
    es_items = corpus.es_items()
    es_paths = [item["path"] for item in es_items]
    es_texts = [item["text"] for item in es_items]
    for path in ru_paths:
        if not os.path.isfile(path):
            raise SystemExit(f"missing cached RU source: {path}")

    proc = OldEngineProcess(rm.REFERENCE, log_dir=log_dir, tag="old")
    samples: list[dict] = []
    stop = threading.Event()

    def sampler() -> None:
        started = time.monotonic()
        while not stop.is_set():
            try:
                info = ps.memory_info()
                samples.append({
                    "t_s": round(time.monotonic() - started, 1),
                    "rss_mb": round(info.rss / 2**20, 1),
                    "private_mb": round(info.private / 2**20, 1),
                    "threads": ps.num_threads(),
                })
            except Exception:  # noqa: BLE001
                return
            stop.wait(5)

    commands = 0
    events = collections.Counter()
    started = time.monotonic()
    try:
        proc.load(timeout=900)
        ps = _resolve_real_process(proc)
        log(f"[mem] old engine measured pid={ps.pid} "
            f"rss={ps.memory_info().rss / 2**20:.1f} MB")
        thread = threading.Thread(target=sampler, daemon=True)
        thread.start()
        deadline = time.monotonic() + args.minutes * 60.0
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
    finally:
        stop.set()
        time.sleep(0.2)
        proc.close()

    rss = [s["rss_mb"] for s in samples]
    private = [s["private_mb"] for s in samples]
    half = len(samples) // 2
    return {
        "mode": "old", "date": "2026-12-11", "minutes": args.minutes,
        "commands": commands, "events": dict(events),
        "samples": len(samples),
        "rss_mb": {"first": rss[0] if rss else None,
                   "last": rss[-1] if rss else None,
                   "span": round(max(rss) - min(rss), 1) if rss else None,
                   "slope_mb_per_sample": round(slope(rss), 5),
                   "slope_second_half": round(slope(rss[half:]), 5),
                   "windows": window_medians(samples, "rss_mb")},
        "private_mb": {"first": private[0] if private else None,
                       "last": private[-1] if private else None,
                       "span": (round(max(private) - min(private), 1)
                                if private else None),
                       "slope_mb_per_sample": round(slope(private), 5),
                       "slope_second_half": round(slope(private[half:]), 5),
                       "windows": window_medians(samples, "private_mb")},
        "threads": {"first": samples[0]["threads"] if samples else None,
                    "last": samples[-1]["threads"] if samples else None},
        "samples_raw": samples,
    }


# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("new", "fake", "old"),
                        default="new")
    parser.add_argument("--minutes", type=float, default=12.0)
    parser.add_argument("--warmup", type=float, default=60.0)
    parser.add_argument("--no-tracemalloc", action="store_true")
    parser.add_argument("--no-census", action="store_true")
    parser.add_argument("--trim", action="store_true")
    args = parser.parse_args()

    os.makedirs(OUT_ROOT, exist_ok=True)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    result = run_old(args) if args.mode == "old" else run_new(args)
    path = os.path.join(OUT_ROOT, f"soak_{args.mode}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, default=str)
    summary = {key: result[key] for key in result
               if key not in ("samples_raw", "tracemalloc_top",
                              "census_growth", "engine_snapshot_end")}
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    print(f"saved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
