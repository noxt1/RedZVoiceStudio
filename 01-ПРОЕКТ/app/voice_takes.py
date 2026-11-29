"""Хранение дублей голоса по сессиям и датам.

Раньше каждая подсказка писалась в один фиксированный файл
`take_01.wav … take_18.wav`: повторная запись затирала предыдущий дубль,
и сравнить варианты было невозможно.

Теперь запись попадает в

    voice_samples/YYYY-MM-DD/session-HH-MM-SS/prompt_01_take_02.wav

а рядом лежит `manifest.json` с датой, временем, номером подсказки,
её текстом и длительностью. Старые плоские файлы (`take_NN.wav`,
`pNN_take_*.wav`) не переименовываются и не удаляются: они читаются
наравне с новыми, метаданные для них берутся из имени и mtime.

Модуль без Qt и без звука: путь/манифест/обнаружение — чистая логика,
её удобно проверять тестами.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime

MANIFEST = "manifest.json"
_DATE_DIR = "%Y-%m-%d"
_SESSION = "session-%H-%M-%S"

_TAKE_RE = re.compile(r"prompt_(\d{1,2})_take_(\d{1,3})\.wav$", re.I)
_LEGACY_TAKE_RE = re.compile(r"take_(\d{1,2})\.wav$", re.I)
_LEGACY_P_RE = re.compile(r"p(\d{1,2})_take_(\d{1,3})\.wav$", re.I)


def session_dir(samples_dir: str, now: datetime | None = None) -> str:
    """Каталог текущей сессии: <samples>/<дата>/session-<время>."""
    now = now or datetime.now()
    return os.path.join(samples_dir, now.strftime(_DATE_DIR),
                        now.strftime(_SESSION))


def new_take_path(samples_dir: str, prompt_index: int,
                  now: datetime | None = None) -> str:
    """Свободный путь для нового дубля: ничего не перезаписывается.

    Номер дубля — следующий свободный внутри этой сессии; если файл с
    таким именем всё же существует, номер увеличивается до свободного.
    """
    folder = session_dir(samples_dir, now)
    os.makedirs(folder, exist_ok=True)
    take = 1
    while True:
        path = os.path.join(folder, "prompt_%02d_take_%02d.wav"
                            % (prompt_index + 1, take))
        if not os.path.exists(path):
            return path
        take += 1


def append_manifest(take_path: str, prompt_index: int, prompt_text: str,
                    duration: float, now: datetime | None = None) -> None:
    """Дописать запись в manifest.json сессии (создаётся при первом дубле)."""
    folder = os.path.dirname(take_path)
    now = now or datetime.now()
    path = os.path.join(folder, MANIFEST)
    data = {"session": os.path.basename(folder),
            "date": os.path.basename(os.path.dirname(folder)),
            "takes": []}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data.update(loaded)
                data.setdefault("takes", [])
        except Exception:  # noqa: BLE001 — битый манифест не должен мешать
            pass
    data["takes"].append({
        "file": os.path.basename(take_path),
        "prompt_index": int(prompt_index),
        "prompt_text": str(prompt_text or ""),
        "duration": round(float(duration or 0.0), 3),
        "recorded_at": now.isoformat(timespec="seconds"),
    })
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


def remove_manifest_entry(take_path: str) -> None:
    """Убрать запись об удалённом дубле, не трогая остальные."""
    folder = os.path.dirname(take_path)
    path = os.path.join(folder, MANIFEST)
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        takes = [t for t in (data.get("takes") or [])
                 if t.get("file") != os.path.basename(take_path)]
        data["takes"] = takes
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


def _read_manifest(folder: str) -> dict:
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _index_from_name(name: str) -> tuple[int, int]:
    """(номер подсказки с 0, номер дубля) из имени файла; (-1, 0) — нет."""
    low = name.lower()
    m = _TAKE_RE.search(low) or _LEGACY_P_RE.search(low)
    if m:
        return int(m.group(1)) - 1, int(m.group(2))
    m = _LEGACY_TAKE_RE.search(low)
    if m:
        return int(m.group(1)) - 1, 1
    return -1, 0


def iter_wavs(samples_dir: str):
    """Все WAV в voice_samples, включая вложенные сессии (без дублей)."""
    if not os.path.isdir(samples_dir):
        return
    for root, dirs, files in os.walk(samples_dir):
        dirs.sort()
        for name in sorted(files):
            if name.lower().endswith(".wav"):
                yield os.path.join(root, name)


def describe(samples_dir: str, path: str) -> dict:
    """Метаданные одного дубля: дата/время/сессия/номер/текст/дубль."""
    rel = os.path.relpath(path, samples_dir)
    parts = rel.split(os.sep)
    if len(parts) >= 3:
        date, session = parts[0], parts[1]
    elif len(parts) == 2:
        date, session = parts[0], ""
    else:
        date, session = "", ""
    index, take = _index_from_name(os.path.basename(path))
    meta = {}
    if session:
        folder = os.path.dirname(path)
        for entry in (_read_manifest(folder).get("takes") or []):
            if entry.get("file") == os.path.basename(path):
                meta = entry
                break
    recorded = str(meta.get("recorded_at") or "")
    if not recorded:
        try:
            recorded = datetime.fromtimestamp(
                os.path.getmtime(path)).isoformat(timespec="seconds")
        except Exception:  # noqa: BLE001
            recorded = ""
    if not date and recorded:
        date = recorded[:10]
    return {
        "path": path,
        "name": os.path.basename(path),
        "index": int(meta.get("prompt_index", index)),
        "take": take,
        "date": date,
        "session": session,
        "recorded_at": recorded,
        "time": recorded[11:19] if len(recorded) >= 19 else "",
        "text": str(meta.get("prompt_text") or ""),
        "duration": float(meta.get("duration") or 0.0),
        "has_metadata": bool(meta),
    }


def discover(samples_dir: str) -> list[dict]:
    """Все дубли, новые сначала; внутри — по номеру подсказки и дубля."""
    rows = [describe(samples_dir, path) for path in iter_wavs(samples_dir)]
    rows.sort(key=lambda r: (r["recorded_at"], r["index"], r["take"]),
              reverse=True)
    return rows
