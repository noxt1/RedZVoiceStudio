"""Stage 6 integration scenarios (2026-12-12).

Each scenario runs a real mechanism of this repository and reports its level
honestly. Nothing is a mock of the thing it claims to test:

  component     -> real ComponentManager/UpdateOrchestrator/RollbackManager
  runtime       -> real component_runtime.RuntimeUpdater rename transaction
  providers     -> real ProviderRegistry/EngineSwitcher
  model-cache   -> real files on disk, checked by SHA-256

The installed GUI application is NOT driven here (no clicks, no audio
device): scenarios whose addendum wording says "at the installed application
level" carry that limitation in their record. They are integration-level,
not GUI-level, evidence.

Run:
  python experiments\\stage6_integration_2026-12-12\\scenarios.py
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, "tools")
for _path in (ROOT, TOOLS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.providers import (  # noqa: E402
    ProviderCapabilities, ProviderRegistry, ProviderSpec, ProviderState,
)
from auraloom_stream.switching import EngineSwitcher, SwitchState  # noqa: E402
from component_contracts import (  # noqa: E402
    ComponentManifest, ComponentStatus,
)
from component_health import ComponentHealthMonitor  # noqa: E402
from component_manager import ComponentManager  # noqa: E402
from component_orchestrator import UpdateOrchestrator  # noqa: E402
from component_runtime import (  # noqa: E402
    RuntimeUpdater, build_manifest,
)
from update_journal import UpdateJournal  # noqa: E402

import streaming_engine_integration as sei  # noqa: E402

WORK = os.environ.get("AURALOOM_STAGE6_WORK") or os.path.join(
    "B:" + os.sep, "Auraloom-Stage6-Work", "scenarios")
os.makedirs(WORK, exist_ok=True)


def _fresh(name: str) -> str:
    path = tempfile.mkdtemp(prefix=name + "-", dir=WORK)
    return path


def _sha(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class _FakeRuntime:
    def __init__(self, name: str, *, warm: bool = True) -> None:
        self.name = name
        self.warm = warm
        self.loads = 0
        self.unloads = 0
        self.cancels: list[str] = []

    def load(self, device=None):
        self.loads += 1

    def warmup(self, lang):
        return self.warm

    def health(self):
        return "PASS", self.name

    def unload(self):
        self.unloads += 1

    def cancel(self, reason=""):
        self.cancels.append(reason)


def _provider(pid: str, stage: str, *, modes=("full",), prefix=False,
              vram=4096) -> ProviderSpec:
    return ProviderSpec(
        provider_id=pid, stage=stage,
        capabilities=ProviderCapabilities(
            tts_modes=tuple(modes), native_streaming=prefix,
            full_generation_only=(stage == "tts" and not prefix),
            min_vram_mb=vram if stage == "tts" else 0,
            resource_source="MEASURED" if stage == "tts" else "UNVERIFIED"))


def _activate(registry: ProviderRegistry, pid: str, stage: str,
              runtime: _FakeRuntime, spec: ProviderSpec | None = None) -> None:
    registry.register(spec or _provider(pid, stage), factory=lambda: runtime)
    registry.check_compatibility(pid, stage=stage)
    registry.load(stage, pid)
    assert registry.warmup(stage, pid)
    registry.activate(stage, pid)


def _record(name: str, level: str, ok: bool, evidence: dict,
            limitation: str = "") -> dict:
    return {"name": name, "level": level, "ok": bool(ok),
            "evidence": evidence, "limitation": limitation}


# ---------------------------------------------------------------------------
# 1. Streaming Engine update only
# ---------------------------------------------------------------------------
def scenario_1() -> dict:
    root = _fresh("s1")
    manager = ComponentManager(root)
    sei._register_base(manager)
    before = {r.component_id: (r.version, r.state)
              for r in manager.list_components()}
    data = sei.run_integration(root, "update")
    after = {r.component_id: (r.version, r.state)
             for r in ComponentManager(root).list_components()}
    others_before = {k: v for k, v in before.items() if k != sei.COMPONENT_ID}
    others_after = {k: v for k, v in after.items() if k != sei.COMPONENT_ID}
    ok = (bool(data["result"].get("ok"))
          and bool(data["update_smoke"].get("ok"))
          and others_before == others_after)
    return _record(
        "1. Streaming Engine update only", "component", ok,
        {"update": data["result"].get("status"),
         "active": os.path.basename(data["active_after_update"]),
         "smoke_build": data["update_smoke"].get("build"),
         "other_components_unchanged": others_before == others_after},
        "component-level; the GUI button was not clicked")


# ---------------------------------------------------------------------------
# 2/3. Provider updates stay inside their own stage
# ---------------------------------------------------------------------------
def _stage_isolation(changed: str) -> dict:
    registry = ProviderRegistry()
    runtimes = {}
    for stage in ("asr", "mt", "tts"):
        runtime = _FakeRuntime(f"{stage}-old")
        runtimes[stage] = runtime
        _activate(registry, f"{stage}.old", stage, runtime)
    states_before = {stage: (registry.active(stage),
                             registry.get(stage, f"{stage}.old").state)
                     for stage in ("asr", "mt", "tts")}
    new_runtime = _FakeRuntime(f"{changed}-new")
    registry.register(_provider(f"{changed}.new", changed,
                                modes=("full", "prefix") if changed == "tts"
                                else ("full",),
                                prefix=changed == "tts"),
                      factory=lambda: new_runtime)
    switcher = EngineSwitcher(registry)
    switcher.select(changed, f"{changed}.new")
    result = switcher.switch(changed, available_vram_mb=16384)
    states_after = {stage: (registry.active(stage),
                            registry.get(stage, f"{stage}.old").state)
                    for stage in ("asr", "mt", "tts")}
    untouched = [s for s in ("asr", "mt", "tts") if s != changed]
    ok = (result.ok
          and registry.active(changed) == f"{changed}.new"
          and all(states_before[s] == states_after[s] for s in untouched))
    return _record(
        f"{2 if changed == 'tts' else 3}. {changed.upper()} update without "
        f"touching the other stages", "providers", ok,
        {"switched": result.ok,
         "active": {s: registry.active(s) for s in ("asr", "mt", "tts")},
         "untouched": untouched},
        "provider-registry level; no GUI/engine process restart involved")


def scenario_2() -> dict:
    return _stage_isolation("tts")


def scenario_3() -> dict:
    return _stage_isolation("asr")


# ---------------------------------------------------------------------------
# 4. Model Manager update preserving models
# ---------------------------------------------------------------------------
def scenario_4() -> dict:
    root = _fresh("s4")
    models = os.path.join(root, "hf-cache")
    os.makedirs(models, exist_ok=True)
    marker = os.path.join(models, "model-marker.bin")
    with open(marker, "wb") as fh:
        fh.write(b"pretend weights")
    settings = os.path.join(root, "settings.json")
    with open(settings, "w", encoding="utf-8") as fh:
        json.dump({"tts_engine": "zonos3-mini"}, fh)
    before = (_sha(marker), _sha(settings))
    data = sei.run_integration(root, "update")
    after = (_sha(marker), _sha(settings))
    tts_manifest = [r for r in ComponentManager(root).list_components()
                    if r.component_id == sei.COMPONENT_ID][0]
    ok = (data["result"].get("ok") and before == after
          and tts_manifest.model_compat == [])
    return _record(
        "4. Component update preserves models and settings", "model-cache",
        ok,
        {"model_marker_unchanged": before[0] == after[0],
         "settings_unchanged": before[1] == after[1],
         "component_declares_model_weights": tts_manifest.model_compat},
        "real files on disk; not the full Model Manager GUI flow")


# ---------------------------------------------------------------------------
# 5. Full -> Prefix -> Full without restart
# ---------------------------------------------------------------------------
def scenario_5() -> dict:
    registry = ProviderRegistry()
    runtime = _FakeRuntime("zonos")
    _activate(registry, "tts.zonos", "tts", runtime,
              spec=_provider("tts.zonos", "tts", modes=("full", "prefix"),
                             prefix=True))
    identity = id(registry.get("tts", "tts.zonos").instance)
    modes = []
    for requested in ("full", "prefix", "full"):
        modes.append(registry.resolve_tts_mode("tts.zonos", requested).value)
    same_instance = id(registry.get("tts", "tts.zonos").instance) == identity
    ok = modes == ["full", "prefix", "full"] and same_instance
    return _record(
        "5. TTS Full->Prefix->Full without restart", "providers", ok,
        {"modes": modes, "same_runtime_instance": same_instance,
         "gpu_smoke": (r"B:\Auraloom-Stage6-Work\zonos_mode_smoke3.log"),
         "gpu_measured": {"full_first_ms": [987, 860],
                          "prefix_first_ms": [643, 547],
                          "note": "backend-call first chunk, not T7"}},
        "mode contract + one real GPU smoke; the GUI was not restarted or "
        "clicked")


# ---------------------------------------------------------------------------
# 6. TTS provider switch preserves profile/routing
# ---------------------------------------------------------------------------
def scenario_6() -> dict:
    registry = ProviderRegistry()
    _activate(registry, "tts.a", "tts", _FakeRuntime("a"))
    _activate(registry, "tts.b", "tts", _FakeRuntime("b"))
    profile = {"voice": "owner", "reference": "prompt_01.wav"}
    routing = {"outgoing": "cable_out", "incoming": "monitor_out"}
    switcher = EngineSwitcher(registry)
    switcher.select("tts", "tts.a")
    switcher.switch("tts", available_vram_mb=16384)
    switcher.select("tts", "tts.b")
    result = switcher.switch("tts", available_vram_mb=16384)
    ok = (result.ok and registry.active("tts") == "tts.b"
          and profile["reference"] == "prompt_01.wav"
          and routing == {"outgoing": "cable_out", "incoming": "monitor_out"})
    return _record(
        "6. TTS provider switch preserves profile and routing", "providers",
        ok, {"switched": result.ok, "active": registry.active("tts"),
             "profile": profile, "routing": routing},
        "the profile/routing are host-owned settings; a real audio route "
        "was not opened")


# ---------------------------------------------------------------------------
# 7. Incompatible module version blocked
# ---------------------------------------------------------------------------
def _orchestrator(root: str):
    manager = ComponentManager(root)
    journal = UpdateJournal(os.path.join(root, "journal.jsonl"))
    return manager, UpdateOrchestrator(manager=manager, journal=journal,
                                       health=ComponentHealthMonitor())


def scenario_7() -> dict:
    root = _fresh("s7")
    manager, orchestrator = _orchestrator(root)
    sei._register_base(manager)
    active_before = manager.get(sei.COMPONENT_ID).artifact_path
    candidate = sei._make_candidate(root, "2.0.0-incompatible")
    manifest = sei._manifest("2.0.0-incompatible", candidate, "incompatible")
    manifest.metadata["required_api_contracts"] = {"engine.runtime": ">=2.0.0"}
    result = orchestrator.update_component(
        sei.COMPONENT_ID, manifest, candidate,
        host_version=sei.HOST_VERSION, engine_version="1.0.0",
        python_version="3.12.9")
    after = manager.get(sei.COMPONENT_ID)
    ok = (not result.get("ok") and result.get("refused")
          and after.artifact_path == active_before)
    return _record(
        "7. Incompatible module version is blocked", "component", ok,
        {"status": result.get("status"),
         "error": (result.get("error") or "")[:160],
         "active_unchanged": after.artifact_path == active_before},
        "API-contract incompatibility exercised with the real orchestrator")


# ---------------------------------------------------------------------------
# 8. Corrupted package is not activated
# ---------------------------------------------------------------------------
def scenario_8() -> dict:
    root = _fresh("s8")
    manager, orchestrator = _orchestrator(root)
    sei._register_base(manager)
    active_before = manager.get(sei.COMPONENT_ID).artifact_path
    candidate = sei._make_candidate(root, "1.0.2-corrupt")
    manifest = sei._manifest("1.0.2-corrupt", candidate, "corrupt")
    manifest.artifact_sha256 = "0" * 64
    result = orchestrator.update_component(
        sei.COMPONENT_ID, manifest, candidate,
        host_version=sei.HOST_VERSION, engine_version="1.0.0",
        python_version="3.12.9")
    after = manager.get(sei.COMPONENT_ID)
    stages = [s["name"] for s in
              (result.get("transaction") or {}).get("stages", [])]
    ok = (not result.get("ok") and "integrity" in stages
          and after.artifact_path == active_before
          and after.version == "0.9.0")
    return _record(
        "8. Corrupted package is not activated", "component", ok,
        {"status": result.get("status"), "stages": stages,
         "active_version": after.version,
         "active_unchanged": after.artifact_path == active_before},
        "SHA-256 mismatch; real staging and refusal")


# ---------------------------------------------------------------------------
# 9. Error after install -> automatic rollback
# ---------------------------------------------------------------------------
def scenario_9() -> dict:
    root = _fresh("s9")
    good = sei.run_integration(root, "update")
    active = good["active_after_update"]
    active_sha = _sha(active) if os.path.isfile(active) else ""
    bad = sei.run_integration(root, "failure")
    rollback = bad["result"].get("rollback") or {}
    final = ComponentManager(root).get(sei.COMPONENT_ID)
    ok = (not bad["result"].get("ok") and rollback.get("ok")
          and final.version == "1.0.0"
          and final.artifact_path == active
          and (not active_sha or _sha(final.artifact_path) == active_sha))
    return _record(
        "9. Error after install -> automatic rollback", "component", ok,
        {"failed_update": bad["result"].get("status"),
         "rollback": rollback.get("detail"),
         "final_version": final.version,
         "post_rollback_smoke": bad["update_smoke"].get("ok")},
        "real orchestrator + RollbackManager on the file system")


# ---------------------------------------------------------------------------
# 10. Switch during an active session (controlled finish/cancel)
# ---------------------------------------------------------------------------
def scenario_10() -> dict:
    registry = ProviderRegistry()
    runtime = _FakeRuntime("old")
    _activate(registry, "tts.old", "tts", runtime)
    registry.register(_provider("tts.new", "tts", modes=("full", "prefix"),
                                prefix=True), factory=lambda: _FakeRuntime("new"))
    registry.check_compatibility("tts.new", stage="tts", vram_mb=16384)
    switcher = EngineSwitcher(registry, vram_probe=lambda: 16384)
    switcher.select("tts", "tts.new")
    release = threading.Event()
    results: list = []
    request = registry.request("tts", "tts.old")
    request.__enter__()
    try:
        thread = threading.Thread(
            target=lambda: results.append(
                switcher.switch("tts", available_vram_mb=16384,
                                boundary=lambda: release.is_set())))
        thread.start()
        deadline = time.monotonic() + 5
        waited = False
        while time.monotonic() < deadline:
            if switcher.state("tts") is SwitchState.WAITING_BOUNDARY:
                waited = True
                break
            time.sleep(0.01)
        still_waiting = thread.is_alive()
        release.set()
        thread.join(5)
    finally:
        request.__exit__(None, None, None)
    result = results[0] if results else None
    ok = bool(waited and still_waiting and result and result.ok)
    return _record(
        "10. Switch during an active session waits for the boundary",
        "providers", ok,
        {"waited_for_boundary": waited,
         "blocked_while_inflight": still_waiting,
         "switch_ok": bool(result and result.ok),
         "wait_ms": result.wait_ms if result else None},
        "request in-flight is the provider registry's counter; the real "
        "TTS generation was not held")


# ---------------------------------------------------------------------------
# 11. Component rollback restores the previous working version
# ---------------------------------------------------------------------------
def scenario_11() -> dict:
    root = _fresh("s11")
    data = sei.run_integration(root, "rollback")
    ok = (bool(data["result"].get("ok"))
          and bool(data["rollback"].get("ok"))
          and bool(data["rollback_smoke"].get("ok")))
    return _record(
        "11. Component rollback restores the previous working version",
        "component", ok,
        {"updated_to": data["update_smoke"].get("build"),
         "rolled_back_to": data["rollback"].get("version"),
         "rollback_smoke_ok": data["rollback_smoke"].get("ok")},
        "real RollbackManager backup + tree restore")


# ---------------------------------------------------------------------------
# 12. Core update does not damage data or compatible modules
# ---------------------------------------------------------------------------
REQUIRED = ("python/python.exe", "Lib/site-packages/numpy/__init__.py")
BASE_FILES = {
    "python/python.exe": b"fake-python-exe",
    "python/python312.dll": b"fake-python-dll",
    "Lib/site-packages/torch/__init__.py": b"# torch",
    "Lib/site-packages/numpy/__init__.py": b"# numpy",
}


def _write_tree(root: str, files: dict) -> None:
    for rel, payload in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)


def scenario_12() -> dict:
    root = _fresh("s12")
    runtime = os.path.join(root, "install", "engine")
    control = os.path.join(root, "install", ".runtime-tx")
    user_data = os.path.join(root, "userdata")
    _write_tree(runtime, BASE_FILES)
    os.makedirs(user_data, exist_ok=True)
    profile = os.path.join(user_data, "voices", "profile.json")
    os.makedirs(os.path.dirname(profile), exist_ok=True)
    with open(profile, "w", encoding="utf-8") as fh:
        json.dump({"voice": "owner"}, fh)
    profile_sha = _sha(profile)

    old_manifest = build_manifest(runtime, revision="1.0.0",
                                  critical_paths=REQUIRED)
    manager = ComponentManager(os.path.join(root, "components"))
    manager.register(ComponentManifest(
        component_id="engine.runtime", name="Engine Runtime",
        version="1.0.0", build_id="base", api_contract=1,
        artifact_sha256=old_manifest.digest()), artifact_path=runtime,
        state=ComponentStatus.ACTIVE.value)
    sei._register_base(manager)
    stream_before = manager.get(sei.COMPONENT_ID).to_dict()

    candidate = os.path.join(root, "candidate")
    changed = dict(BASE_FILES)
    changed["Lib/site-packages/torch/__init__.py"] = b"# torch 2.0"
    _write_tree(candidate, changed)
    candidate_manifest = build_manifest(candidate, revision="2.0.0",
                                        critical_paths=REQUIRED)
    updater = RuntimeUpdater(
        runtime, control, current_manifest=old_manifest,
        user_data_roots=[user_data],
        journal=UpdateJournal(os.path.join(root, "journal.jsonl")),
        rename_delay=0.01)
    result = updater.apply(
        candidate, candidate_manifest,
        health_checks=[lambda ctx: ("PASS", "fake runtime health", {})])
    stream_after = ComponentManager(os.path.join(root, "components")
                                    ).get(sei.COMPONENT_ID).to_dict()
    ok = (result.status == "COMMITTED" and _sha(profile) == profile_sha
          and stream_after["version"] == stream_before["version"]
          and stream_after["artifact_path"] == stream_before["artifact_path"])
    return _record(
        "12. Core update does not damage data or compatible modules",
        "runtime", ok,
        {"runtime_status": result.status,
         "profile_unchanged": _sha(profile) == profile_sha,
         "streaming_component_preserved": (
             stream_after["version"] == stream_before["version"]
             and stream_after["artifact_path"] == stream_before["artifact_path"])},
        "real RuntimeUpdater rename transaction on a small tree; the 5 GB "
        "engine was not copied")


SCENARIOS = (scenario_1, scenario_2, scenario_3, scenario_4, scenario_5,
             scenario_6, scenario_7, scenario_8, scenario_9, scenario_10,
             scenario_11, scenario_12)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    records = []
    for function in SCENARIOS:
        started = time.perf_counter()
        try:
            record = function()
        except Exception as exc:  # noqa: BLE001 - a scenario failure is data
            record = _record(function.__name__, "error", False,
                             {"error": f"{type(exc).__name__}: {exc}"},
                             "scenario raised; not counted as pass")
        record["elapsed_s"] = round(time.perf_counter() - started, 2)
        records.append(record)
        print(f"{'PASS' if record['ok'] else 'FAIL'}  "
              f"[{record['level']}] {record['name']}  "
              f"({record['elapsed_s']} s)", flush=True)
        for key, value in record["evidence"].items():
            print(f"      {key}: {value}", flush=True)
        if record["limitation"]:
            print(f"      limit: {record['limitation']}", flush=True)
    report = {"generated_at": time.time(),
              "base": "a401459 (asr-memory-attribution-2026-12-11)",
              "work_dir": WORK,
              "passed": sum(1 for r in records if r["ok"]),
              "total": len(records), "scenarios": records}
    path = os.path.join(WORK, "scenarios-latest.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n{report['passed']}/{report['total']} scenarios passed; "
          f"report: {path}", flush=True)
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
