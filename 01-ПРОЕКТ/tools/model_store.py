"""Инвентаризация и обслуживание единого store моделей.

Store один: ``AURALOOM_MODEL_HOME`` (по умолчанию ``<проект>\\.local\\models``,
в собранном приложении ``%LOCALAPPDATA%\\Auraloom\\models``). Внутри —
стандартный HF-кэш ``hub``. Скрипт ничего не качает и не меняет ревизию
``refs/main``.

    python tools/model_store.py report
    python tools/model_store.py dedupe            # только показывает
    python tools/model_store.py dedupe --apply    # удаляет лишние снапшоты

Правило dedupe: на репозиторий остаётся рабочий снапшот (``refs/main``) и
закреплённые в коде ревизии (``tts_backends.PINNED_REVISIONS``). Остальные
снапшоты — старые ревизии; они воспроизводимы с апстрима по SHA и удаляются
только после проверки, что рабочий снапшот полный.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import model_paths  # noqa: E402


def _real_size(path: str, seen: set) -> int:
    try:
        real = os.path.realpath(path)
        st = os.stat(real)
    except OSError:
        return 0
    if not os.path.isfile(real):
        return 0
    key = (st.st_dev, st.st_ino) if getattr(st, "st_ino", 0) else real
    if key in seen:
        return 0
    seen.add(key)
    return int(st.st_size)


def dir_bytes(path: str) -> int:
    seen: set = set()
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            total += _real_size(os.path.join(root, name), seen)
    return total


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _pinned() -> dict:
    try:
        import tts_backends
        return dict(getattr(tts_backends, "PINNED_REVISIONS", {}) or {})
    except Exception:  # noqa: BLE001
        return {}


def _complete(folder: str) -> bool:
    try:
        import model_registry
        return bool(model_registry.snapshot_complete(folder))
    except Exception:  # noqa: BLE001
        names = set(os.listdir(folder)) if os.path.isdir(folder) else set()
        return "config.json" in names


def _roles() -> dict:
    """repo -> (role, consumers) из каталога моделей."""
    out: dict = {}
    try:
        import model_registry as mreg
        for item in mreg.catalog():
            repos = [item.get("repo")] + list(item.get("extra_repos") or [])
            for repo in repos:
                if not repo:
                    continue
                role, users = out.get(repo, (item.get("type", "?"), set()))
                users.add(item.get("id", repo))
                out[repo] = (role, users)
    except Exception:  # noqa: BLE001
        pass
    return out


def inventory() -> list[dict]:
    hub = model_paths.hf_hub_dir()
    roles = _roles()
    pinned = _pinned()
    rows: list[dict] = []
    if not os.path.isdir(hub):
        return rows
    for name in sorted(os.listdir(hub)):
        if not name.startswith("models--"):
            continue
        base = os.path.join(hub, name)
        # точное имя: все разделители "--" были заменой "/"
        repo = name[len("models--"):].replace("--", "/")
        main = _read(os.path.join(base, "refs", "main"))
        snaps_dir = os.path.join(base, "snapshots")
        snaps = sorted(os.listdir(snaps_dir)) if os.path.isdir(snaps_dir) else []
        role, users = roles.get(repo, ("unclassified", set()))
        for rev in snaps:
            folder = os.path.join(snaps_dir, rev)
            if rev == main:
                state = "ACTIVE"
            elif rev == pinned.get(repo):
                state = "PINNED"
            elif _complete(folder):
                state = "FALLBACK-OBSOLETE"
            else:
                state = "INCOMPLETE"
            rows.append({
                "id": repo,
                "revision": rev,
                "role": role,
                "path": folder,
                "state": state,
                "bytes": dir_bytes(folder),
                "consumers": sorted(users),
            })
    return rows


def dedupe(apply: bool) -> dict:
    """Оставить рабочий и закреплённый снапшот, остальные удалить.

    Использует huggingface_hub.scan_cache_dir: она корректно считает
    ревизии, их refs и blobs, а удаление ревизии заодно убирает осиротевшие
    blob-файлы (ручное удаление папки snapshot оставляло бы мусор).
    """
    hub = model_paths.hf_hub_dir()
    pinned = _pinned()
    removed, kept, skipped = [], [], []
    try:
        from huggingface_hub import scan_cache_dir
        cache = scan_cache_dir(hub)
    except Exception as exc:  # noqa: BLE001
        return {"kept": [], "removed": [], "skipped": [("", "", str(exc))],
                "apply": apply}
    doomed: list[str] = []
    for repo in cache.repos:
        keep = set()
        for rev in repo.revisions:
            if "main" in rev.refs or rev.commit_hash == pinned.get(repo.repo_id):
                keep.add(rev.commit_hash)
                kept.append({"id": repo.repo_id, "revision": rev.commit_hash,
                             "bytes": rev.size_on_disk})
        if not keep:
            skipped.append((repo.repo_id, "",
                            "нет рабочей или закреплённой ревизии"))
            continue
        for rev in repo.revisions:
            if rev.commit_hash in keep:
                continue
            removed.append({"id": repo.repo_id,
                            "revision": rev.commit_hash,
                            "bytes": rev.size_on_disk})
            doomed.append(rev.commit_hash)
    for warning in getattr(cache, "warnings", []) or []:
        skipped.append((getattr(warning, "repo_id", ""), "",
                        str(getattr(warning, "msg", warning))))
    if apply and doomed:
        strategy = cache.delete_revisions(*doomed)
        strategy.execute()
    return {"kept": kept, "removed": removed, "skipped": skipped,
            "apply": apply}


def prune_orphan_blobs(apply: bool) -> list[dict]:
    """Удалить blob-файлы, на которые не ссылается ни один снапшот.

    Нужно после ручного удаления снапшотов: scan_cache_dir считает такие
    blobs «detached» и сам их не убирает. Ссылки собираются по всем
    оставшимся снапшотам репозитория (симлинки и обычные файлы).
    """
    hub = model_paths.hf_hub_dir()
    out: list[dict] = []
    if not os.path.isdir(hub):
        return out
    for name in sorted(os.listdir(hub)):
        base = os.path.join(hub, name)
        blobs = os.path.join(base, "blobs")
        snaps = os.path.join(base, "snapshots")
        if not os.path.isdir(blobs):
            continue
        referenced: set = set()
        for root, _dirs, files in os.walk(snaps):
            for fname in files:
                path = os.path.join(root, fname)
                referenced.add(os.path.normcase(os.path.realpath(path)))
                referenced.add(os.path.normcase(os.path.abspath(path)))
        for blob in os.listdir(blobs):
            path = os.path.join(blobs, blob)
            if not os.path.isfile(path):
                continue
            if os.path.normcase(os.path.abspath(path)) in referenced:
                continue
            size = os.path.getsize(path)
            entry = {"id": name[len("models--"):].replace("--", "/"),
                     "blob": blob, "bytes": size}
            if apply:
                try:
                    os.remove(path)
                except OSError as exc:
                    entry["error"] = str(exc)
                    out.append(entry)
                    continue
            out.append(entry)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("report", "dedupe", "prune-blobs"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    model_paths.apply_env()  # дочерние процессы увидят тот же store
    if args.action == "report":
        data = {"store": model_paths.model_home(),
                "hub": model_paths.hf_hub_dir(),
                "models": inventory()}
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        print(f"store: {data['store']}")
        print(f"hub:   {data['hub']}")
        for row in data["models"]:
            print(f"{row['id']:<55} {row['revision'][:12]}  "
                  f"{row['role']:<6} {row['state']:<17} "
                  f"{row['bytes'] / 2**30:7.2f} GiB")
        return 0
    if args.action == "prune-blobs":
        rows = prune_orphan_blobs(args.apply)
        total = sum(item["bytes"] for item in rows)
        verb = "удалено" if args.apply else "будет удалено (dry-run)"
        print(f"{verb}: {len(rows)} blob-файлов, {total / 2**30:.2f} GiB")
        for item in rows:
            print(f"  {item['id']} {item['blob'][:16]} "
                  f"{item['bytes'] / 2**30:.2f} GiB")
        return 0
    result = dedupe(args.apply)
    total = sum(item["bytes"] for item in result["removed"])
    verb = "удалено" if args.apply else "будет удалено (dry-run)"
    print(f"{verb}: {len(result['removed'])} снапшотов, "
          f"{total / 2**30:.2f} GiB")
    for item in result["removed"]:
        print(f"  {item['id']} @ {item['revision'][:12]} "
              f"{item['bytes'] / 2**30:.2f} GiB")
    for repo, rev, reason in result["skipped"]:
        print(f"  ПРОПУЩЕНО {repo} @ {rev[:12]}: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
