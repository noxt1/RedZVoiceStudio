"""Сгенерировать Documentation/REPOSITORY_TREE.md по фактическому Git-дереву.

    python tools/repo_tree.py            # перезаписать документ
    python tools/repo_tree.py --check    # только проверить, что документ свежий

Зачем: дерево репозитория руками устаревает через неделю. Скрипт берёт
`git ls-files` (то есть ровно то, что видит GitHub) и пересобирает документ.
Назначение каталогов задано таблицей ниже — она меняется вручную и редко.
"""

from __future__ import annotations

import argparse
import collections
import os
import subprocess
import sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
TARGET = os.path.join(APP, "Documentation", "REPOSITORY_TREE.md")

PURPOSE = {
    "": "корень репозитория: README, AGENTS.md, .gitignore, CI-воркфлоу",
    "01-ПРОЕКТ": "рабочий проект: код, тесты, документация, ресурсы",
    "01-ПРОЕКТ/app": "исходники приложения (Qt/QML UI, аудио, пути, хоткеи, сборка)",
    "01-ПРОЕКТ/app/qtapp": "Qt-интерфейс: контроллеры, модели QML, мост к движку",
    "01-ПРОЕКТ/app/qtapp/qml": "QML-корень: main.qml, компоненты, страницы",
    "01-ПРОЕКТ/app/qtapp/qml/Auraloom":
        "дизайн-система: переиспользуемые QML-компоненты",
    "01-ПРОЕКТ/app/qtapp/qml/icons": "SVG-иконки интерфейса",
    "01-ПРОЕКТ/app/qtapp/qml/pages":
        "экраны: Главная, Голос, Модели, История, Настройки, Мастер",
    "01-ПРОЕКТ/app/ui": "Legacy Tk-интерфейс (--ui-old, не развивается)",
    "01-ПРОЕКТ/tools": "движок перевода, CLI, сборка, упаковка, проверки",
    "01-ПРОЕКТ/tools/archive":
        "одноразовые скрипты прошлых расследований (в бандл не входят)",
    "01-ПРОЕКТ/tools/installer": "GUI-установщик (Setup.exe) и его страницы",
    "01-ПРОЕКТ/tools/installer/pages": "страницы мастера установки",
    "01-ПРОЕКТ/tools/fixtures": "тестовые данные (примеры фраз, эталонный wav)",
    "01-ПРОЕКТ/tests": "unittest-набор (503 теста)",
    "01-ПРОЕКТ/Documentation":
        "документация: индекс, состояние, архитектура, планы, лицензии",
    "01-ПРОЕКТ/Documentation/LEGAL":
        "лицензионное досье: модели, зависимости, Qt, VB-CABLE, SBOM",
    "01-ПРОЕКТ/Documentation/AUDIT":
        "аудит 01.12.2026: технический и лицензионный разбор",
    "01-ПРОЕКТ/Documentation/ARCHIVE":
        "архив документов, заменённых актуальными (остаётся в Git)",
    "01-ПРОЕКТ/Documentation/INVESTIGATIONS":
        "расследования по аудио и задержкам с замерами",
    "01-ПРОЕКТ/beta_installer":
        "установщик для бета-тестеров (прежняя схема поставки)",
    "01-ПРОЕКТ/voices":
        "голосовые подсказки и уведомления о сторонних компонентах",
    "01-ПРОЕКТ/voices/prompts": "готовые wav-подсказки интонации + манифест",
    "01-ПРОЕКТ/player": "веб-плеер ресурса RedM",
    "01-ПРОЕКТ/html": "страница UI ресурса RedM",
    "01-ПРОЕКТ/sounds": "звуковые файлы ресурса",
    "01-ПРОЕКТ/voice_samples": "образцы голосов для проверок",
    "01-ПРОЕКТ/dist": "собранный EXE (артефакт, не исходник)",
    "01-ПРОЕКТ/build": "промежуточные каталоги PyInstaller (артефакт)",
    "01-ПРОЕКТ/shots": "скриншоты для документации",
    "specs": "спецификации функций (пишутся через .specify)",
    ".specify": "рабочая среда спецификаций: шаблоны, скрипты, конституция",
    ".agents": "команды агентов (speckit)",
    ".github": "CI: сборка и гейт релиза",
}

WHERE = [
    ("Точка входа приложения", "`01-ПРОЕКТ/app/voice_studio.py`"),
    ("Qt-интерфейс", "`01-ПРОЕКТ/app/qtapp/main.py`, `app/qtapp/qml/main.qml`"),
    ("Логика живого перевода", "`01-ПРОЕКТ/app/qtapp/live_engine.py`"),
    ("Движок (ASR → MT → TTS)", "`01-ПРОЕКТ/tools/live_translate.py`"),
    ("TTS-движки и их лицензии", "`01-ПРОЕКТ/tools/tts_backends.py`"),
    ("Каталог моделей и лицензии MT",
     "`01-ПРОЕКТ/tools/model_registry.py`, `tools/mt_licenses.json`"),
    ("Политика доступа к XTTS (CPML)", "`01-ПРОЕКТ/tools/release_policy.py`"),
    ("Сборка ONEDIR и фильтр Qt",
     "`01-ПРОЕКТ/app/auraloom_qa.spec`, `tools/qt_modules.py`"),
    ("Сборка комплекта для тестера",
     "`01-ПРОЕКТ/tools/build_kit.py`, `tools/kit_smoke.py`"),
    ("Политика хранения сборок",
     "`01-ПРОЕКТ/tools/build_retention.py`, `Documentation/BUILD_RETENTION.md`"),
    ("Проверка лицензий движка",
     "`01-ПРОЕКТ/tools/check_engine_licenses.py`"),
    ("Генератор матрицы и SBOM", "`01-ПРОЕКТ/tools/legal_report.py`"),
    ("Генератор этого дерева", "`01-ПРОЕКТ/tools/repo_tree.py`"),
    ("Версии зависимостей",
     "`01-ПРОЕКТ/requirements-app.txt`, `requirements-engine.txt`"),
    ("Лицензионные документы", "`01-ПРОЕКТ/Documentation/LEGAL/`"),
    ("Аудит 01.12.2026", "`01-ПРОЕКТ/Documentation/AUDIT/`"),
    ("Правила для агентов", "`AGENTS.md`"),
]

ARTIFACTS = [
    ("`02-АРХИВ/Auraloom-previous/engine/`",
     "действующий движок: 5 815 351 057 Б, 55 558 файлов; цель junction "
     "из `03-ТЕСТОВЫЙ-EXE/Auraloom/engine`"),
    ("`03-ТЕСТОВЫЙ-EXE/Auraloom/`",
     "рабочий ONEDIR-бандл RC3 (PREVIOUS) + junction `engine/`"),
    ("`04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`",
     "пустой каталог под staging-сборки; готовые версии живут в `05-`"),
    ("`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02/`",
     "комплект RC4, передан тестеру (CURRENT, заморожен до T-01/T-02): "
     "`Auraloom-Setup.exe` + `payload/{app.zip,engine.zip,manifest.json}`"),
    ("`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/{Auraloom-Current,Auraloom-Previous,.Auraloom-staging}`",
     "слоты политики хранения (`Documentation/BUILD_RETENTION.md`); "
     "появляются после первой ротации"),
    ("`02-АРХИВ/`", "каталог исключён из Git: `research/`, `prototypes/`, "
                    "общий движок"),
    ("`%LOCALAPPDATA%\\Auraloom\\`",
     "пользовательские данные: `workspace/` (настройки, профили, история, "
     "логи), `engine/`, `models/`"),
]


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files"],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        raise SystemExit(f"git ls-files failed: {out.stderr.strip()}")
    return [line for line in out.stdout.splitlines() if line.strip()]


def render(branch: str) -> str:
    groups: dict[str, list[str]] = collections.defaultdict(list)
    for path in tracked_files():
        groups[os.path.dirname(path)].append(os.path.basename(path))
    total = sum(len(v) for v in groups.values())

    lines = [
        "# Полное дерево репозитория",
        "",
        "Сгенерировано `tools/repo_tree.py` по `git ls-files`"
        f" (ветка `{branch}`, файлов: {total}).",
        "Не отслеживаемые Git артефакты (сборки, движок, комплекты, модели) в",
        "дерево не входят — их состав описан отдельной таблицей.",
        "",
        "## Назначение каталогов",
        "",
        "| Каталог | Назначение |",
        "|---|---|",
    ]
    for key in sorted(PURPOSE, key=lambda k: (k.count("/"), k)):
        if key in groups:
            lines.append(f"| `{key or '/'}` | {PURPOSE[key]} |")

    lines += ["", "## Артефакты вне Git", "", "| Путь | Что это |", "|---|---|"]
    for path, note in ARTIFACTS:
        lines.append(f"| {path} | {note} |")

    lines += ["", "## Дерево", "", "```"]
    for directory in sorted(groups, key=lambda k: (k.count("/"), k)):
        if directory:
            lines += ["", directory + "/"]
        for name in sorted(groups[directory]):
            lines.append(("  " if directory else "") + "  " + name)
    lines += ["```", "", "## Где что искать", "", "| Задача | Файл |", "|---|---|"]
    for task, path in WHERE:
        lines.append(f"| {task} | {path} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="не писать файл, только сравнить")
    args = parser.parse_args(argv)

    branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"],
                            cwd=REPO, capture_output=True, text=True).stdout.strip()
    text = render(branch)
    if args.check:
        try:
            with open(TARGET, encoding="utf-8") as fh:
                current = fh.read()
        except OSError:
            current = ""
        if current.replace("\r\n", "\n") != text:
            print("REPOSITORY_TREE.md устарел: запустите tools/repo_tree.py")
            return 1
        print("REPOSITORY_TREE.md актуален")
        return 0
    with open(TARGET, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"записано {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
