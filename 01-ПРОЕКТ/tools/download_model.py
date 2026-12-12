"""Загрузчик одной модели в кэш HuggingFace (отдельный процесс).

Запускается движком как дочерний процесс, чтобы загрузку можно было
отменить (terminate) и чтобы тяжёлый сетевой код не блокировал IPC.
HuggingFace сам проверяет контрольные суммы файлов (LFS sha256) и
докачивает недокачанное при следующем запуске.

Протокол прогресса — построчный JSON в stdout (по строке на событие):

    {"event": "total",    "repo": ..., "total_bytes": N}
    {"event": "progress", "mb": 12.3, "total_mb": 2300.0, "percent": 0}
    {"event": "done",     "repo": ..., "path": ..., "mb": ...}

Раньше прогресс шёл только полосами tqdm в stderr, а движок читал
stderr лишь после завершения: буфер pipe (64 КБ) заполнялся, и загрузка
на большой модели вставала навсегда — без ошибки и без прогресса.

    python download_model.py --repo Helsinki-NLP/opus-mt-en-ru
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# Полосы tqdm пишут десятки килобайт в stderr. Дочерний процесс не должен
# зависеть от того, читает ли родитель его stderr: прогресс идёт JSON-ом.
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

import release_policy  # noqa: E402


def _emit(payload: dict) -> None:
    try:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass


def _hub_dir(explicit: str) -> str:
    """Тот же кэш, что видят движок и реестр моделей."""
    if explicit:
        return os.path.expanduser(os.path.expandvars(explicit))
    try:
        import model_paths
        return model_paths.hf_hub_dir()
    except Exception:  # noqa: BLE001
        pass
    for key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        value = os.environ.get(key)
        if value and value.strip():
            return os.path.expanduser(os.path.expandvars(value.strip()))
    home = os.environ.get("HF_HOME")
    if home and home.strip():
        return os.path.join(os.path.expanduser(os.path.expandvars(
            home.strip())), "hub")
    return os.path.expanduser(os.path.join("~", ".cache", "huggingface",
                                           "hub"))


def _repo_dir(hub: str, repo: str) -> str:
    return os.path.join(hub, "models--" + repo.replace("/", "--"))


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


def _dir_mb(path: str) -> float:
    seen: set = set()
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            total += _real_size(os.path.join(root, name), seen)
    return total / (1024.0 * 1024.0)


def _remote_bytes(repo: str, revision: str) -> int:
    """Ожидаемый объём модели с Hub (0 — если узнать не удалось)."""
    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(repo, revision=revision,
                                  files_metadata=True)
        total = 0
        for sibling in (info.siblings or []):
            total += int(getattr(sibling, "size", 0) or 0)
        return total
    except Exception:  # noqa: BLE001 — размер необязателен
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--revision", default="main")
    ap.add_argument("--cache-dir", default="")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if "XTTS-v2" in args.repo and not release_policy.cpml_accepted(
            os.environ.get("AURALOOM_WORKSPACE")):
        print("XTTS-v2: сначала примите CPML в Auraloom → «Модели»",
              file=sys.stderr)
        return 3
    try:
        from huggingface_hub import snapshot_download
    except Exception as exc:  # noqa: BLE001
        print(f"нет huggingface_hub: {exc}", file=sys.stderr)
        return 2

    hub = _hub_dir(args.cache_dir)
    os.environ.setdefault("HF_HUB_CACHE", hub)
    repo_dir = _repo_dir(hub, args.repo)
    total_bytes = _remote_bytes(args.repo, args.revision)
    _emit({"event": "total", "repo": args.repo, "total_bytes": total_bytes})

    result: dict = {}

    def worker() -> None:
        try:
            result["path"] = snapshot_download(
                args.repo, revision=args.revision, cache_dir=hub,
                max_workers=4, force_download=bool(args.force))
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"{type(exc).__name__}: {exc}"

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    last_mb = -1.0
    last_time = time.time()
    while thread.is_alive():
        now = time.time()
        mb = _dir_mb(repo_dir)
        total_mb = total_bytes / (1024.0 * 1024.0)
        percent = int(min(99, mb * 100.0 / total_mb)) if total_mb else 0
        dt = max(0.001, now - last_time)
        speed = max(0.0, (mb - last_mb) / dt) if last_mb >= 0 else 0.0
        eta = ((total_mb - mb) / speed) if speed > 0 and total_mb > mb else 0.0
        if round(mb, 1) != round(last_mb, 1) or last_mb < 0:
            _emit({"event": "progress", "repo": args.repo,
                   "mb": round(mb, 1), "total_mb": round(total_mb, 1),
                   "percent": percent,
                   "speed_mbps": round(speed, 2),
                   "eta_sec": int(eta)})
            last_mb = mb
            last_time = now
        time.sleep(0.5)
    thread.join()

    if result.get("error"):
        print(f"ошибка загрузки {args.repo}: {result['error']}",
              file=sys.stderr)
        return 1
    path = result.get("path") or ""
    _emit({"event": "done", "repo": args.repo, "path": path,
           "mb": round(_dir_mb(repo_dir), 1)})
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
