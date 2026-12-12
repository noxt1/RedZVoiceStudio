"""Real smoke checks of a Streaming Engine artifact (zip or directory).

Run by the Component Lifecycle health checks in a subprocess, so importing a
candidate never contaminates the running product process:

    python tools/streaming_engine_smoke.py --artifact <zip|dir> --json

It imports the *candidate* artifact, exercises the provider lifecycle and a
full two-session run with fake adapters, and prints one JSON object as the
last line. No model, GPU or audio device is used.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile


def _prepare(artifact: str) -> dict:
    artifact = os.path.abspath(artifact)
    if not os.path.exists(artifact):
        raise FileNotFoundError(artifact)
    # Fresh import state: the candidate must prove itself, not reuse the
    # modules of the running product.
    for name in [n for n in sys.modules
                 if n == "auraloom_stream" or n.startswith("auraloom_stream.")]:
        del sys.modules[name]
    if os.path.isdir(artifact) and os.path.isfile(
            os.path.join(artifact, "__init__.py")):
        # The artifact IS the package directory: its parent is the import root.
        sys.path.insert(0, os.path.dirname(artifact))
    else:
        sys.path.insert(0, artifact)
    return {"artifact": os.path.basename(artifact),
            "artifact_kind": ("zip" if os.path.isfile(artifact)
                              else "directory")}


def _checks() -> dict:
    import numpy as np

    from auraloom_stream.core.adapters import AdapterSet, AsrResult
    from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
    from auraloom_stream.core.session import Direction
    from auraloom_stream.core.types import AudioChunk
    from auraloom_stream.providers import (
        ProviderCapabilities, ProviderRegistry, ProviderSpec, ProviderState)
    from auraloom_stream.switching import EngineSwitcher

    checks: dict = {}

    class _Runtime:
        def __init__(self, warm=True):
            self.warm = warm

        def load(self, device=None):
            pass

        def warmup(self, lang):
            return self.warm

        def health(self):
            return "PASS", "candidate"

        def unload(self):
            pass

    registry = ProviderRegistry()
    registry.register(ProviderSpec(
        "tts.candidate", "tts",
        capabilities=ProviderCapabilities(tts_modes=("full", "prefix"),
                                          native_streaming=True)), factory=_Runtime)
    registry.check_compatibility("tts.candidate", stage="tts")
    registry.load("tts", "tts.candidate")
    checks["warmup"] = registry.warmup("tts", "tts.candidate")
    registry.activate("tts", "tts.candidate")
    checks["active"] = registry.active("tts") == "tts.candidate"
    switcher = EngineSwitcher(registry)
    switcher.select("tts", "tts.candidate")
    switched = switcher.switch("tts", available_vram_mb=16384)
    checks["hot_swap"] = bool(switched.ok)

    class _Asr:
        def transcribe(self, pcm, sr, language, partial, token):
            token.raise_if_cancelled()
            return AsrResult(text="hola", lang="es")

    class _Mt:
        def translate(self, text, src, dst, context, token):
            token.raise_if_cancelled()
            return "привет"

    class _Tts:
        def stream(self, text, lang, params, token):
            token.raise_if_cancelled()
            for index in range(3):
                yield AudioChunk(pcm=np.full(240, 0.05, dtype=np.float32),
                                 sample_rate=24000, seq=index,
                                 final=index == 2)

    chunks: list = []
    done: list = []

    def _consume(direction, request_id, chunk, token):
        chunks.append((direction.value, int(chunk.frames)))
        return True

    def _observe(direction, request_id, outcome, reason):
        done.append((direction.value, outcome))

    core = StreamingEngineCore(
        AdapterSet(asr=_Asr(), mt=_Mt(), tts=_Tts()), EngineConfig(),
        chunk_consumer=_consume, request_observer=_observe)
    core.start()
    try:
        core.submit(Direction.OUTGOING,
                    np.full(4800, 0.1, dtype=np.float32), 48000, op_id="out-1")
        core.submit_text(Direction.INCOMING, "привет", op_id="in-1")
        outgoing_ok = core.process_one(Direction.OUTGOING, timeout=2.0)
        incoming_ok = core.process_one(Direction.INCOMING, timeout=2.0)
        checks["outgoing_ok"] = bool(outgoing_ok)
        checks["incoming_ok"] = bool(incoming_ok)
        checks["chunks"] = len(chunks)
        checks["privacy_violations"] = core.metrics.snapshot()["privacy_violations"]
        checks["routing_ok"] = all(
            rid.startswith("out-") for rid in core.cable_request_ids())
        checks["sessions"] = sorted(core.snapshot()["sessions"])
    finally:
        stuck = core.stop(2.0)
    checks["stuck_threads"] = stuck
    return checks


def run(artifact: str) -> dict:
    info = _prepare(artifact)
    result = {"ok": False, "checks": {}, "module_version": "", "build": ""}
    try:
        import auraloom_stream
        from auraloom_stream import manifest as stream_manifest
        try:
            from auraloom_stream import _build_info
            result["build"] = str(getattr(_build_info, "BUILD", ""))
        except Exception:  # noqa: BLE001 - base artifact has no marker
            result["build"] = ""
        result["module_version"] = stream_manifest.COMPONENT_VERSION
        checks = _checks()
        result["checks"] = checks
        result["ok"] = bool(
            checks.get("warmup") and checks.get("active")
            and checks.get("hot_swap") and checks.get("outgoing_ok")
            and checks.get("incoming_ok") and checks.get("chunks")
            and checks.get("privacy_violations") == 0 and checks.get("routing_ok")
            and not checks.get("stuck_threads"))
    except Exception as exc:  # noqa: BLE001 - a candidate failure is data
        result["error"] = f"{type(exc).__name__}: {exc}"
    result.update(info)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = run(args.artifact)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    print(json.dumps(data, ensure_ascii=False))
    return 0 if data.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
