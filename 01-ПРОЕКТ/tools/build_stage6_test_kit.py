"""Build the Stage 6 runnable test kit on B: and print its SHA-256.

The kit is a component-level test version, not a full Auraloom installer:

  Auraloom-Stage6-Streaming-Integration-<stamp>.zip
    README-ЗАПУСК.md            launch and apply instructions
    check_stage6_kit.py        self-contained smoke (Python 3.12+ + numpy)
    auraloom_stream/           the integrated module source
    manifest.json              version/API/platform/channel/resources
    results/scenarios.json     the 12 integration scenarios
    results/zonos_mode_smoke.log  real GPU Full/Prefix run (numbers only)
    results/full-suite.log     test suite result

The application itself is updated through the existing Component Lifecycle
(streaming_engine_integration.py in the repository); this kit carries no model
weights and does not duplicate the Model Manager.

Run:
  python tools/build_stage6_test_kit.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from auraloom_stream import manifest as stream_manifest  # noqa: E402

OUTPUT_ROOT = os.environ.get(
    "AURALOOM_DELIVERY_ROOT",
    os.path.join("B:" + os.sep, "Auraloom-Stage6-Work", "delivery"))
SOURCE = os.path.join(ROOT, "auraloom_stream")
SCENARIOS = os.path.join(
    "B:" + os.sep, "Auraloom-Stage6-Work", "scenarios",
    "scenarios-latest.json")
GPU_LOG = os.path.join("B:" + os.sep, "Auraloom-Stage6-Work",
                       "zonos_mode_smoke3.log")
SUITE_LOG = os.path.join("B:" + os.sep, "Auraloom-Stage6-Work",
                         "full-suite-2.log")

CHECK_SCRIPT = r'''"""Stage 6 test-kit smoke: verify the manifest and run the streaming core."""
from __future__ import annotations

import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from auraloom_stream import manifest as stream_manifest
from auraloom_stream.core.adapters import AdapterSet, AsrResult
from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
from auraloom_stream.core.session import Direction
from auraloom_stream.core.types import AudioChunk
from auraloom_stream.profiles import HardwareProfileCatalog, MachineInfo
from auraloom_stream.providers import (ProviderCapabilities, ProviderRegistry,
                                       ProviderSpec)
from auraloom_stream.switching import EngineSwitcher

import numpy as np


class _Runtime:
    def load(self, device=None): pass
    def warmup(self, lang): return True
    def health(self): return "PASS", "kit"
    def unload(self): pass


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
                             sample_rate=24000, seq=index, final=index == 2)


def main() -> int:
    manifest = json.load(open(os.path.join(HERE, "manifest.json"),
                              encoding="utf-8"))
    digest_ok = manifest["checksum"] == stream_manifest.module_digest()
    registry = ProviderRegistry()
    registry.register(ProviderSpec("tts.kit", "tts",
                                   capabilities=ProviderCapabilities(
                                       tts_modes=("full", "prefix"),
                                       native_streaming=True)),
                      factory=_Runtime)
    registry.check_compatibility("tts.kit", stage="tts")
    registry.load("tts", "tts.kit")
    warm = registry.warmup("tts", "tts.kit")
    registry.activate("tts", "tts.kit")
    switcher = EngineSwitcher(registry)
    switcher.select("tts", "tts.kit")
    swap = switcher.switch("tts", available_vram_mb=16384)
    chunks = []
    core = StreamingEngineCore(
        AdapterSet(asr=_Asr(), mt=_Mt(), tts=_Tts()), EngineConfig(),
        chunk_consumer=lambda d, r, c, t: chunks.append(c.frames) or True,
        request_observer=lambda d, r, o, w: None)
    core.start()
    try:
        core.submit(Direction.OUTGOING, np.full(4800, 0.1, dtype=np.float32),
                    48000, op_id="out-1")
        core.submit_text(Direction.INCOMING, "привет", op_id="in-1")
        out_ok = core.process_one(Direction.OUTGOING, timeout=2.0)
        in_ok = core.process_one(Direction.INCOMING, timeout=2.0)
        metrics = core.metrics.snapshot()
    finally:
        core.stop(2.0)
    catalog = HardwareProfileCatalog()
    profiles = {p: catalog.get(p).to_dict() for p in catalog.ids()}
    result = {
        "ok": bool(digest_ok and warm and swap.ok and out_ok and in_ok
                   and len(chunks) == 6
                   and metrics["privacy_violations"] == 0),
        "manifest_checksum_ok": digest_ok,
        "component": manifest["component_id"],
        "component_version": manifest["component_version"],
        "api_version": manifest["component_api_version"],
        "supported_core": manifest["supported_core"],
        "platform": manifest["platform"],
        "warmup": warm,
        "hot_swap": swap.ok,
        "outgoing": bool(out_ok),
        "incoming": bool(in_ok),
        "chunks": len(chunks),
        "privacy_violations": metrics["privacy_violations"],
        "profiles": sorted(profiles),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

README = """# Auraloom Stage 6 - Streaming Engine integration test kit

Это компонентная тестовая версия интеграции Streaming Engine, не полный
установщик Auraloom. Модели и веса в комплект НЕ входят: ими владеет Model
Manager.

## 1. Проверка комплекта (любая машина, Python 3.12+ и numpy)

```bat
python check_stage6_kit.py
```

Скрипт проверяет манифест модуля (версия, API, платформа, канал), жизненный
цикл провайдера, hot-swap, оба направления сессий и приватность метрик.
Ожидаемый результат: `"ok": true`.

## 2. Применение к установленному Auraloom (Component Lifecycle)

Из каталога `01-ПРОЕКТ` репозитория:

```bat
python tools\\streaming_engine_integration.py --component-root "%LOCALAPPDATA%\\Auraloom\\components" --mode update
```

Откат:

```bat
python tools\\streaming_engine_integration.py --component-root "%LOCALAPPDATA%\\Auraloom\\components" --mode rollback
```

Обновляется ТОЛЬКО компонент `engine.streaming`; модели, профили голоса и
настройки не трогаются.

## 3. Включение интегрированного движка

```bat
set AURALOOM_STREAMING_ENGINE=1
set AURALOOM_TTS_STREAM_MODE=prefix   & rem или full
```

Без переменной работает старый движок (fallback). Один TTS в памяти:
переключение Full/Prefix идёт через `set_tts` с полем `mode`, без перезапуска
GUI.

## 4. Что внутри

- `auraloom_stream/` - интегрированный модуль (providers, profiles,
  switching, manifest, session/runtime).
- `manifest.json` - component_id/version/API/supported core/dependencies/
  platform/arch/channel/resources/checksum.
- `results/` - 12 сценариев интеграции, GPU-прогон Full/Prefix (только
  числа), результат полного набора тестов.

Ограничения: физический аудиомаршрут (микрофон/кабель/игра), T7 и
человеческое прослушивание в комплекте не проверяются - см. отчёт Stage 6.
"""


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy_results(stage: str) -> None:
    results = os.path.join(stage, "results")
    os.makedirs(results, exist_ok=True)
    for source, name in ((SCENARIOS, "scenarios.json"),
                         (GPU_LOG, "zonos_mode_smoke.log"),
                         (SUITE_LOG, "full-suite.log")):
        if os.path.isfile(source):
            shutil.copy2(source, os.path.join(results, name))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    os.makedirs(OUTPUT_ROOT, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"Auraloom-Stage6-Streaming-Integration-{stamp}"
    stage = os.path.join(OUTPUT_ROOT, name)
    os.makedirs(stage, exist_ok=True)
    shutil.copytree(SOURCE, os.path.join(stage, "auraloom_stream"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _copy_results(stage)
    with open(os.path.join(stage, "check_stage6_kit.py"), "w",
              encoding="utf-8") as fh:
        fh.write(CHECK_SCRIPT)
    with open(os.path.join(stage, "README-ЗАПУСК.md"), "w",
              encoding="utf-8") as fh:
        fh.write(README)
    data = stream_manifest.manifest()
    data["kit"] = name
    data["built_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(stage, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    archive = stage + ".zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for base, _dirs, files in os.walk(stage):
            for filename in sorted(files):
                full = os.path.join(base, filename)
                rel = os.path.relpath(full, stage)
                bundle.write(full, arcname=os.path.join(name, rel))
    digest = _sha256(archive)
    sha_file = archive + ".sha256"
    with open(sha_file, "w", encoding="utf-8") as fh:
        fh.write(f"{digest}  {os.path.basename(archive)}\n")
    print(f"kit: {archive}")
    print(f"sha256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
