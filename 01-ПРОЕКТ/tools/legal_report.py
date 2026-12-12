"""Собрать лицензионную матрицу и SBOM из фактических данных.

    python tools/legal_report.py --engine <движок> --out Documentation/LEGAL

Что читает:

  * метаданные пакетов движка (`*.dist-info/METADATA`) — имя, версия,
    лицензия, статус;
  * `tools/mt_licenses.json` — проверенные лицензии моделей перевода;
  * список моделей ASR/TTS и пакетов бандла, зафиксированный ниже (это
    единственное место, где такие данные записаны в коде: документы и
    матрица ссылаются на результат, а не наоборот).

Что пишет в `--out`:

  * `LICENSE_MATRIX.csv` — плоская таблица для людей и Excel;
  * `LICENSE_MATRIX.json` — та же таблица для машин;
  * `SBOM.spdx.json` — SBOM в SPDX 2.3.

Ничего не выдумывает: если лицензия в метаданных не указана, в SBOM попадает
`NOASSERTION`, в матрице — статус `UNVERIFIED`.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(APP, "tools"))

import check_engine_licenses as lic  # noqa: E402

AUDIT_DATE = "2026-12-08"

# Компоненты бандла приложения: (имя, версия, лицензия, статус, обязательства)
APP_PACKAGES = [
    ("Python", "3.14", "PSF-2.0", "VERIFIED", "уведомление PSF"),
    ("PySide6", "6.12.0", "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
     "VERIFIED_WITH_OBLIGATIONS",
     "LGPLv3: тексты лицензий, уведомление, исходники Qt 6.12, заменяемые DLL"),
    ("shiboken6", "6.12.0", "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
     "VERIFIED_WITH_OBLIGATIONS", "входит в комплект Qt"),
    ("PyInstaller", "6.22.3",
     "GPL-2.0-or-later WITH exception for building proprietary applications",
     "VERIFIED_WITH_OBLIGATIONS", "исключение покрывает bootloader в EXE"),
    ("PyAudioWPatch", "0.2.12.9", "Apache-2.0", "VERIFIED", "уведомление"),
    ("numpy", "2.5.x", "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
     "VERIFIED", "уведомления"),
    ("soundfile", "0.14.0", "BSD-3-Clause", "VERIFIED",
     "libsndfile внутри — LGPL-2.1-or-later"),
    ("sounddevice", "0.5.6", "MIT", "VERIFIED", "PortAudio внутри — MIT"),
    ("Pillow", "12.3.0", "MIT-CMU", "VERIFIED", "уведомление"),
    ("Tcl/Tk", "8.6", "Tcl/Tk license", "VERIFIED", "уведомление"),
]

# Модели и модельные компоненты.
MODELS = [
    ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "ASR", "MIT", "VERIFIED",
     "уведомление MIT", "MIT"),
    ("Systran/faster-whisper-small", "ASR", "MIT", "VERIFIED",
     "уведомление MIT", "MIT"),
    ("Zyphra/ZONOS3-Mini-hf", "TTS", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0 + NOTICE", "Apache-2.0"),
    ("Zyphra/ZONOS3-Mini", "TTS", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0", "Apache-2.0"),
    ("Qwen/Qwen3-TTS-12Hz-0.6B-Base", "TTS", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0", "Apache-2.0"),
    ("Qwen/Qwen3-TTS-12Hz-1.7B-Base", "TTS", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0", "Apache-2.0"),
    ("Qwen/Qwen3-TTS-Tokenizer-12Hz", "TTS tokenizer", "Apache-2.0",
     "VERIFIED", "уведомление Apache-2.0", "Apache-2.0"),
    ("OpenMOSS-Team/MOSS-TTS-Realtime", "TTS", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0", "Apache-2.0"),
    ("OpenMOSS-Team/MOSS-Audio-Tokenizer", "TTS codec", "Apache-2.0",
     "VERIFIED", "уведомление Apache-2.0", "Apache-2.0"),
    ("OpenMOSS/MOSS-TTS", "TTS runtime", "Apache-2.0", "VERIFIED",
     "уведомление Apache-2.0", "Apache-2.0"),
    ("tts-hub/XTTS-v2", "TTS", "Coqui Public Model License (CPML)", "BLOCKED",
     "некоммерческая лицензия: нужно письменное разрешение Coqui", "NOASSERTION"),
    ("speechbrain/spkrec-ecapa-voxceleb", "speaker encoder", "Apache-2.0",
     "NOT_APPLICABLE", "только инструмент, в поставку не входит",
     "Apache-2.0"),
    # MODEL_CARD голоса (es/es_MX/claude/high/MODEL_CARD в rhasspy/piper-voices)
    # называет Apache-2.0 ТОЛЬКО для датасета HirCoir/Piper-TTS-Spanish;
    # про веса там ничего нет, отдельного LICENSE нет ни у голоса, ни у
    # репозитория (тег cardData license:mit — общий тег коллекции без текста).
    # Пересмотрено 2026-12-02: статус UNVERIFIED. Подробно —
    # Documentation/LEGAL/MODEL_LICENSES.md и
    # Documentation/AUDIT/AURALOOM_DOCS_AND_VOICE_LICENSE_AUDIT_2026-12-02.md
    ("rhasspy/piper-voices es_MX-claude-high", "voice prompts", "UNVERIFIED",
     "UNVERIFIED",
     "лицензия весов не установлена: MODEL_CARD заявляет Apache-2.0 только "
     "для датасета; нужен ответ HirCoir",
     "NOASSERTION"),
]

# Отдельные поставляемые ассеты, которые не являются HF-моделями: у них свой
# правообладатель и свой источник. Это не дубликаты строк выше:
#   * Silero VAD ONNX едет внутри faster-whisper 1.2.1 (ENGINE_REQUIRED в
#     packaging_rules.py) и APPROVED в commercial-профиле, но в матрице его
#     не было (DECISIONS.md D-04/D-11);
#   * tts_ref, MP3-реплики и XTTS-fixture входят в тестовый комплект и
#     исключаются только из коммерческого payload; права на голос
#     не подтверждены (MODEL_LICENSES.md, packaging_rules.py:230-239).
ASSET_COMPONENTS = [
    {
        "component": "silero-vad-v6.onnx (faster-whisper 1.2.1 asset)",
        "kind": "vad-model",
        "version": "v6",
        "license": "MIT",
        "status": "VERIFIED",
        "obligations": ("уведомление MIT: Copyright (c) 2020-present Silero "
                        "Team; upstream https://github.com/snakers4/silero-vad"),
        "source": "https://github.com/snakers4/silero-vad",
    },
    {
        "component": "voices/prompts/tts_ref (reference WAV)",
        "kind": "voice-resource",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("права на голос не подтверждены; commercial payload "
                        "исключает (packaging_rules)"),
        "source": "local",
    },
    {
        "component": "player/mp3 (132 phrase MP3)",
        "kind": "voice-resource",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("права на голос не подтверждены; commercial payload "
                        "исключает (packaging_rules)"),
        "source": "local",
    },
    {
        "component": "tools/fixtures/outgoing_ru.wav (XTTS-derived)",
        "kind": "voice-fixture",
        "version": "",
        "license": "CPML derivative (Coqui Public Model License)",
        "status": "BLOCKED",
        "obligations": ("производное CPML-весов: не распространять; выведен "
                        "из commercial payload"),
        "source": "local",
    },
]

# UI- и tooling-компоненты (аудит 2026-12-12): скиллы, которыми ведётся
# разработка, и ассеты интерфейса. Это не Python-пакеты движка и не HF-модели:
# у них свой источник и свой правообладатель. Детали и обязательства:
# `Documentation/LEGAL/UI_SKILLS_LICENSES.md` и `UI_ASSETS_LICENSES.md`.
UI_COMPONENTS = [
    {
        "component": "Qt AI Skills (TheQtCompanyRnD/agent-skills)",
        "kind": "dev-tooling",
        "version": "6b14b705 (plugin 1.9.0)",
        "license": "BSD-3-Clause",
        "status": "VERIFIED_WITH_OBLIGATIONS",
        "obligations": ("dev-only: не входит в ONEDIR; upstream предлагает "
                        "LicenseRef-Qt-Commercial OR BSD-3-Clause, выбран "
                        "BSD-3-Clause (сохранять copyright и LICENSE.txt); "
                        "Qt AI Services T&C для использования"),
        "source": "https://github.com/TheQtCompanyRnD/agent-skills",
    },
    {
        "component": "auraloom-liquid-glass (project skill)",
        "kind": "project-skill",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("own content: сторонних лицензий нет; лицензия "
                        "проекта не выбрана (Q-06); dev-only, не входит в "
                        "ONEDIR"),
        "source": "local",
    },
    {
        "component": "Auraloom QML icon set (30 SVG)",
        "kind": "ui-asset",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("project content: сгенерировано tools/gen_icons.py; "
                        "сторонний icon-pack не используется; лицензия "
                        "проекта не выбрана (Q-06)"),
        "source": "local",
    },
    {
        "component": "Auraloom application icon (studio.ico/studio.png)",
        "kind": "ui-asset",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("project content по декларации в "
                        "THIRD_PARTY_NOTICES; provenance не подтверждён "
                        "(нет исходника); лицензия проекта не выбрана (Q-06)"),
        "source": "local",
    },
    {
        "component": "Auraloom UI sounds (runtime synthesis)",
        "kind": "ui-asset",
        "version": "",
        "license": "UNVERIFIED",
        "status": "UNVERIFIED",
        "obligations": ("файлов нет: звуки синтезируются в "
                        "app/qtapp/ui_sound.py; лицензия проекта не "
                        "выбрана (Q-06)"),
        "source": "local",
    },
    {
        "component": "@opencode-ai/plugin (dev tooling)",
        "kind": "dev-tooling",
        "version": "1.18.31",
        "license": "MIT",
        "status": "VERIFIED_WITH_OBLIGATIONS",
        "obligations": ("dev-only: не входит в ONEDIR; 32 npm-пакета: "
                        "24 MIT, 4 ISC, 3 Apache-2.0, 1 (AFL-2.1 OR "
                        "BSD-3-Clause); уведомления при распространении"),
        "source": "https://www.npmjs.com/package/@opencode-ai/plugin",
    },
]

# Переопределения статусов для пакетов движка.
STATUS_OVERRIDES = {
    "piper_tts": ("BLOCKED", "GPL-3.0-or-later: удалить из движка"),
    "coqui_tts": ("VERIFIED_WITH_OBLIGATIONS",
                  "MPL-2.0: уведомление + исходники пакета"),
    "lameenc": ("VERIFIED_WITH_OBLIGATIONS", "LGPL-3.0-or-later: уведомление"),
    "soxr": ("VERIFIED_WITH_OBLIGATIONS", "LGPL-2.1-or-later: уведомление"),
    "num2words": ("VERIFIED_WITH_OBLIGATIONS", "LGPL: уведомление"),
    "certifi": ("VERIFIED_WITH_OBLIGATIONS", "MPL-2.0: уведомление"),
    "orjson": ("VERIFIED_WITH_OBLIGATIONS", "MPL-2.0: уведомление"),
    "tqdm": ("VERIFIED_WITH_OBLIGATIONS", "MPL-2.0: уведомление"),
}

# Пакеты, у которых в METADATA лежит прозаический текст лицензии вместо
# SPDX-идентификатора. Лицензия проверена по файлу LICENSE внутри пакета
# (2026-12-02), поэтому в матрицу и SBOM попадает точное имя.
LICENSE_OVERRIDES = {
    "matplotlib": ("PSF-2.0", "VERIFIED",
                   "лицензия matplotlib (PSF-подобная): уведомление"),
    "cycler": ("BSD-3-Clause", "VERIFIED", "уведомление BSD-3-Clause"),
    "kiwisolver": ("BSD-3-Clause", "VERIFIED", "уведомление BSD-3-Clause"),
    "torchcodec": ("BSD-3-Clause", "VERIFIED",
                   "уведомление BSD-3-Clause; CUDA — NVIDIA EULA"),
}

CLASS_STATUS = {
    "permissive": "VERIFIED",
    "blocked": "BLOCKED",
    "obligations": "VERIFIED_WITH_OBLIGATIONS",
    "unknown": "UNVERIFIED",
}


def _engine_rows(engine: str) -> list[dict]:
    rows = []
    for row in lic.scan(engine):
        licence, status, note = LICENSE_OVERRIDES.get(
            row["name"],
            (row["license"] or "NOASSERTION",
             *STATUS_OVERRIDES.get(
                 row["name"],
                 (CLASS_STATUS.get(row["class"], "UNVERIFIED"), ""))))
        rows.append({
            "component": row["name"],
            "kind": "engine-package",
            "version": row["version"],
            "license": licence,
            "status": status,
            "obligations": note,
            "source": "pypi (METADATA)",
        })
    return rows


def _mt_rows() -> list[dict]:
    path = os.path.join(APP, "tools", "mt_licenses.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = []
    for repo, info in sorted((data.get("models") or {}).items()):
        licence = (info.get("license") or "UNVERIFIED")
        if licence.lower() == "apache-2.0":
            licence, status = "Apache-2.0", "VERIFIED_WITH_OBLIGATIONS"
            note = "уведомление Apache-2.0"
        elif licence.lower() == "cc-by-4.0":
            licence, status = "CC-BY-4.0", "VERIFIED_WITH_OBLIGATIONS"
            note = "обязательна атрибуция Helsinki-NLP / OPUS"
        else:
            licence, status, note = "UNVERIFIED", "UNVERIFIED", \
                "лицензия не подтверждена"
        rows.append({
            "component": repo,
            "kind": "mt-model",
            "version": (info.get("sha") or "")[:12],
            "license": licence,
            "status": status,
            "obligations": note,
            "source": "https://huggingface.co/" + repo,
        })
    return rows


def build_rows(engine: str) -> list[dict]:
    rows = []
    for name, version, licence, status, note in APP_PACKAGES:
        rows.append({
            "component": name, "kind": "app-package", "version": version,
            "license": licence, "status": status, "obligations": note,
            "source": "pypi",
        })
    for name, kind, licence, status, note, _spdx in MODELS:
        rows.append({
            "component": name, "kind": kind, "version": "", "license": licence,
            "status": status, "obligations": note,
            "source": ("https://huggingface.co/" + name
                       if "/" in name else "local"),
        })
    if engine:
        rows.extend(_engine_rows(engine))
    rows.extend(_mt_rows())
    # Новые ассеты добавляются в конец: SPDXID существующих строк не меняются
    # между перегенерациями.
    for asset in ASSET_COMPONENTS:
        rows.append(dict(asset))
    for component in UI_COMPONENTS:
        rows.append(dict(component))
    return rows


def write_csv(path: str, rows: list[dict]) -> None:
    fields = ["component", "kind", "version", "license", "status",
              "obligations", "source"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def spdx_id(index: int) -> str:
    return f"SPDXRef-Package-{index}"


def write_sbom(path: str, rows: list[dict],
               name: str = "Auraloom-2026.12.10-rc5.13",
               namespace: str = ("https://auraloom.local/spdx/"
                                 "REDZVoiceStudio/rc5-13-2026-12-08"),
               created: str = "") -> None:
    packages = []
    for index, row in enumerate(rows, start=1):
        licence = row["license"] or "NOASSERTION"
        if licence == "UNVERIFIED":
            licence = "NOASSERTION"
        packages.append({
            "SPDXID": spdx_id(index),
            "name": row["component"],
            "versionInfo": row["version"] or "NOASSERTION",
            "downloadLocation": (row["source"]
                                 if row["source"].startswith("http")
                                 else "NOASSERTION"),
            "filesAnalyzed": False,
            "licenseConcluded": licence,
            "licenseDeclared": licence,
            "copyrightText": "NOASSERTION",
            "supplier": "NOASSERTION",
        })
    document = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": name,
        "documentNamespace": namespace,
        "creationInfo": {
            "created": created or f"{AUDIT_DATE}T00:00:00Z",
            "creators": ["Tool: tools/legal_report.py"],
            "comment": ("Licence audit of Auraloom. Statuses and obligations "
                        "are in Documentation/LEGAL/LICENSE_MATRIX.json."),
        },
        "packages": packages,
        "relationships": [
            {"spdxElementId": "SPDXRef-DOCUMENT",
             "relationshipType": "DESCRIBES",
             "relatedSpdxElement": pkg["SPDXID"]}
            for pkg in packages
        ],
    }
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(document, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="",
                        help="папка движка (необязательно: без неё матрица "
                             "будет без пакетов движка)")
    parser.add_argument("--out", default=os.path.join(
        APP, "Documentation", "LEGAL"))
    parser.add_argument("--ui-sbom", default="",
                        help="дополнительный SBOM только для UI/tooling "
                             "компонентов (в канонический SBOM они попадают "
                             "при обычной перегенерации)")
    args = parser.parse_args(argv)

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    rows = build_rows(args.engine)
    write_csv(os.path.join(out, "LICENSE_MATRIX.csv"), rows)
    with open(os.path.join(out, "LICENSE_MATRIX.json"), "w",
              encoding="utf-8", newline="\n") as fh:
        json.dump({"audit_date": AUDIT_DATE, "components": rows}, fh,
                  ensure_ascii=False, indent=1)
        fh.write("\n")
    write_sbom(os.path.join(out, "SBOM.spdx.json"), rows)
    if args.ui_sbom:
        ui_path = os.path.abspath(args.ui_sbom)
        os.makedirs(os.path.dirname(ui_path), exist_ok=True)
        write_sbom(
            ui_path, UI_COMPONENTS,
            name="Auraloom-UI-Tooling-2026-12-12",
            namespace=("https://auraloom.local/spdx/REDZVoiceStudio/"
                       "ui-tooling-2026-12-12"),
            created="2026-12-12")
        print(f"UI/tooling SBOM: {ui_path}")

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(f"компонентов: {len(rows)}")
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}")
    print(f"записано в {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
