"""Listening pack discovery and validation.

Blind boundary: this module is the only one that reads the key (the
Prefix/Baseline mapping). The listening UI receives pair texts and absolute
WAV paths only. Modes are exposed solely through :meth:`Pack.reveal_rows`,
which the report module calls after the listener explicitly confirmed the
reveal.

Everything here is read-only: the pack, the key and the manifest are never
written, moved or re-encoded.
"""

from __future__ import annotations

import csv
import hashlib
import os
import re
import wave
from dataclasses import dataclass, field

# Fixed identity of the Stage 3.1 listening pack used for this test round.
# The manifest file itself has this SHA-256 (it is also recorded in
# STAGE3_1_SHA256_MANIFEST.txt on B:).
EXPECTED_MANIFEST_SHA256 = (
    "297690d7772c9a97defa1cb2306a105edb9f525aa5ba8814dcd89f07ecc945ef"
)
DEFAULT_BASE_DIR = r"B:\Auraloom-BuildWork\tmp\stage3-1-t7"
DEFAULT_PACK_DIR = os.path.join(DEFAULT_BASE_DIR, "listening_pack")
DEFAULT_MANIFEST = os.path.join(DEFAULT_BASE_DIR, "listening_pack_sha256.txt")
DEFAULT_KEY = os.path.join(DEFAULT_BASE_DIR, "listening_key.csv")
DEFAULT_RESULTS_DIR = os.path.join(DEFAULT_BASE_DIR, "listening_results")

PAIR_HEADER = ("pair", "file_X", "file_Y")
KEY_HEADER = ("pair", "file_id", "slot", "mode", "phrase_id", "text")
_FILE_ID_RE = re.compile(r"^[0-9a-f]{8}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class PackError(Exception):
    """A pack/key problem with a message safe to show to the listener."""

    def __init__(self, user_message: str, detail: str = ""):
        super().__init__(user_message if not detail else f"{user_message} ({detail})")
        self.user_message = user_message
        self.detail = detail


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256_manifest(path: str) -> dict[str, str]:
    """Parse ``<sha256>  <name>`` lines; reject duplicates and bad lines."""
    entries: dict[str, str] = {}
    with open(path, encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2 or not _SHA256_RE.match(parts[0]):
                raise PackError(
                    "Файл контрольных сумм пакета повреждён.",
                    f"{os.path.basename(path)}:{lineno}",
                )
            digest, name = parts[0], parts[1].strip()
            if name in entries:
                raise PackError(
                    "Файл контрольных сумм пакета содержит повторяющиеся записи.",
                    name,
                )
            entries[name] = digest
    if not entries:
        raise PackError("Файл контрольных сумм пакета пуст.", os.path.basename(path))
    return entries


@dataclass(frozen=True)
class PackPair:
    """One listening pair as seen by the listener (no mode information)."""

    pack_pair: int
    file_x: str
    file_y: str
    phrase_id: str
    text: str


@dataclass
class Pack:
    pack_dir: str
    manifest_path: str
    key_path: str
    manifest_sha256: str
    pack_id: str
    pairs: list[PackPair]
    wav_paths: dict[str, str]
    key_sha256: str
    _key_rows: list[dict] = field(repr=False, default_factory=list)

    def __post_init__(self) -> None:
        self._by_pair = {p.pack_pair: p for p in self.pairs}

    def pair_by_id(self, pack_pair: int) -> PackPair:
        return self._by_pair[pack_pair]

    def file_path(self, file_id: str) -> str:
        return self.wav_paths[file_id]

    def key_unchanged(self) -> bool:
        """True when the key file is byte-identical to the one validated."""
        try:
            return sha256_file(self.key_path) == self.key_sha256
        except OSError:
            return False

    @property
    def modes(self) -> list[str]:
        """Distinct source labels found in the key (developer-side only)."""
        return sorted({row["mode"] for row in self._key_rows})

    def mode_for(self, pack_pair: int, file_id: str) -> str:
        """Return the mode of a file. Only for the post-confirmation reveal."""
        for row in self._key_rows:
            if int(row["pair"]) == pack_pair and row["file_id"] == file_id:
                return row["mode"]
        raise PackError("Ключ не содержит этот файл.", f"pair {pack_pair}")

    def reveal_rows(self) -> list[dict]:
        """Decoded rows (pair, file_id, slot, mode, phrase, text)."""
        rows = []
        for row in self._key_rows:
            rows.append(
                {
                    "pack_pair": int(row["pair"]),
                    "file_id": row["file_id"],
                    "slot": row["slot"],
                    "mode": row["mode"],
                    "phrase_id": row["phrase_id"],
                    "text": row["text"],
                }
            )
        return rows


def _validate_wav(path: str) -> None:
    try:
        with wave.open(path, "rb") as wav:
            if wav.getnframes() <= 0 or wav.getframerate() <= 0:
                raise PackError(
                    "Аудиофайл пакета пуст или повреждён.", os.path.basename(path)
                )
            if wav.getnchannels() < 1 or wav.getsampwidth() < 1:
                raise PackError(
                    "Аудиофайл пакета имеет неподдерживаемый формат.",
                    os.path.basename(path),
                )
    except wave.Error as exc:
        raise PackError(
            "Аудиофайл пакета не читается как WAV.", os.path.basename(path)
        ) from exc


def _read_pairs(path: str) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if tuple(reader.fieldnames or ()) != PAIR_HEADER:
                raise PackError(
                    "Список пар пакета имеет неверный формат.",
                    f"ожидались колонки {','.join(PAIR_HEADER)}",
                )
            rows = list(reader)
    except OSError as exc:
        raise PackError("Не удалось прочитать список пар пакета.", str(exc)) from exc
    if not rows:
        raise PackError("В пакете нет пар.", os.path.basename(path))
    seen_pairs: set[int] = set()
    seen_files: set[str] = set()
    for row in rows:
        try:
            pair = int(row["pair"])
        except (TypeError, ValueError) as exc:
            raise PackError("Список пар пакета повреждён.", "номер пары") from exc
        if pair in seen_pairs:
            raise PackError("Список пар пакета содержит повторяющиеся пары.", str(pair))
        seen_pairs.add(pair)
        for column in ("file_X", "file_Y"):
            file_id = (row[column] or "").strip().lower()
            if not _FILE_ID_RE.match(file_id):
                raise PackError("Список пар пакета повреждён.", f"пара {pair} {column}")
            if file_id in seen_files:
                raise PackError(
                    "Один и тот же аудиофайл указан в нескольких парах.", file_id
                )
            seen_files.add(file_id)
            row[column] = file_id
    if seen_pairs != set(range(1, len(rows) + 1)):
        raise PackError("Пары пакета должны быть пронумерованы 1..N без пропусков.")
    return rows


def _read_key(path: str, pairs: list[dict]) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if tuple(reader.fieldnames or ()) != KEY_HEADER:
                raise PackError(
                    "Файл ключа имеет неверный формат.",
                    f"ожидались колонки {','.join(KEY_HEADER)}",
                )
            rows = list(reader)
    except OSError as exc:
        raise PackError("Не удалось прочитать файл ключа.", str(exc)) from exc
    expected_rows = len(pairs) * 2
    if len(rows) != expected_rows:
        raise PackError(
            "Файл ключа неполный.",
            f"ожидалось {expected_rows} строк, найдено {len(rows)}",
        )
    by_pair: dict[int, dict[str, dict]] = {}
    for row in rows:
        try:
            pair = int(row["pair"])
        except (TypeError, ValueError) as exc:
            raise PackError("Файл ключа повреждён.", "номер пары") from exc
        slot = row["slot"]
        mode = (row["mode"] or "").strip()
        if slot not in ("X", "Y") or not mode:
            raise PackError("Файл ключа повреждён.", f"пара {pair}")
        by_pair.setdefault(pair, {})[slot] = row
    if set(by_pair) != set(range(1, len(pairs) + 1)):
        raise PackError("Файл ключа не содержит все пары 1..N.")
    pair_rows = {int(r["pair"]): r for r in pairs}
    for pair, slots in by_pair.items():
        if set(slots) != {"X", "Y"}:
            raise PackError("Файл ключа неполный.", f"пара {pair}")
        source = pair_rows[pair]
        for slot in ("X", "Y"):
            if slots[slot]["file_id"].strip().lower() != source[f"file_{slot}"]:
                raise PackError(
                    "Ключ не совпадает со списком пар пакета.", f"пара {pair} {slot}"
                )
        modes = [slots[s]["mode"] for s in ("X", "Y")]
        if len(set(modes)) != 2:
            raise PackError(
                "В каждой паре должно быть по одному варианту каждой системы.",
                f"пара {pair}",
            )
        if not slots["X"]["phrase_id"] or slots["X"]["phrase_id"] != slots["Y"]["phrase_id"]:
            raise PackError("Файл ключа повреждён.", f"пара {pair} phrase_id")
        if slots["X"]["text"].strip() != slots["Y"]["text"].strip():
            raise PackError("Файл ключа повреждён.", f"пара {pair} text")
    return rows


def load_pack(
    pack_dir: str = DEFAULT_PACK_DIR,
    manifest_path: str | None = None,
    key_path: str | None = None,
    expected_manifest_sha256: str | None = None,
) -> Pack:
    """Validate the complete pack and key; return an in-memory description.

    Raises :class:`PackError` with a Russian message on any problem. Nothing
    is written. The key is validated but its content is never printed.
    """
    pack_dir = os.path.abspath(pack_dir)
    manifest_path = os.path.abspath(
        manifest_path or os.path.join(os.path.dirname(pack_dir), "listening_pack_sha256.txt")
    )
    key_path = os.path.abspath(
        key_path or os.path.join(os.path.dirname(pack_dir), "listening_key.csv")
    )
    if not os.path.isdir(pack_dir):
        raise PackError("Папка с записями не найдена.", pack_dir)
    if not os.path.isfile(manifest_path):
        raise PackError("Файл контрольных сумм пакета не найден.", manifest_path)
    if not os.path.isfile(key_path):
        raise PackError("Файл ключа не найден.", key_path)

    pairs_file = os.path.join(pack_dir, "pairs.csv")
    if not os.path.isfile(pairs_file):
        raise PackError("В пакете нет файла pairs.csv.", pairs_file)

    pairs = _read_pairs(pairs_file)
    expected_wavs = len(pairs) * 2
    wav_names = sorted(
        n for n in os.listdir(pack_dir) if n.lower().endswith(".wav")
    )
    if len(wav_names) != expected_wavs:
        raise PackError(
            "В пакете неверное число WAV-файлов.",
            f"ожидалось {expected_wavs}, найдено {len(wav_names)}",
        )

    manifest_sha = sha256_file(manifest_path)
    if expected_manifest_sha256 and manifest_sha.lower() != expected_manifest_sha256.lower():
        raise PackError(
            "Контрольная сумма пакета не совпадает с ожидаемой для этого теста.",
            f"манифест {manifest_sha[:12]}…",
        )
    entries = parse_sha256_manifest(manifest_path)
    actual_names = {n for n in os.listdir(pack_dir) if os.path.isfile(os.path.join(pack_dir, n))}
    if set(entries) != actual_names:
        missing = sorted(set(entries) - actual_names)
        extra = sorted(actual_names - set(entries))
        raise PackError(
            "Состав пакета не совпадает с манифестом.",
            f"нет: {missing or '-'}; лишние: {extra or '-'}",
        )
    for name, digest in entries.items():
        if sha256_file(os.path.join(pack_dir, name)) != digest:
            raise PackError(
                "Аудиофайл пакета изменён (контрольная сумма не совпадает).", name
            )

    wav_paths: dict[str, str] = {}
    for row in pairs:
        for column in ("file_X", "file_Y"):
            file_id = row[column]
            path = os.path.join(pack_dir, f"{file_id}.wav")
            if not os.path.isfile(path):
                raise PackError("В пакете не хватает аудиофайла.", f"{file_id}.wav")
            _validate_wav(path)
            wav_paths[file_id] = path

    key_rows = _read_key(key_path, pairs)
    key_sha = sha256_file(key_path)

    pair_meta: dict[int, dict[str, str]] = {}
    for row in key_rows:
        pair_meta.setdefault(int(row["pair"]), {"phrase_id": row["phrase_id"], "text": row["text"]})
    pack_pairs = [
        PackPair(
            pack_pair=int(row["pair"]),
            file_x=row["file_X"],
            file_y=row["file_Y"],
            phrase_id=pair_meta[int(row["pair"])]["phrase_id"],
            text=pair_meta[int(row["pair"])]["text"],
        )
        for row in pairs
    ]

    pack_id = f"blind-pack-{manifest_sha[:12]}"
    return Pack(
        pack_dir=pack_dir,
        manifest_path=manifest_path,
        key_path=key_path,
        manifest_sha256=manifest_sha,
        pack_id=pack_id,
        pairs=pack_pairs,
        wav_paths=wav_paths,
        key_sha256=key_sha,
        _key_rows=key_rows,
    )
