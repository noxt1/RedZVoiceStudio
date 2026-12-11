"""Blind session state: randomization, autosave, restore and result files.

Blind rules enforced here:

* the pair order and the A/B assignment are drawn once from one seed and then
  frozen in ``session.json``; a restart restores them and never re-randomizes;
* ``blind_results.csv`` contains blind ids only - no file ids, no engine or
  mode names;
* ``decoded_results.csv`` and the human report are written only after all 12
  pairs are completed *and* the listener explicitly confirmed the reveal.

The pack, key and manifest are read-only inputs. All writes go to the results
directory (default ``B:\\...\\stage3-1-t7\\listening_results``).
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import os
import random
import secrets
import shutil
import tempfile

from . import UTILITY_NAME, UTILITY_VERSION
from .pack import Pack, load_pack

SCHEMA_VERSION = 1
CRITERIA = ("naturalness", "pronunciation", "intonation", "artifacts", "intelligibility")
CRITERIA_LABELS_RU = {
    "naturalness": "Естественность",
    "pronunciation": "Произношение",
    "intonation": "Интонация",
    "artifacts": "Без обрывов и артефактов",
    "intelligibility": "Разборчивость",
}
WINNERS = ("A", "B", "tie", "cannot", "both_unacceptable")
WINNER_LABELS_RU = {
    "A": "Вариант A лучше",
    "B": "Вариант B лучше",
    "tie": "Примерно одинаково",
    "cannot": "Не могу оценить",
    "both_unacceptable": "Оба варианта неприемлемы",
}
CONFIDENCES = ("low", "medium", "high")
CONFIDENCE_LABELS_RU = {"low": "низкая", "medium": "средняя", "high": "высокая"}
MODE_LABELS = {"prefix": "Prefix", "baseline": "Baseline"}
PAIR_INVALID_REASONS = ("phrases_differ", "other")
PAIR_INVALID_LABELS_RU = {
    "phrases_differ": "Фразы различаются",
    "other": "Другая причина",
}

SESSION_FILE = "session.json"
SESSION_BACKUP = "session.json.bak"
LOCK_FILE = "session.lock"
BLIND_CSV = "blind_results.csv"
BLIND_JSON = "blind_results.json"
DECODED_CSV = "decoded_results.csv"
DECODED_JSON = "decoded_results.json"
REPORT_MD = "HUMAN_LISTENING_REPORT.md"

_SESSION_ARTIFACTS = (
    SESSION_FILE,
    SESSION_BACKUP,
    BLIND_CSV,
    BLIND_JSON,
    DECODED_CSV,
    DECODED_JSON,
    REPORT_MD,
)


class SessionError(Exception):
    """A session problem with a Russian message safe for the listener."""

    def __init__(self, user_message: str, detail: str = ""):
        super().__init__(user_message if not detail else f"{user_message} ({detail})")
        self.user_message = user_message
        self.detail = detail


class RevealError(SessionError):
    """Reveal refused (not complete, not confirmed or key changed)."""


class SessionLockedError(SessionError):
    """Another player instance holds the results directory."""


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(
        timespec="seconds"
    )


def _canonical_sha256(payload: dict) -> str:
    data = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _atomic_write_text(path: str, text: str, encoding: str = "utf-8") -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _flag(value: bool) -> str:
    """Stable machine-readable boolean for CSV exports."""
    return "true" if value else "false"


def _default_variant_scores() -> dict:
    return {criterion: None for criterion in CRITERIA}


def _default_pair_scores() -> dict:
    return {
        "A": _default_variant_scores(),
        "B": _default_variant_scores(),
        "winner": None,
        "confidence": None,
        "comment": "",
        "pair_valid": True,
        "pair_invalid_reason": "",
        "completed_at": None,
    }


class Session:
    """One blind listening session, persisted in ``<results_dir>/session.json``."""

    def __init__(self, data: dict, results_dir: str, pack: Pack):
        self.data = data
        self.results_dir = results_dir
        self.pack = pack
        self._lock_handle = None
        self.recovered_from_backup = False

    # ------------------------------------------------------------------ paths
    @property
    def session_id(self) -> str:
        return self.data["session_id"]

    @property
    def session_path(self) -> str:
        return os.path.join(self.results_dir, SESSION_FILE)

    @property
    def backup_path(self) -> str:
        return os.path.join(self.results_dir, SESSION_BACKUP)

    @property
    def blind_csv_path(self) -> str:
        return os.path.join(self.results_dir, BLIND_CSV)

    @property
    def blind_json_path(self) -> str:
        return os.path.join(self.results_dir, BLIND_JSON)

    @property
    def decoded_csv_path(self) -> str:
        return os.path.join(self.results_dir, DECODED_CSV)

    @property
    def decoded_json_path(self) -> str:
        return os.path.join(self.results_dir, DECODED_JSON)

    @property
    def report_path(self) -> str:
        return os.path.join(self.results_dir, REPORT_MD)

    # ------------------------------------------------------------------- lock
    def acquire_lock(self) -> None:
        """Prevent two player instances from writing the same session."""
        path = os.path.join(self.results_dir, LOCK_FILE)
        os.makedirs(self.results_dir, exist_ok=True)
        handle = open(path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover - the utility targets Windows
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise SessionLockedError(
                "Плеер уже запущен в другом окне. Закройте его и попробуйте снова."
            ) from exc
        self._lock_handle = handle

    def release_lock(self) -> None:
        if self._lock_handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._lock_handle.seek(0)
                msvcrt.locking(self._lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl

                fcntl.flock(self._lock_handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._lock_handle.close()
            self._lock_handle = None

    # --------------------------------------------------------------- creation
    @classmethod
    def create(
        cls, pack: Pack, results_dir: str, seed: int | None = None
    ) -> "Session":
        results_dir = os.path.abspath(results_dir)
        os.makedirs(results_dir, exist_ok=True)
        seed = secrets.randbits(63) if seed is None else int(seed)
        rng = random.Random(seed)
        order = [pair.pack_pair for pair in pack.pairs]
        rng.shuffle(order)
        pairs: dict[str, dict] = {}
        for index, pack_pair in enumerate(order, 1):
            pair = pack.pair_by_id(pack_pair)
            if rng.random() < 0.5:
                file_a, file_b, slot_a, slot_b = pair.file_x, pair.file_y, "X", "Y"
            else:
                file_a, file_b, slot_a, slot_b = pair.file_y, pair.file_x, "Y", "X"
            pair_id = "BP-" + hashlib.sha256(
                f"pair|{seed}|{index}".encode("utf-8")
            ).hexdigest()[:6].upper()
            variant_a = "VA-" + hashlib.sha256(
                f"variant|{seed}|{index}|A".encode("utf-8")
            ).hexdigest()[:8].upper()
            variant_b = "VB-" + hashlib.sha256(
                f"variant|{seed}|{index}|B".encode("utf-8")
            ).hexdigest()[:8].upper()
            pairs[pair_id] = {
                "index": index,
                "pack_pair": pack_pair,
                "slot_A": slot_a,
                "slot_B": slot_b,
                "file_A": file_a,
                "file_B": file_b,
                "variant_A_id": variant_a,
                "variant_B_id": variant_b,
            }
        data = {
            "schema": SCHEMA_VERSION,
            "utility": {"name": UTILITY_NAME, "version": UTILITY_VERSION},
            "session_id": "BL-"
            + datetime.datetime.now().strftime("%Y%m%d")
            + "-"
            + secrets.token_hex(3).upper(),
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
            "pack": {
                "id": pack.pack_id,
                "manifest_sha256": pack.manifest_sha256,
                "pack_dir": pack.pack_dir,
                "key_file": pack.key_path,
                "pairs_count": len(pack.pairs),
            },
            "randomization": {
                "algorithm": "python-random-mt19937-v1",
                "seed": seed,
                "pair_order": order,
                "pairs": pairs,
            },
            "progress": {"current_index": 0, "completed_pairs": 0},
            "scores": {pair_id: _default_pair_scores() for pair_id in pairs},
            "ui": {"volume": 80},
            "status": "in_progress",
        }
        session = cls(data, results_dir, pack)
        session.save()
        return session

    # ---------------------------------------------------------------- restore
    @classmethod
    def load(cls, pack: Pack, results_dir: str) -> "Session | None":
        """Restore an existing session. Never creates or re-randomizes one."""
        results_dir = os.path.abspath(results_dir)
        primary = os.path.join(results_dir, SESSION_FILE)
        backup = os.path.join(results_dir, SESSION_BACKUP)
        if not os.path.exists(primary) and not os.path.exists(backup):
            return None
        last_error = ""
        for candidate in (primary, backup):
            if not os.path.exists(candidate):
                continue
            try:
                with open(candidate, encoding="utf-8") as fh:
                    data = json.load(fh)
                cls._verify_integrity(data)
                cls._verify_compatible(data, pack)
                session = cls(data, results_dir, pack)
                session._normalize()
                session.recovered_from_backup = candidate == backup
                return session
            except (OSError, ValueError, KeyError, TypeError, SessionError) as exc:
                last_error = str(exc)
                continue
        raise SessionError(
            "Сохранённое тестирование повреждено и не может быть восстановлено. "
            "Оно не будет перемешано заново автоматически, чтобы порядок пар "
            "нельзя было подменить. Обратитесь к тому, кто готовил тест.",
            last_error,
        )

    @classmethod
    def load_or_create(
        cls, pack: Pack, results_dir: str, seed: int | None = None
    ) -> "Session":
        existing = cls.load(pack, results_dir)
        return existing if existing is not None else cls.create(pack, results_dir, seed)

    @staticmethod
    def _verify_integrity(data: dict) -> None:
        integrity = data.get("integrity") or {}
        expected = integrity.get("payload_sha256")
        if not expected:
            raise SessionError("В файле сессии нет контрольной суммы.")
        payload = {k: v for k, v in data.items() if k != "integrity"}
        if _canonical_sha256(payload) != expected:
            raise SessionError("Контрольная сумма файла сессии не совпадает.")

    @staticmethod
    def _verify_compatible(data: dict, pack: Pack) -> None:
        if data.get("schema") != SCHEMA_VERSION:
            raise SessionError("Файл сессии создан другой версией программы.")
        pack_info = data.get("pack") or {}
        if pack_info.get("manifest_sha256") != pack.manifest_sha256:
            raise SessionError(
                "Пакет записей не совпадает с тем, для которого было начато "
                "тестирование."
            )
        randomization = data.get("randomization") or {}
        pairs = randomization.get("pairs") or {}
        order = randomization.get("pair_order") or []
        if sorted(order) != sorted(p.pack_pair for p in pack.pairs):
            raise SessionError("Порядок пар в файле сессии не соответствует пакету.")
        if len(pairs) != len(pack.pairs):
            raise SessionError(
                f"Файл сессии не содержит все {len(pack.pairs)} пар."
            )
        known_files = set(pack.wav_paths)
        for entry in pairs.values():
            if entry.get("file_A") not in known_files or entry.get("file_B") not in known_files:
                raise SessionError("Файл сессии ссылается на неизвестные записи.")

    def _normalize(self) -> None:
        """Repair only derived fields; never touches seed/order/assignment."""
        pairs = self.data["randomization"]["pairs"]
        scores = self.data.setdefault("scores", {})
        for pair_id in pairs:
            entry = scores.setdefault(pair_id, _default_pair_scores())
            for variant in ("A", "B"):
                variant_scores = entry.setdefault(variant, _default_variant_scores())
                for criterion in CRITERIA:
                    variant_scores.setdefault(criterion, None)
            entry.setdefault("winner", None)
            entry.setdefault("confidence", None)
            entry.setdefault("comment", "")
            entry.setdefault("pair_valid", True)
            entry.setdefault("pair_invalid_reason", "")
            entry.setdefault("completed_at", None)
            if entry["winner"] in WINNERS and not entry["completed_at"]:
                entry["completed_at"] = _now_iso()
        progress = self.data.setdefault("progress", {})
        completed = sum(1 for e in scores.values() if e.get("winner") in WINNERS)
        progress["completed_pairs"] = completed
        index = int(progress.get("current_index") or 0)
        progress["current_index"] = max(0, min(index, len(self.pack.pairs) - 1))
        self.data.setdefault("ui", {}).setdefault("volume", 80)

    # ------------------------------------------------------------------- save
    def _payload(self) -> dict:
        return {k: v for k, v in self.data.items() if k != "integrity"}

    def to_json_text(self) -> str:
        payload = self._payload()
        document = dict(payload)
        document["integrity"] = {"payload_sha256": _canonical_sha256(payload)}
        return json.dumps(document, ensure_ascii=False, indent=2) + "\n"

    def save(self) -> None:
        self.data["updated_at"] = _now_iso()
        text = self.to_json_text()
        if os.path.exists(self.session_path):
            try:
                shutil.copyfile(self.session_path, self.backup_path)
            except OSError:
                pass
        _atomic_write_text(self.session_path, text)
        self.write_blind_results()

    # ---------------------------------------------------------------- helpers
    @property
    def seed(self) -> int:
        return int(self.data["randomization"]["seed"])

    @property
    def status(self) -> str:
        return self.data.get("status", "in_progress")

    def pair_order(self) -> list[int]:
        return list(self.data["randomization"]["pair_order"])

    def pair_ids_in_order(self) -> list[str]:
        order = self.pair_order()
        by_pack = {
            entry["pack_pair"]: pair_id
            for pair_id, entry in self.data["randomization"]["pairs"].items()
        }
        return [by_pack[pack_pair] for pack_pair in order]

    def pair_entry(self, pair_id: str) -> dict:
        return self.data["randomization"]["pairs"][pair_id]

    def pair_scores(self, pair_id: str) -> dict:
        return self.data["scores"][pair_id]

    def current_index(self) -> int:
        return int(self.data["progress"]["current_index"])

    def current_pair_id(self) -> str:
        return self.pair_ids_in_order()[self.current_index()]

    def set_current_index(self, index: int) -> None:
        self.data["progress"]["current_index"] = max(
            0, min(int(index), len(self.pack.pairs) - 1)
        )

    def completed_pairs(self) -> int:
        return sum(
            1 for entry in self.data["scores"].values() if entry.get("winner") in WINNERS
        )

    def all_pairs_completed(self) -> bool:
        return self.completed_pairs() == len(self.pack.pairs)

    def provided_ratings(self) -> int:
        count = 0
        for entry in self.data["scores"].values():
            for variant in ("A", "B"):
                for criterion in CRITERIA:
                    if entry[variant].get(criterion) is not None:
                        count += 1
        return count

    def set_score(self, pair_id: str, variant: str, criterion: str, value) -> None:
        if variant not in ("A", "B") or criterion not in CRITERIA:
            raise ValueError("unknown score field")
        if value is not None:
            value = int(value)
            if not 1 <= value <= 5:
                raise ValueError("score must be 1..5 or None")
        self.data["scores"][pair_id][variant][criterion] = value

    def set_winner(self, pair_id: str, winner: str | None) -> None:
        if winner is not None and winner not in WINNERS:
            raise ValueError("unknown winner")
        entry = self.data["scores"][pair_id]
        if winner is not None and winner != entry.get("winner"):
            entry["completed_at"] = _now_iso()
        if winner is None:
            entry["completed_at"] = None
        entry["winner"] = winner
        self.data["progress"]["completed_pairs"] = self.completed_pairs()

    def set_pair_valid(self, pair_id: str, valid: bool, reason: str = "") -> None:
        """Mark a pair as invalid (for example, the two phrases differ)."""
        if reason and reason not in PAIR_INVALID_REASONS:
            raise ValueError("unknown pair-invalid reason")
        entry = self.data["scores"][pair_id]
        entry["pair_valid"] = bool(valid)
        entry["pair_invalid_reason"] = "" if valid else (reason or "phrases_differ")

    def pair_valid(self, pair_id: str) -> bool:
        return bool(self.data["scores"][pair_id].get("pair_valid", True))

    def set_confidence(self, pair_id: str, confidence: str | None) -> None:
        if confidence is not None and confidence not in CONFIDENCES:
            raise ValueError("unknown confidence")
        self.data["scores"][pair_id]["confidence"] = confidence

    def set_comment(self, pair_id: str, comment: str) -> None:
        self.data["scores"][pair_id]["comment"] = comment or ""

    def set_volume(self, volume: int) -> None:
        self.data["ui"]["volume"] = max(0, min(int(volume), 100))

    def volume(self) -> int:
        return int(self.data["ui"].get("volume", 80))

    # -------------------------------------------------------------- blind CSV
    BLIND_FIELDS = (
        "session_id",
        "pair_number",
        "pair_id",
        "variant_A_id",
        "variant_B_id",
        "pair_completed",
        "winner",
        "is_tie",
        "is_cannot",
        "pair_valid",
        "pair_invalid_reason",
        "confidence",
        "comment",
        "completed_at",
    )

    def _blind_rows(self) -> list[dict]:
        """Blind rows for every pair (partial answers included, no origin)."""
        rows = []
        for number, pair_id in enumerate(self.pair_ids_in_order(), 1):
            entry = self.data["scores"][pair_id]
            mapping = self.pair_entry(pair_id)
            winner = entry.get("winner")
            row = {
                "session_id": self.session_id,
                "pair_number": number,
                "pair_id": pair_id,
                "variant_A_id": mapping["variant_A_id"],
                "variant_B_id": mapping["variant_B_id"],
                "pair_completed": _flag(winner in WINNERS),
                "winner": winner or "",
                "is_tie": _flag(winner == "tie"),
                "is_cannot": _flag(winner == "cannot"),
                "pair_valid": _flag(entry.get("pair_valid", True)),
                "pair_invalid_reason": entry.get("pair_invalid_reason") or "",
                "confidence": entry.get("confidence") or "",
                "comment": entry.get("comment") or "",
                "completed_at": entry.get("completed_at") or "",
            }
            for variant in ("A", "B"):
                for criterion in CRITERIA:
                    value = entry[variant].get(criterion)
                    row[f"{criterion}_{variant}"] = "" if value is None else int(value)
            rows.append(row)
        return rows

    def blind_payload(self) -> dict:
        """Machine-readable blind export: no modes, file ids or source labels."""
        pairs = []
        for row in self._blind_rows():
            scores = {
                variant: {
                    criterion: (
                        None
                        if row[f"{criterion}_{variant}"] == ""
                        else row[f"{criterion}_{variant}"]
                    )
                    for criterion in CRITERIA
                }
                for variant in ("A", "B")
            }
            pairs.append(
                {
                    "pair_number": row["pair_number"],
                    "pair_id": row["pair_id"],
                    "variant_A_id": row["variant_A_id"],
                    "variant_B_id": row["variant_B_id"],
                    "completed": row["pair_completed"] == "true",
                    "winner": row["winner"],
                    "is_tie": row["is_tie"] == "true",
                    "is_cannot": row["is_cannot"] == "true",
                    "pair_valid": row["pair_valid"] == "true",
                    "pair_invalid_reason": row["pair_invalid_reason"],
                    "confidence": row["confidence"],
                    "comment": row["comment"],
                    "completed_at": row["completed_at"],
                    "scores": scores,
                }
            )
        return {
            "schema": SCHEMA_VERSION,
            "test_id": self.session_id,
            "utility": {"name": UTILITY_NAME, "version": UTILITY_VERSION},
            "pack_id": self.pack.pack_id,
            "manifest_sha256": self.pack.manifest_sha256,
            "status": self.status,
            "created_at": self.data.get("created_at"),
            "updated_at": self.data.get("updated_at"),
            "exported_at": _now_iso(),
            "pairs_total": len(pairs),
            "pairs_completed": self.completed_pairs(),
            "completion": (
                "complete" if self.all_pairs_completed() else "in_progress"
            ),
            "pairs": pairs,
        }

    def write_blind_results(self) -> None:
        fieldnames = list(self.BLIND_FIELDS)
        for variant in ("A", "B"):
            fieldnames.extend(f"{c}_{variant}" for c in CRITERIA)
        import io

        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(self._blind_rows())
        _atomic_write_text(self.blind_csv_path, buffer.getvalue(), encoding="utf-8-sig")
        _atomic_write_text(
            self.blind_json_path,
            json.dumps(self.blind_payload(), ensure_ascii=False, indent=2) + "\n",
        )

    # ------------------------------------------------------------- finish/save
    def finish_and_save(self) -> None:
        if not self.all_pairs_completed():
            raise SessionError(
                "Не все пары завершены: нужно выбрать общий итог в каждой паре."
            )
        self.data["status"] = "completed"
        self.save()

    def reveal(self, confirmed: bool, generated_at: str | None = None) -> dict:
        """Decode and write decoded_results.csv/.json + the report.

        Refused unless every pair is completed, the reveal was explicitly
        confirmed and the key is unchanged since validation.
        """
        total = len(self.pack.pairs)
        if not confirmed:
            raise RevealError("Показ ключа не подтверждён.")
        if not self.all_pairs_completed():
            raise RevealError(
                f"Показ ключа возможен только после завершения всех {total} пар."
            )
        if not self.pack.key_unchanged():
            raise RevealError(
                "Файл ключа изменился после проверки. Расшифровка отменена."
            )
        if (
            os.path.exists(self.decoded_csv_path)
            or os.path.exists(self.decoded_json_path)
            or os.path.exists(self.report_path)
        ):
            raise RevealError(
                "Результаты расшифровки уже существуют и не будут перезаписаны."
            )
        # Every answer is on disk before the key is used.
        self.save()
        from .report import build_report, decode_rows

        generated_at = generated_at or _now_iso()
        decoded = decode_rows(self.pack, self)
        report = build_report(self.pack, self, decoded, generated_at)
        self._write_decoded_csv(decoded)
        self._write_decoded_json(decoded, generated_at)
        _atomic_write_text(self.report_path, report)
        self.data["status"] = "revealed"
        self.data["revealed_at"] = _now_iso()
        self.save()
        return {"decoded": decoded, "report": report}

    def _write_decoded_csv(self, decoded: list[dict]) -> None:
        fieldnames = [
            "pair_number",
            "pair_id",
            "pack_pair",
            "phrase_id",
            "text",
            "file_A",
            "file_B",
            "slot_A",
            "slot_B",
            "mode_A",
            "mode_B",
            "mode_A_label",
            "mode_B_label",
            "pair_valid",
            "pair_invalid_reason",
            "winner",
            "is_tie",
            "is_cannot",
            "user_preference",
            "confidence",
            "comment",
            "completed_at",
        ]
        for variant in ("A", "B"):
            fieldnames.extend(f"{c}_{variant}" for c in CRITERIA)
        import io

        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(decoded)
        _atomic_write_text(self.decoded_csv_path, buffer.getvalue(), encoding="utf-8-sig")

    @staticmethod
    def _json_pair(row: dict) -> dict:
        """Convert CSV-style flag strings to JSON booleans."""
        pair = dict(row)
        for key in ("pair_valid", "is_tie", "is_cannot"):
            pair[key] = row[key] == "true"
        return pair

    def _write_decoded_json(self, decoded: list[dict], generated_at: str) -> None:
        document = {
            "schema": SCHEMA_VERSION,
            "test_id": self.session_id,
            "pack_id": self.pack.pack_id,
            "manifest_sha256": self.pack.manifest_sha256,
            "generated_at": generated_at,
            "status": "completed",
            "pairs_total": len(decoded),
            "pairs_completed": self.completed_pairs(),
            "hidden_mapping": [
                {
                    "pair_number": row["pair_number"],
                    "pair_id": row["pair_id"],
                    "file_A": row["file_A"],
                    "file_B": row["file_B"],
                    "slot_A": row["slot_A"],
                    "slot_B": row["slot_B"],
                    "mode_A": row["mode_A"],
                    "mode_B": row["mode_B"],
                }
                for row in decoded
            ],
            "pairs": [self._json_pair(row) for row in decoded],
        }
        _atomic_write_text(
            self.decoded_json_path,
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        )

    # ------------------------------------------------------------ new session
    def archive_artifacts(self) -> str | None:
        """Move this session's files to an archive folder (never deletes)."""
        existing = [n for n in _SESSION_ARTIFACTS if os.path.exists(os.path.join(self.results_dir, n))]
        if not existing:
            return None
        stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
        target = os.path.join(self.results_dir, f"archive-{stamp}")
        os.makedirs(target, exist_ok=True)
        for name in existing:
            shutil.move(os.path.join(self.results_dir, name), os.path.join(target, name))
        return target

    def close(self) -> None:
        self.release_lock()


def start_new_session(
    pack: Pack, results_dir: str, seed: int | None = None, archive: bool = True
) -> Session:
    """Explicitly start over. Existing artifacts are archived, never deleted."""
    existing = Session.load(pack, results_dir)
    if existing is not None:
        if not archive:
            raise SessionError("В папке результатов уже есть сохранённое тестирование.")
        if existing.status not in ("completed", "revealed"):
            raise SessionError(
                "Незавершённое тестирование нельзя начать заново: это позволило бы "
                "перемешать пары заново. Сначала завершите его."
            )
        existing.archive_artifacts()
    return Session.create(pack, results_dir, seed)
