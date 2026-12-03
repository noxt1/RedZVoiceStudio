"""Политика хранения сборок Auraloom: BUILD → STAGING → VERIFY → ROTATE → CURRENT.

Локально разрешены ровно две полные версии и одна временная:

    CURRENT   — последняя проверенная сборка;
    PREVIOUS  — ровно одно поколение назад, для отката;
    STAGING   — временный каталог текущей сборки (удаляется/переименовывается
                при ротации).

Каталоги называются стабильно, без дат и номеров спринтов:

    05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current
    05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Previous
    05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/.Auraloom-staging

Ротация меняет местами только каталоги и никогда не запускается, если
проверка staging не прошла: при ошибке CURRENT и PREVIOUS остаются как были.
Всё, что старше PREVIOUS, удаляется. Датированные локальные архивы постоянной
практикой не являются; страховочная облачная копия рабочим архивом не служит.

Комплекты (05-) ротируются через `rotate_kit`; ONEDIR-бандлы (03-) — через
`promote_bundle` (бандл — сборочный вход, второй копии не хранится).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
KITS = os.path.join(REPO, "05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ")

CURRENT_NAME = "Auraloom-Current"
PREVIOUS_NAME = "Auraloom-Previous"
STAGING_NAME = ".Auraloom-staging"
STATE_NAME = ".retention-state.json"
TRASH_NAME = ".retention-trash"

POLICY = "CURRENT + PREVIOUS + STAGING; старше PREVIOUS локально не хранится"


class RetentionError(RuntimeError):
    """Ротация невозможна; CURRENT и PREVIOUS при этом не тронуты."""


def log(message: str) -> None:
    print(f"[retention] {message}", flush=True)


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: str) -> str:
    """Путь относительно корня репозитория, если он внутри него."""
    try:
        rel = os.path.relpath(path, REPO)
    except ValueError:
        return path
    if rel.startswith(".."):
        return path
    return rel.replace(os.sep, "/")


def _abs(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(REPO, path)


# --------------------------------------------------------------------------
# Проверка артефактов
# --------------------------------------------------------------------------
def verify_kit(kit: str) -> dict:
    """Проверить комплект по SHA256SUMS.txt и manifest.json.

    Ничего не меняет: используется до ротации, поэтому любая ошибка означает
    «staging не годится», а CURRENT/PREVIOUS остаются нетронутыми.
    """
    kit = os.path.abspath(kit)
    if not os.path.isdir(kit):
        raise RetentionError(f"нет каталога комплекта: {kit}")
    manifest_path = os.path.join(kit, "payload", "manifest.json")
    sums_path = os.path.join(kit, "SHA256SUMS.txt")
    for path in (manifest_path, sums_path):
        if not os.path.isfile(path):
            raise RetentionError(f"в комплекте нет {os.path.basename(path)}: {kit}")
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError) as exc:
        raise RetentionError(f"manifest.json не читается: {exc}") from exc

    total = 0
    checked = 0
    with open(sums_path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                raise RetentionError(f"строка SHA256SUMS.txt не разобрана: {line!r}")
            digest, rel = parts[0].lower(), parts[1].strip()
            path = os.path.join(kit, *rel.replace("\\", "/").split("/"))
            if not os.path.isfile(path):
                raise RetentionError(f"в комплекте нет файла из SHA256SUMS: {rel}")
            if os.path.getsize(path) == 0:
                raise RetentionError(f"пустой файл в комплекте: {rel}")
            if sha256_file(path) != digest:
                raise RetentionError(f"SHA-256 не совпал: {rel}")
            checked += 1
            total += os.path.getsize(path)

    app = (manifest.get("app") or {}).get("sha256", "")
    engine = (manifest.get("engine") or {}).get("sha256", "")
    for key, expected in (("app", app), ("engine", engine)):
        if not expected:
            raise RetentionError(f"в манифесте нет SHA-256 для {key}")
        name = (manifest.get(key) or {}).get("name") or f"{key}.zip"
        path = os.path.join(kit, "payload", name)
        if not os.path.isfile(path):
            raise RetentionError(f"в комплекте нет payload/{name}")
        if sha256_file(path) != expected:
            raise RetentionError(f"payload/{name} не совпадает с манифестом")

    return {
        "version": manifest.get("version", ""),
        "built": manifest.get("built", ""),
        "app_sha256": app,
        "engine_sha256": engine,
        "files": checked,
        "bytes": total,
    }


def verify_bundle(bundle: str) -> dict:
    """Проверить ONEDIR-бандл: exe, портативный Python и torch."""
    bundle = os.path.abspath(bundle)
    if not os.path.isdir(bundle):
        raise RetentionError(f"нет каталога бандла: {bundle}")
    exe = os.path.join(bundle, "Auraloom.exe")
    engine = os.path.join(bundle, "engine")
    for path in (exe,
                 os.path.join(engine, "python", "python.exe"),
                 os.path.join(engine, "Lib", "site-packages", "torch")):
        if not os.path.exists(path):
            raise RetentionError(f"в бандле нет {os.path.relpath(path, bundle)}")
    return {"version": "", "exe_sha256": sha256_file(exe)}


# --------------------------------------------------------------------------
# Состояние
# --------------------------------------------------------------------------
def state_path(root: str) -> str:
    return os.path.join(root, STATE_NAME)


def read_state(root: str) -> dict:
    path = state_path(root)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise RetentionError(f"состояние ротации не читается: {path}: {exc}") from exc


def write_state(root: str, state: dict) -> str:
    state = dict(state)
    state["policy"] = POLICY
    state["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    path = state_path(root)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def _slot(root: str, name: str) -> str:
    return os.path.join(root, name)


def _current_dir(root: str, state: dict) -> str:
    entry = state.get("current") or {}
    if entry.get("path"):
        return _abs(entry["path"])
    return _slot(root, CURRENT_NAME)


def _previous_dir(root: str, state: dict) -> str:
    entry = state.get("previous") or {}
    if entry.get("path"):
        return _abs(entry["path"])
    return _slot(root, PREVIOUS_NAME)


# --------------------------------------------------------------------------
# Ротация
# --------------------------------------------------------------------------
def _rotate_dirs(staging: str, current: str, previous: str) -> None:
    """Переставить staging → current, current → previous, previous → удалить.

    Сначала старое PREVIOUS уезжает в корзину, затем CURRENT становится
    PREVIOUS, затем staging — CURRENT. Если любой шаг падает, выполняется
    обратная перестановка, а корзина возвращается на место.
    """
    trash = os.path.join(os.path.dirname(current), TRASH_NAME)
    if os.path.exists(trash):
        shutil.rmtree(trash)
    moved_previous = False
    moved_current = False
    try:
        if os.path.exists(previous) and os.path.abspath(previous) != os.path.abspath(current):
            os.replace(previous, trash)
            moved_previous = True
        if os.path.exists(current):
            os.replace(current, previous)
            moved_current = True
        os.replace(staging, current)
    except OSError as exc:
        try:
            if moved_current and os.path.exists(previous) and not os.path.exists(current):
                os.replace(previous, current)
            if moved_previous and os.path.exists(trash) and not os.path.exists(previous):
                os.replace(trash, previous)
        except OSError as rollback_exc:  # pragma: no cover - двойной сбой
            raise RetentionError(
                f"ротация не удалась и откат не удался: {exc}; {rollback_exc}"
            ) from exc
        raise RetentionError(f"ротация не удалась, состояние восстановлено: {exc}") from exc
    if os.path.exists(trash):
        shutil.rmtree(trash)


def _unaccounted(root: str) -> list[str]:
    """Каталоги версий, не описанные состоянием (страховка от накопления)."""
    known = {CURRENT_NAME, PREVIOUS_NAME, STAGING_NAME, TRASH_NAME}
    if not os.path.isdir(root):
        return []
    return sorted(
        name for name in os.listdir(root)
        if os.path.isdir(os.path.join(root, name))
        and not name.startswith(".")
        and name not in known
    )


def rotate_kit(root: str, staging: str, *, force: bool = False) -> dict:
    """Проверить staging и сделать его CURRENT, сдвинув поколения."""
    root = os.path.abspath(root)
    staging = os.path.abspath(staging)
    state = read_state(root)
    frozen = state.get("frozen")
    if frozen and not force:
        raise RetentionError(
            f"CURRENT заморожен ({frozen}); ротация не выполняется. "
            "Сначала закройте приёмку, затем `build_retention.py unfreeze`."
        )
    extra = _unaccounted(root)
    if extra and not state:
        raise RetentionError(
            "в каталоге есть версии, не описанные состоянием: "
            + ", ".join(extra)
            + "; выполните `build_retention.py adopt --current <каталог>`."
        )
    info = verify_kit(staging)  # до любых перемещений
    current = _slot(root, CURRENT_NAME)
    previous = _slot(root, PREVIOUS_NAME)
    adopted = _current_dir(root, state)
    if not force and os.path.abspath(staging) == os.path.abspath(adopted):
        raise RetentionError("staging и CURRENT — один каталог")

    old_info = dict(state.get("current") or {})
    previous_info = None
    if os.path.isdir(adopted):
        previous_info = old_info or {"path": _rel(adopted)}
        previous_info["path"] = _rel(previous)

    # Временный каталог из adopt (например, датированный) переименовывается
    # в стабильный CURRENT. Иначе новая версия унаследовала бы старое имя,
    # а каталоги продолжали бы накапливать даты.
    normalized = False
    if os.path.abspath(adopted) != os.path.abspath(current) \
            and os.path.isdir(adopted):
        if os.path.exists(current):
            raise RetentionError(
                f"есть и {CURRENT_NAME}, и {os.path.basename(adopted)}; "
                "уберите лишний каталог вручную")
        try:
            os.replace(adopted, current)
            normalized = True
        except OSError as exc:
            raise RetentionError(f"не удалось нормализовать CURRENT: {exc}") from exc

    try:
        _rotate_dirs(staging, current, previous)
    except RetentionError:
        if normalized and os.path.isdir(current) and not os.path.exists(adopted):
            os.replace(current, adopted)
        raise

    state.clear()
    state["current"] = dict(info, path=_rel(current))
    state["previous"] = previous_info
    state["staging"] = _rel(_slot(root, STAGING_NAME))
    write_state(root, state)
    log(f"CURRENT: {_rel(current)} ({info['version']})")
    if previous_info:
        log(f"PREVIOUS: {previous_info['path']} ({previous_info.get('version', '?')})")
    log("старшее поколение удалено")
    return state


def promote_bundle(staging: str, current: str) -> dict:
    """Проверить бандл и заменить CURRENT, не оставляя второй копии.

    ONEDIR-бандл — сборочный вход, а не релизная версия: откат обеспечивает
    kit-PREVIOUS, поэтому старое поколение бандла удаляется, а не копится.
    """
    staging = os.path.abspath(staging)
    current = os.path.abspath(current)
    if staging == current:
        raise RetentionError("staging и CURRENT — один каталог")
    info = verify_bundle(staging)
    trash = os.path.join(os.path.dirname(current), TRASH_NAME)
    if os.path.exists(trash):
        shutil.rmtree(trash)
    try:
        if os.path.exists(current):
            os.replace(current, trash)
        os.replace(staging, current)
    except OSError as exc:
        try:
            if os.path.exists(trash) and not os.path.exists(current):
                os.replace(trash, current)
        except OSError as rollback_exc:  # pragma: no cover - двойной сбой
            raise RetentionError(
                f"бандл не заменён и откат не удался: {exc}; {rollback_exc}"
            ) from exc
        raise RetentionError(f"бандл не заменён, состояние восстановлено: {exc}") from exc
    if os.path.exists(trash):
        shutil.rmtree(trash)
    parent = os.path.dirname(staging)
    if (os.path.isdir(parent) and not os.listdir(parent)
            and os.path.abspath(parent) != os.path.dirname(current)):
        os.rmdir(parent)
    log(f"бандл CURRENT: {current}")
    return info


def adopt(root: str, current: str, frozen: str = "") -> dict:
    """Зафиксировать существующий каталог как CURRENT, ничего не перемещая.

    Нужен один раз при переходе на политику: переданный тестеру комплект
    остаётся на месте до получения отчёта.
    """
    root = os.path.abspath(root)
    current = os.path.abspath(current)
    info = verify_kit(current)
    state = {
        "current": dict(info, path=_rel(current)),
        "previous": None,
        "staging": _rel(_slot(root, STAGING_NAME)),
    }
    if frozen:
        state["frozen"] = frozen
    write_state(root, state)
    log(f"принят CURRENT: {_rel(current)} ({info['version']})")
    return state


def unfreeze(root: str) -> dict:
    root = os.path.abspath(root)
    state = read_state(root)
    if not state.get("frozen"):
        log("CURRENT не заморожен")
        return state
    state.pop("frozen", None)
    write_state(root, state)
    log("заморозка снята: следующая успешная сборка выполнит ротацию")
    return state


def status(root: str) -> dict:
    root = os.path.abspath(root)
    state = read_state(root)
    if not state:
        log(f"состояние не задано: {state_path(root)}")
        for name in _unaccounted(root):
            log(f"  неучтённый каталог: {name}")
        return {}
    for slot in ("previous", "current"):
        entry = state.get(slot)
        if not entry:
            log(f"{slot.upper()}: —")
            continue
        path = _abs(entry["path"])
        size = 0
        for base, _dirs, files in os.walk(path):
            for name in files:
                try:
                    size += os.path.getsize(os.path.join(base, name))
                except OSError:
                    pass
        log(f"{slot.upper()}: {entry['path']} ({entry.get('version', '?')}, "
            f"{size / 1024 ** 3:.2f} ГиБ)")
    if state.get("frozen"):
        log(f"ЗАМОРОЖЕН: {state['frozen']}")
    return state


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=KITS, help="каталог версий (по умолчанию 05-)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="показать CURRENT/PREVIOUS")
    ver = sub.add_parser("verify", help="проверить комплект, ничего не меняя")
    ver.add_argument("--kit", required=True)
    rot = sub.add_parser("rotate", help="проверить staging и выполнить ротацию")
    rot.add_argument("--staging", required=True)
    rot.add_argument("--force", action="store_true", help="игнорировать заморозку")
    adopt_p = sub.add_parser("adopt", help="зафиксировать существующий CURRENT")
    adopt_p.add_argument("--current", required=True)
    adopt_p.add_argument("--frozen", default="")
    sub.add_parser("unfreeze", help="снять заморозку CURRENT")
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            status(args.root)
        elif args.command == "verify":
            info = verify_kit(args.kit)
            log(f"OK: {info['version']}, {info['files']} файлов, "
                f"{info['bytes'] / 1024 ** 2:.0f} МБ")
        elif args.command == "rotate":
            rotate_kit(args.root, args.staging, force=args.force)
        elif args.command == "adopt":
            adopt(args.root, args.current, args.frozen)
        elif args.command == "unfreeze":
            unfreeze(args.root)
    except RetentionError as exc:
        log(f"ОШИБКА: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
