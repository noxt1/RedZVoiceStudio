"""Лицензионный гейт собранного дистрибутива Auraloom.

Зачем отдельно от `check_engine_licenses.py` и `ci_release_gate.py`:

  * `check_engine_licenses.py` смотрит только `site-packages` движка;
  * `ci_release_gate.py` проверяет политику движков и Steam-маркер;
  * ни один из них не отвечает на вопрос «что именно уехало пользователю в
    этой папке».

А уезжает не то, что написано в `.spec`: фильтр Qt мог не сработать, PyInstaller
мог притащить пакет из хука, `LICENSES/` мог не попасть в `datas`, а модели
перевода могли разойтись с матрицей лицензий после правки реестра. Поэтому
гейт проверяет **фактические файлы сборки** и **согласованность данных**.

Проверки:

    qt-gpl-only        нет GPLv3-only модулей Qt (Charts, Quick 3D, ...)
    piper              нет piper/piper_tts (GPL-3.0-or-later)
    xtts-weights       нет весов XTTS (CPML, некоммерческая)
    vb-cable-attr      пакет VB-CABLE, если поставляется, имеет атрибуцию

    notices            LICENSES/ с текстами LGPLv3/GPLv3 и уведомлениями
    models-matrix      реестр моделей == mt_licenses.json == LICENSE_MATRIX.json
    pinned-downloads   URL и версии критических загрузок закреплены
    checksums          у каждой закреплённой загрузки есть контрольная сумма

Запуск:

    python tools/check_distribution.py --dist ../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/.../Auraloom
    python tools/check_distribution.py --dist <папка> --json

Код возврата 1 — есть блокеры (комплект выпускать нельзя).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)

import model_registry  # noqa: E402
import qt_modules  # noqa: E402

LEGAL_DIR = os.path.join(ROOT, "Documentation", "LEGAL")
MT_LICENSES = os.path.join(TOOLS, "mt_licenses.json")
MATRIX_JSON = os.path.join(LEGAL_DIR, "LICENSE_MATRIX.json")
CABLE_PY = os.path.join(ROOT, "app", "cable.py")

# PyInstaller 6 в ONEDIR кладёт datas в `_internal/`, поэтому лицензии
# оказываются в `_internal/LICENSES/`. Гейт принимает оба места: и корень
# комплекта (если поставка копирует их рядом с EXE), и `_internal/`.
LICENSE_DIRS = ("LICENSES", "_internal/LICENSES",
                "app/LICENSES", "app/_internal/LICENSES")
NOTICES_NAME = "THIRD_PARTY_NOTICES.md"
LGPL_NAME = "LGPL-3.0.txt"
GPL_NAME = "GPL-3.0.txt"

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")

# Веса: расширения, под которыми уезжают модели. Исходники .py с xtts в имени
# (tools/fetch_xtts.py) весами не являются — см. ci_release_gate.
WEIGHT_EXTENSIONS = (".pth", ".pt", ".bin", ".safetensors", ".ckpt", ".onnx",
                     ".h5", ".msgpack", ".gguf")


class Check:
    def __init__(self, cid: str, title: str) -> None:
        self.id = cid
        self.title = title
        self.ok = False
        self.detail = ""
        self.paths: list[str] = []

    def pass_(self, detail: str) -> "Check":
        self.ok = True
        self.detail = detail
        return self

    def fail(self, detail: str, paths: list[str] | None = None) -> "Check":
        self.ok = False
        self.detail = detail
        self.paths = list(paths or [])
        return self

    def as_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "ok": self.ok,
                "detail": self.detail, "paths": self.paths}


def _walk_files(dist: str):
    for base, _dirs, files in os.walk(dist):
        for name in files:
            full = os.path.join(base, name)
            yield full, os.path.relpath(full, dist).replace(os.sep, "/")


def _human(paths: list[str], limit: int = 5) -> str:
    shown = ", ".join(paths[:limit])
    if len(paths) > limit:
        shown += f" (+{len(paths) - limit})"
    return shown


# --- 1. Qt -----------------------------------------------------------------

def check_qt_gpl(dist: str) -> Check:
    """GPLv3-only модули Qt в закрытом продукте = требование GPLv3 на всё."""
    chk = Check("qt-gpl-only", "нет GPLv3-only модулей Qt")
    hits: list[str] = []
    for _full, rel in _walk_files(dist):
        base = rel.rsplit("/", 1)[-1].lower()
        if base.startswith(qt_modules.GPL_ONLY):
            hits.append(rel)
    if hits:
        return chk.fail(
            f"в поставке {len(hits)} файлов GPLv3-only Qt: {_human(hits)}. "
            "Они требуют выпустить приложение под GPLv3 — пересоберите с "
            "app/auraloom.spec (фильтр tools/qt_modules.py).", hits)
    return chk.pass_("GPLv3-only модулей Qt не найдено")


# --- 2. Piper --------------------------------------------------------------

def check_piper(dist: str) -> Check:
    """piper-tts — GPL-3.0-or-later; в поставке его быть не должно."""
    chk = Check("piper", "нет piper/piper_tts в поставке")
    hits: list[str] = []
    for _full, rel in _walk_files(dist):
        low = rel.lower()
        base = low.rsplit("/", 1)[-1]
        if ("piper_tts" in low or "piper-tts" in low
                or basename_is_piper(base)):
            hits.append(rel)
    if hits:
        return chk.fail(
            f"в поставке {len(hits)} файлов piper (GPL-3.0-or-later): "
            f"{_human(hits)}. Удалите пакет из окружения сборки.", hits)
    return chk.pass_("piper не найден")


def basename_is_piper(base: str) -> bool:
    """`piper` как модуль/библиотека, но не `piper_voices.json` и не docs."""
    stem, dot, ext = base.partition(".")
    return stem in ("piper", "_piper", "piper1") and ext in (
        "py", "pyd", "exe", "dll", "so")


# --- 3. XTTS ---------------------------------------------------------------

def looks_like_xtts_weights(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    base = low.rsplit("/", 1)[-1]
    if "xtts" not in low:
        return False
    if "models--tts-hub--xtts-v2" in low:
        return True
    if any(seg.startswith("models--") and "xtts" in seg
           for seg in low.split("/")):
        return True
    return base.endswith(WEIGHT_EXTENSIONS)


def check_xtts(dist: str) -> Check:
    chk = Check("xtts-weights", "нет весов XTTS (CPML)")
    hits = [rel for _full, rel in _walk_files(dist)
            if looks_like_xtts_weights(rel)]
    if hits:
        return chk.fail(
            f"в поставке {len(hits)} файлов весов XTTS: {_human(hits)}. "
            "CPML запрещает коммерческое использование весов.", hits)
    return chk.pass_("XTTS-весов нет")


# --- 4. VB-CABLE -----------------------------------------------------------

def check_vb_cable(dist: str) -> Check:
    """Если пакет VB-CABLE едет с продуктом — нужна атрибуция и donationware.

    Условия VB-Audio (цитаты в Documentation/LEGAL/AUDIO_DRIVER_LICENSES.md)
    разрешают распространять пакет «AS IS together with your application» и
    встраивать в установщик. Запрещать его в бандле было бы неверно; проверять
    надо обязательства: указание vb-cable.com и donationware в уведомлениях.
    
    """
    chk = Check("vb-cable-attribution", "VB-CABLE: атрибуция при поставке")
    hits: list[str] = []
    for _full, rel in _walk_files(dist):
        low = rel.lower()
        base = low.rsplit("/", 1)[-1]
        if "vbcable" in low or "vb-cable" in low or "vb_cable" in low:
            if base.endswith((".zip", ".exe", ".msi", ".7z")):
                hits.append(rel)
    if not hits:
        return chk.pass_("пакет VB-CABLE не поставляется (качает app/cable.py)")
    base = find_licenses(dist)
    notices = (os.path.join(dist, base.replace("/", os.sep), NOTICES_NAME)
               if base else "")
    if not notices or not os.path.isfile(notices):
        return chk.fail(
            f"в поставке пакет VB-CABLE ({_human(hits)}), но нет "
            f"{NOTICES_NAME} с атрибуцией", hits + [NOTICES_NAME])
    with open(notices, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    # VB-Audio требует указать происхождение (www.vb-cable.com) и что модель
    # распространения — donationware (AUDIO_DRIVER_LICENSES.md, п. 3).
    missing = [needle for needle in ("VB-CABLE", "vb-cable.com", "donationware")
               if needle.lower() not in text.lower()]
    if missing:
        return chk.fail(
            f"в уведомлениях нет обязательных пунктов VB-Audio: "
            f"{', '.join(missing)}", [NOTICES_NAME])
    return chk.pass_(
        f"пакет VB-CABLE в поставке ({_human(hits, 2)}), атрибуция есть")


# --- 5. Notices ------------------------------------------------------------

def find_licenses(dist: str) -> str:
    """Где в комплекте лежит каталог лицензий (пусто — нигде)."""
    for rel in LICENSE_DIRS:
        if os.path.isdir(os.path.join(dist, rel.replace("/", os.sep))):
            return rel
    return ""


def check_notices(dist: str) -> Check:
    """LGPLv3: текст лицензии и уведомление едут вместе с программой."""
    chk = Check("notices", "LICENSES/ с текстами и уведомлениями")
    problems: list[str] = []
    paths: list[str] = []
    base = find_licenses(dist)
    if not base:
        return chk.fail(
            "в комплекте нет LICENSES/ (ни рядом с EXE, ни в _internal/): "
            "тексты LGPLv3/GPLv3 и уведомления обязательны",
            list(LICENSE_DIRS))

    def read(rel: str, minimum: int, must: tuple[str, ...] = ()) -> None:
        full = os.path.join(dist, rel.replace("/", os.sep))
        if not os.path.isfile(full):
            problems.append(f"нет {rel}")
            paths.append(rel)
            return
        size = os.path.getsize(full)
        if size < minimum:
            problems.append(f"{rel}: {size} Б, ожидалось не меньше {minimum}")
            paths.append(rel)
            return
        with open(full, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        for needle in must:
            if needle not in text:
                problems.append(f"{rel}: нет строки «{needle}»")
                paths.append(rel)

    read(f"{base}/{LGPL_NAME}", 20000,
         ("LESSER GENERAL PUBLIC LICENSE", "Version 3"))
    read(f"{base}/{GPL_NAME}", 20000,
         ("GENERAL PUBLIC LICENSE", "Version 3"))
    read(f"{base}/{NOTICES_NAME}", 2000, ("LGPL", "Qt", "Third-Party"))
    if problems:
        return chk.fail("; ".join(problems), paths)
    return chk.pass_(f"{base}: {LGPL_NAME}, {GPL_NAME}, {NOTICES_NAME}")


# --- 6. Реестр моделей == mt_licenses.json == LICENSE_MATRIX.json -----------

def _norm_license(value) -> str:
    return str(value or "").strip().lower().replace("_", "-")


def _load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, dict) else {}


def check_models(licenses_path: str = MT_LICENSES,
                 matrix_path: str = MATRIX_JSON) -> Check:
    """Одна лицензия на модель: реестр, файл лицензий и матрица совпадают.

    Ошибка, которую эта проверка ловит, уже случалась: на все пары opus-mt
    была проставлена одна лицензия CC-BY-4.0, хотя у 49 из 52 карточка
    говорит Apache-2.0. Реестр, файл и матрица правились в трёх местах, и
    расхождение между ними — это недокументированный риск.
    """
    chk = Check("models-matrix", "реестр моделей == матрица лицензий")
    problems: list[str] = []
    paths: list[str] = []

    models = _load_json(licenses_path).get("models") or {}
    if not models:
        return chk.fail(f"нет моделей в {licenses_path}", [licenses_path])
    components = {c.get("component"): c
                  for c in _load_json(matrix_path).get("components") or []}
    if not components:
        return chk.fail(f"нет components в {matrix_path}", [matrix_path])

    try:
        registry = model_registry.mt_models()
    except Exception as exc:  # noqa: BLE001
        return chk.fail(f"реестр моделей не читается: {exc}")

    for model in registry:
        repo = str(model.get("id") or "")
        licence = str(model.get("license") or "")
        if not repo:
            problems.append("модель без id в реестре")
            continue
        if licence == model_registry.MT_LICENSE_UNKNOWN:
            problems.append(f"{repo}: реестр отдаёт {licence}")
            paths.append(licenses_path)
            continue
        entry = models.get(repo)
        if not entry:
            problems.append(f"{repo}: нет строки в mt_licenses.json")
            paths.append(licenses_path)
            continue
        if _norm_license(entry.get("license")) != _norm_license(licence):
            problems.append(
                f"{repo}: реестр {licence} != mt_licenses "
                f"{entry.get('license')}")
            paths.append(licenses_path)
        row = components.get(repo)
        if not row:
            problems.append(f"{repo}: нет строки в LICENSE_MATRIX.json")
            paths.append(matrix_path)
        elif _norm_license(row.get("license")) != _norm_license(
                entry.get("license")):
            problems.append(
                f"{repo}: матрица {row.get('license')} != mt_licenses "
                f"{entry.get('license')}")

    stale = [repo for repo in models if repo not in components]
    if stale:
        problems.append(
            f"в матрице нет {len(stale)} записей mt_licenses: {_human(stale)}")
        paths.append(matrix_path)

    if problems:
        return chk.fail("; ".join(problems), sorted(set(paths)))
    return chk.pass_(
        f"моделей перевода в реестре: {len(registry)}, "
        f"в mt_licenses: {len(models)}, в матрице: "
        f"{sum(1 for c in components if str(c).startswith('Helsinki-NLP/'))}")


# --- 7-8. Закреплённые загрузки и контрольные суммы ------------------------

def _module_constant(source: str, name: str) -> str:
    """Значение константы модуля через ast.

    Регулярка на `NAME = "..."` не работает: в app/cable.py значения
    многострочные (`OFFICIAL_URL = ("..." "...")`), а PINNED_SIZE записан с
    подчёркиваниями (1_318_877). ast читает то же, что видит Python.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == name
                   for t in node.targets):
            continue
        try:
            return str(ast.literal_eval(node.value))
        except (ValueError, SyntaxError, TypeError):
            return ""
    return ""


def check_pinned_downloads(cable_py: str = CABLE_PY) -> Check:
    """URL и версии критических загрузок: официальный сайт, без `latest`."""
    chk = Check("pinned-downloads", "URL и версии закреплены")
    problems: list[str] = []
    try:
        with open(cable_py, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        return chk.fail(f"не читается {cable_py}: {exc}", [cable_py])

    url = _module_constant(source, "OFFICIAL_URL")
    if not url:
        problems.append("app/cable.py: нет OFFICIAL_URL")
    else:
        if not url.startswith("https://"):
            problems.append(f"OFFICIAL_URL не https: {url}")
        if "vb-audio.com" not in url:
            problems.append(f"OFFICIAL_URL не с vb-audio.com: {url}")
        if re.search(r"latest|/master/|/main/", url, re.I):
            problems.append(f"OFFICIAL_URL изменяемый: {url}")

    models = _load_json(MT_LICENSES).get("models") or {}
    unpinned = [repo for repo, info in models.items()
                if not str((info or {}).get("sha") or "").strip()]
    if unpinned:
        problems.append(
            f"без commit SHA в mt_licenses.json: {_human(unpinned)}")
    if problems:
        return chk.fail("; ".join(problems), [cable_py, MT_LICENSES])
    return chk.pass_(
        f"{url.rsplit('/', 1)[-1]}; моделей с SHA: {len(models)}")


def check_checksums(cable_py: str = CABLE_PY) -> Check:
    """У каждой закреплённой загрузки есть контрольная сумма."""
    chk = Check("checksums", "контрольные суммы есть и валидны")
    problems: list[str] = []
    try:
        with open(cable_py, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        return chk.fail(f"не читается {cable_py}: {exc}", [cable_py])

    sha = _module_constant(source, "PINNED_SHA256")
    size = _module_constant(source, "PINNED_SIZE")
    if not HEX64.match(sha):
        problems.append(f"PINNED_SHA256 не SHA-256: {sha!r}")
    if not size.isdigit() or int(size) < 100_000:
        problems.append(f"PINNED_SIZE подозрительный: {size!r}")

    models = _load_json(MT_LICENSES).get("models") or {}
    bad = [repo for repo, info in models.items()
           if not HEX40.match(str((info or {}).get("sha") or ""))]
    if bad:
        problems.append(f"некорректный SHA у моделей: {_human(bad)}")
    if problems:
        return chk.fail("; ".join(problems), [cable_py, MT_LICENSES])
    return chk.pass_(
        f"VB-CABLE: {int(size)} Б, {sha[:12]}…; моделей с SHA-1: {len(models)}")


def run(dist: str) -> list[Check]:
    checks = [
        check_qt_gpl(dist),
        check_piper(dist),
        check_xtts(dist),
        check_vb_cable(dist),
        check_notices(dist),
        check_models(),
        check_pinned_downloads(),
        check_checksums(),
    ]
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Лицензионный гейт собранного дистрибутива Auraloom")
    parser.add_argument("--dist", required=True,
                        help="папка ONEDIR-сборки (та, где Auraloom.exe)")
    parser.add_argument("--json", action="store_true", help="вывод JSON-ом")
    args = parser.parse_args(argv)

    dist = os.path.abspath(args.dist)
    if not os.path.isdir(dist):
        print(f"нет папки сборки: {dist}")
        return 2
    checks = run(dist)
    ok = all(chk.ok for chk in checks)

    if args.json:
        print(json.dumps({"dist": dist, "ok": ok,
                          "checks": [c.as_dict() for c in checks]},
                         ensure_ascii=False, indent=2))
    else:
        print(f"сборка: {dist}")
        for chk in checks:
            mark = "PASS" if chk.ok else "FAIL"
            print(f"[{mark}] {chk.id}: {chk.title} — {chk.detail}")
        passed = sum(1 for chk in checks if chk.ok)
        print(f"GATE: {'PASS' if ok else 'FAIL'} ({passed}/{len(checks)})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
