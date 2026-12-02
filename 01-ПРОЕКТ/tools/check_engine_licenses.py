"""Лицензионный контроль окружения движка (Engine).

Зачем отдельный инструмент: движок ставится один раз (tools/setup_env.ps1) и
уезжает к пользователю как `engine.zip` — то есть его пакеты распространяются
вместе с платным продуктом. Один случайно установленный GPL-пакет делает всю
поставку несовместимой с закрытой лицензией, и заметить это глазами в списке
из 150 пакетов невозможно.

Правила (см. Documentation/LEGAL/SOFTWARE_DEPENDENCIES.md):

  * GPL / AGPL / SSPL и прочий сильный копилефт — БЛОКЕР: пакет нельзя
    распространять с закрытым продуктом;
  * LGPL / MPL — допустимо, но требует уведомлений и доступности исходников
    самого пакета (для LGPL — возможность замены библиотеки);
  * неизвестная лицензия — ПРОВЕРИТЬ: не считаем разрешённой по умолчанию.

Использование:

    python tools/check_engine_licenses.py --engine <папка движка>
    python tools/check_engine_licenses.py --engine ../02-АРХИВ/.../engine

Код возврата 1 — есть блокеры (сборку комплекта выпускать нельзя).
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys

# Пакеты, которые мы сознательно держим вне движка. Список нужен, чтобы
# сообщение об ошибке подсказывало действие, а не только констатировало факт.
KNOWN_REMOVED = {
    "piper_tts": (
        "pypl `piper1-gpl` — GPL-3.0-or-later. Piper удалён из продукта; "
        "готовые wav в voices/prompts не требуют рантайма. "
        "Удалить: <engine>\\python.exe -m pip uninstall -y piper-tts"),
}

# Пакеты с сильным копилефтом, которые технически не участвуют в поставке,
# но всё же лежат в окружении. Пусто — блокеров нет.
EXPECTED_STRONG_COPYLEFT: dict[str, str] = {}

# Пакеты, у которых в METADATA вместо SPDX-идентификатора лежит проза или
# copyright, но лицензия однозначно читается по файлу LICENSE внутри пакета.
# Проверено 2026-12-02; те же значения — в tools/legal_report.py.
LICENSE_FILE_OVERRIDES = {
    "matplotlib": "PSF-2.0",
    "cycler": "BSD-3-Clause",
    "kiwisolver": "BSD-3-Clause",
    "torchcodec": "BSD-3-Clause",
}

LGPL_HINTS = ("lgpl", "lesser general public")
MPL_HINTS = ("mpl", "mozilla public")
PERMISSIVE_HINTS = (
    "mit", "bsd", "apache", "isc", "psf", "python software foundation",
    "zlib", "unlicense", "cc0", "public domain", "boost", "asl",
)


def _metadata_text(dist_info: str) -> str:
    for name in ("METADATA", "PKG-INFO"):
        path = os.path.join(dist_info, name)
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    return fh.read()
            except OSError:
                return ""
    return ""


def licence_of(dist_info: str) -> str:
    """Лицензия из метаданных пакета (METADATA / PKG-INFO)."""
    text = _metadata_text(dist_info)
    lic = ""
    classifiers = []
    for line in text.splitlines():
        low = line.lower()
        if low.startswith("license-expression:") and not lic:
            lic = line.split(":", 1)[1].strip()
        elif low.startswith("license:") and not lic:
            lic = line.split(":", 1)[1].strip()
        elif low.startswith("classifier: license ::"):
            classifiers.append(line.split("::")[-1].strip())
    if not lic or _looks_like_prose(lic):
        if classifiers:
            lic = " / ".join(sorted({c for c in classifiers if c}))
    return lic.strip()


def _looks_like_prose(value: str) -> bool:
    """В поле License часто лежит весь текст лицензии, а не её имя."""
    flat = " ".join(value.split())
    return len(flat) > 60 or "\n" in value


def classify(licence: str) -> str:
    """'blocked' | 'obligations' | 'permissive' | 'unknown'."""
    low = (licence or "").lower()
    if not low:
        return "unknown"
    if any(hint in low for hint in LGPL_HINTS) or any(
            hint in low for hint in MPL_HINTS):
        return "obligations"
    # GPL/AGPL/SSPL без приставки "lesser"/"library": сильный копилефт.
    if re.search(r"\b(a?gpl|sspl)\b", low) or "general public license" in low:
        return "blocked"
    if any(hint in low for hint in PERMISSIVE_HINTS):
        return "permissive"
    return "unknown"


def scan(engine_dir: str) -> list[dict]:
    """Все пакеты движка с их лицензиями."""
    site = None
    for candidate in (
        os.path.join(engine_dir, "Lib", "site-packages"),
        os.path.join(engine_dir, "lib", "site-packages"),
    ):
        if os.path.isdir(candidate):
            site = candidate
            break
    if site is None:
        raise SystemExit(f"не нашёл site-packages в {engine_dir}")
    rows = []
    for dist in sorted(glob.glob(os.path.join(site, "*.dist-info"))):
        base = os.path.basename(dist)[: -len(".dist-info")]
        name, _, version = base.partition("-")
        licence = LICENSE_FILE_OVERRIDES.get(name) or licence_of(dist)
        rows.append({
            "name": name,
            "version": version,
            "license": licence,
            "class": classify(licence),
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Проверить лицензии пакетов в окружении движка Auraloom")
    parser.add_argument("--engine", required=True,
                        help="папка движка (та, где python/ и Lib/site-packages)")
    parser.add_argument("--quiet", action="store_true",
                        help="печатать только проблемы")
    args = parser.parse_args(argv)

    engine = os.path.abspath(args.engine)
    rows = scan(engine)
    blocked = [r for r in rows if r["class"] == "blocked"]
    obligations = [r for r in rows if r["class"] == "obligations"]
    unknown = [r for r in rows if r["class"] == "unknown"]

    print(f"движок: {engine}")
    print(f"пакетов: {len(rows)} | блокеры: {len(blocked)} | "
          f"с обязательствами: {len(obligations)} | неизвестно: {len(unknown)}")

    if not args.quiet:
        for row in obligations:
            print(f"  [уведомления] {row['name']} {row['version']}: "
                  f"{row['license']}")
        for row in unknown:
            print(f"  [проверить]   {row['name']} {row['version']}: "
                  f"{row['license'] or 'лицензия не указана'}")

    for row in blocked:
        hint = KNOWN_REMOVED.get(row["name"], "")
        print(f"\nБЛОКЕР: {row['name']} {row['version']} — {row['license']}")
        if hint:
            print(f"  {hint}")
        else:
            print("  Сильный копилефт: пакет нельзя распространять вместе с "
                  "закрытым продуктом. Удалите его из движка или замените.")

    if blocked:
        print("\nИтог: комплект выпускать нельзя — сначала уберите блокеры.")
        return 1
    print("\nИтог: блокеров нет.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
