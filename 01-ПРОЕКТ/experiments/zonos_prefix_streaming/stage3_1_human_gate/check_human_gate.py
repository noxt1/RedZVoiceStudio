#!/usr/bin/env python3
"""Independent verification of the Stage 3.1 human listening gate package.

Reads the source CSV/JSON copies in this directory (verbatim copies of the
owner's blind listening session), checks them against each other, against the
listening key / pair list / pack manifest, and against the Blind Listening
Player's own report, recomputes the summary statistics and compares them with
the committed human_gate_summary.json.

The script does not modify the Blind Listening Player and never writes to the
original listening results. It only reads the copies in this package (and,
optionally, the external listening pack with --pack-dir).

Usage:
  python check_human_gate.py                       # verify everything
  python check_human_gate.py --pack-dir <pack>     # + verify the 24 WAV files
  python check_human_gate.py --write-summary       # regenerate the summary
  python check_human_gate.py --write-integrity     # regenerate the SHA-256 manifest

Exit code 0 = every check PASS; 1 = at least one FAIL.

Expected control hashes (embedded on purpose, they are the pre-registered
values of the Stage 3.1 pack, not values from this session):
  297690d7...  listening_pack_sha256.txt  (also stored in session.json pack)
  11453a2d...  listening_key.csv          (STAGE3_1_SHA256_MANIFEST.txt, NEW)
  3acaa7e3...  listening_pairs.csv        (STAGE3_1_SHA256_MANIFEST.txt, NEW)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import sys
import wave
from pathlib import Path

PAIRS_COUNT = 12
CRITERIA = ("naturalness", "pronunciation", "intonation", "artifacts", "intelligibility")
WINNERS = ("A", "B", "tie")
CONFIDENCES = ("high", "medium", "low")
MODES = ("prefix", "baseline")

EXPECTED_MANIFEST_SHA256 = "297690d7772c9a97defa1cb2306a105edb9f525aa5ba8814dcd89f07ecc945ef"
EXPECTED_KEY_SHA256 = "11453a2df1f412c26237f18c7a7ed8afbc1e6033b82f0b666f2755bab3b9156f"
EXPECTED_PAIRS_SHA256 = "3acaa7e399191dbd73e0226aeb30c3634e007ba5b77ba6a3add6fc981c48e527"

SUMMARY_FILE = "human_gate_summary.json"
INTEGRITY_FILE = "integrity_manifest.sha256"
SOURCE_FILES = (
    "blind_results.csv",
    "decoded_results.csv",
    "session.json",
    "session.json.bak",
    "listening_key.csv",
    "listening_pairs.csv",
    "listening_pack_sha256.txt",
    "player_HUMAN_LISTENING_REPORT.md",
)

# Gate rule (documentation aid, deliberately conservative):
#   BLOCKED      - any integrity check failed (no verdict from bad data)
#   FAIL         - Baseline preferred more often than Prefix
#   PASS         - at least MIN_DECIDED_PAIRS_FOR_PASS decided pairs AND a
#                  one-sided exact sign-test p <= ALPHA in favour of Prefix
#   INCONCLUSIVE - everything else (including this session: 2 decided pairs)
MIN_DECIDED_PAIRS_FOR_PASS = 8
ALPHA = 0.05

# Heuristic keyword scan of the free-text comments (documented, not a score).
COMMENT_THEMES = (
    ("relaxed_or_intoxicated_intonation", re.compile(r"пьян|расслаблен", re.IGNORECASE)),
    ("unclear_pronunciation_or_swallowed_letters", re.compile(r"мост|выделя|выговарива|теря|проглатыва", re.IGNORECASE)),
    ("question_intonation_missing", re.compile(r"вопросительн", re.IGNORECASE)),
    ("voice_duplication", re.compile(r"дублирование", re.IGNORECASE)),
)


# --------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def read_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def parse_score(value) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "None", "null"):
        return None
    return int(text)


def normalize_mode(value: str) -> str:
    return (value or "").strip().lower()


def display_mode(value: str) -> str:
    return "Prefix" if normalize_mode(value) == "prefix" else "Baseline"


def canonical_payload_sha256(document: dict) -> str:
    """The Blind Listening Player's session checksum algorithm
    (blindplayer/session.py: json.dumps(sort_keys=True,
    separators=(",", ":"), ensure_ascii=False), SHA-256 of UTF-8)."""
    payload = {k: v for k, v in document.items() if k != "integrity"}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def pair_phrase_language(phrase_id: str) -> str:
    parts = (phrase_id or "").split("_")
    return parts[1] if len(parts) > 1 else ""


# --------------------------------------------------------------------- sources
class Sources:
    """Verbatim copies of the session data shipped in the package."""

    def __init__(self, package_dir: Path):
        self.dir = Path(package_dir)
        self.blind = read_csv(self.dir / "blind_results.csv")
        self.decoded = read_csv(self.dir / "decoded_results.csv")
        self.session = read_json(self.dir / "session.json")
        self.session_backup = read_json(self.dir / "session.json.bak")
        self.key = read_csv(self.dir / "listening_key.csv")
        self.pairs = read_csv(self.dir / "listening_pairs.csv")
        self.pack_manifest_text = (self.dir / "listening_pack_sha256.txt").read_text(encoding="utf-8")
        self.player_report = (self.dir / "player_HUMAN_LISTENING_REPORT.md").read_text(encoding="utf-8")

        self.blind_by_id = {row["pair_id"]: row for row in self.blind}
        self.decoded_by_id = {row["pair_id"]: row for row in self.decoded}
        self.pairs_by_num = {int(row["pair"]): row for row in self.pairs}
        self.key_by_pair: dict[int, dict[str, dict]] = {}
        for row in self.key:
            self.key_by_pair.setdefault(int(row["pair"]), {})[row["slot"]] = row
        self.session_pairs = self.session.get("randomization", {}).get("pairs", {})


# ------------------------------------------------------------------ data checks
def validate_sources(src: Sources) -> list[dict]:
    """Every source-data check. Returns [{id, status, detail}]."""
    checks: list[dict] = []

    def check(check_id: str, ok: bool, detail: str = "") -> bool:
        checks.append({"id": check_id, "status": "PASS" if ok else "FAIL", "detail": detail})
        return ok

    # ---- blind_results.csv -------------------------------------------------
    check(
        "BL-01",
        len(src.blind) == PAIRS_COUNT and len(src.blind_by_id) == PAIRS_COUNT,
        f"rows={len(src.blind)} unique_pair_ids={len(src.blind_by_id)} expected={PAIRS_COUNT}",
    )
    variant_ids = [row[f"variant_{side}_id"] for row in src.blind for side in ("A", "B")]
    check(
        "BL-02",
        all(row["variant_A_id"] and row["variant_B_id"] and row["variant_A_id"] != row["variant_B_id"] for row in src.blind)
        and len(set(variant_ids)) == len(variant_ids) == 2 * PAIRS_COUNT,
        f"variant ids={len(variant_ids)} unique={len(set(variant_ids))}",
    )
    bad_winners = [row["pair_id"] for row in src.blind if row["winner"] not in WINNERS]
    bad_times = [row["pair_id"] for row in src.blind if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$", row["completed_at"] or "")]
    check("BL-03", not bad_winners and not bad_times, f"bad_winners={bad_winners} bad_completed_at={bad_times}")
    bad_conf = [row["pair_id"] for row in src.blind if row["confidence"] and row["confidence"] not in CONFIDENCES]
    check("BL-04", not bad_conf, f"invalid_confidence={bad_conf}")
    no_comment = [row["pair_id"] for row in src.blind if not (row["comment"] or "").strip()]
    check("BL-05", not no_comment, f"pairs_without_comment={no_comment}")
    duplicate_keys = [k for k in src.blind_by_id if sum(1 for row in src.blind if row["pair_id"] == k) > 1]
    check("BL-06", not duplicate_keys, f"duplicated_pair_ids={duplicate_keys}")

    # ---- decoded_results.csv ----------------------------------------------
    check(
        "DEC-01",
        len(src.decoded) == PAIRS_COUNT
        and set(src.decoded_by_id) == set(src.blind_by_id)
        and len(src.decoded_by_id) == PAIRS_COUNT,
        f"rows={len(src.decoded)} unique={len(src.decoded_by_id)} same_ids_as_blind={set(src.decoded_by_id) == set(src.blind_by_id)}",
    )
    pack_nums = sorted(int(row["pack_pair"]) for row in src.decoded)
    session_nums = sorted(int(row["session_pair_number"]) for row in src.decoded)
    check(
        "DEC-02",
        pack_nums == list(range(1, PAIRS_COUNT + 1)) and session_nums == list(range(1, PAIRS_COUNT + 1)),
        f"pack_pairs={pack_nums} session_numbers={session_nums}",
    )

    mapping_errors: list[str] = []
    mode_errors: list[str] = []
    decode_errors: list[str] = []
    preference_errors: list[str] = []
    score_errors: list[str] = []
    session_errors: list[str] = []
    preference_by_id: dict[str, str] = {}
    pair_detail: dict[str, dict] = {}

    for pair_id in src.blind_by_id:
        blind = src.blind_by_id[pair_id]
        try:
            decoded = src.decoded_by_id[pair_id]
            session = src.session_pairs[pair_id]
            session_scores = src.session["scores"][pair_id]
        except KeyError as exc:
            decode_errors.append(f"{pair_id}: missing {exc}")
            continue

        pack_pair = int(decoded["pack_pair"])
        pair_row = src.pairs_by_num.get(pack_pair)
        key = src.key_by_pair.get(pack_pair, {})
        if pair_row is None or set(key) != {"X", "Y"}:
            mapping_errors.append(f"{pair_id}: pack_pair {pack_pair} missing from pair list/key")
            continue

        expected_files = {
            "A": pair_row["file_" + session["slot_A"]],
            "B": pair_row["file_" + session["slot_B"]],
        }
        expected_modes = {
            "A": normalize_mode(key[session["slot_A"]]["mode"]),
            "B": normalize_mode(key[session["slot_B"]]["mode"]),
        }

        for side in ("A", "B"):
            if session[f"file_{side}"] != expected_files[side]:
                mapping_errors.append(f"{pair_id}: session file_{side}={session[f'file_{side}']} != pairs.csv {expected_files[side]}")
            if decoded[f"file_{side}"] != expected_files[side]:
                mapping_errors.append(f"{pair_id}: decoded file_{side}={decoded[f'file_{side}']} != pairs.csv {expected_files[side]}")
            if decoded[f"slot_{side}"] != session[f"slot_{side}"]:
                mapping_errors.append(f"{pair_id}: decoded slot_{side} != session slot_{side}")
            if normalize_mode(decoded[f"mode_{side}"]) != expected_modes[side]:
                mode_errors.append(f"{pair_id}: decoded mode_{side}={decoded[f'mode_{side}']} != key {expected_modes[side]}")
            if blind[f"variant_{side}_id"] != session[f"variant_{side}_id"]:
                mapping_errors.append(f"{pair_id}: blind variant_{side}_id != session variant_{side}_id")

        if sorted(expected_modes.values()) != sorted(MODES):
            mapping_errors.append(f"{pair_id}: key does not give one Prefix and one Baseline")

        if blind["winner"] == "tie":
            expected_preference = "Ничья"
        else:
            expected_preference = display_mode(expected_modes[blind["winner"]])
        preference_by_id[pair_id] = expected_preference
        if decoded["user_preference"] != expected_preference:
            preference_errors.append(f"{pair_id}: decoded user_preference={decoded['user_preference']!r} != winner/mode {expected_preference!r}")

        for field in ("winner", "completed_at"):
            if blind[field] != decoded[field]:
                decode_errors.append(f"{pair_id}: {field} blind={blind[field]!r} decoded={decoded[field]!r}")
        if (blind["confidence"] or None) != (decoded["confidence"] or None):
            decode_errors.append(f"{pair_id}: confidence blind={blind['confidence']!r} decoded={decoded['confidence']!r}")
        if blind["comment"] != decoded["comment"]:
            decode_errors.append(f"{pair_id}: comment differs between blind and decoded CSV")

        for criterion in CRITERIA:
            for side in ("A", "B"):
                blind_value = parse_score(blind[f"{criterion}_{side}"])
                decoded_value = parse_score(decoded[f"{criterion}_{side}"])
                session_value = session_scores[side][criterion]
                if not (blind_value == decoded_value == session_value):
                    score_errors.append(
                        f"{pair_id}: {criterion}_{side} blind={blind_value} decoded={decoded_value} session={session_value}"
                    )

        for field in ("winner", "completed_at"):
            if blind[field] != session_scores[field]:
                session_errors.append(f"{pair_id}: {field} blind={blind[field]!r} session={session_scores[field]!r}")
        if (blind["confidence"] or None) != (session_scores["confidence"] or None):
            session_errors.append(f"{pair_id}: confidence differs blind vs session")
        if blind["comment"] != session_scores["comment"]:
            session_errors.append(f"{pair_id}: comment differs blind vs session")

        phrase_id = key["X"].get("phrase_id", "")
        pair_detail[pair_id] = {
            "session_pair_number": int(decoded["session_pair_number"]),
            "pack_pair": pack_pair,
            "phrase_id": phrase_id,
            "language": pair_phrase_language(phrase_id),
            "file_A": expected_files["A"],
            "file_B": expected_files["B"],
            "slot_A": session["slot_A"],
            "slot_B": session["slot_B"],
            "mode_A": display_mode(expected_modes["A"]),
            "mode_B": display_mode(expected_modes["B"]),
            "winner_slot": blind["winner"],
            "preference": expected_preference,
            "confidence": blind["confidence"] or None,
            "scores_A": {c: parse_score(blind[f"{c}_A"]) for c in CRITERIA},
            "scores_B": {c: parse_score(blind[f"{c}_B"]) for c in CRITERIA},
            "comment": blind["comment"],
            "completed_at": blind["completed_at"],
        }

    check("DEC-03", not mapping_errors, "; ".join(mapping_errors))
    check("DEC-04", not mode_errors, "; ".join(mode_errors))
    check("DEC-05", not decode_errors, "; ".join(decode_errors))
    check("DEC-06", not preference_errors, "; ".join(preference_errors))
    check("DEC-07", not score_errors, "; ".join(score_errors))

    # ---- session.json ------------------------------------------------------
    session = src.session
    pack = session.get("pack", {})
    check(
        "SES-01",
        session.get("schema") == 1
        and bool(re.match(r"^BL-\d{8}-[0-9A-F]{6}$", session.get("session_id", "")))
        and pack.get("pairs_count") == PAIRS_COUNT
        and bool(re.match(r"^[0-9a-f]{64}$", pack.get("manifest_sha256", ""))),
        f"schema={session.get('schema')} session_id={session.get('session_id')} pairs_count={pack.get('pairs_count')}",
    )
    order = session.get("randomization", {}).get("pair_order", [])
    decoded_order = [int(row["pack_pair"]) for row in sorted(src.decoded, key=lambda r: int(r["session_pair_number"]))]
    check(
        "SES-02",
        sorted(order) == list(range(1, PAIRS_COUNT + 1)) and order == decoded_order,
        f"pair_order={order} decoded_order={decoded_order}",
    )
    check(
        "SES-03",
        len(src.session_pairs) == PAIRS_COUNT and set(src.session_pairs) == set(src.blind_by_id),
        f"session pairs={len(src.session_pairs)} blind pairs={len(src.blind_by_id)}",
    )
    check("SES-04", not session_errors, "; ".join(session_errors))
    completed = sum(1 for entry in session.get("scores", {}).values() if entry.get("winner") in WINNERS)
    check(
        "SES-05",
        session.get("progress", {}).get("completed_pairs") == PAIRS_COUNT
        and completed == PAIRS_COUNT
        and session.get("status") == "revealed"
        and bool(session.get("revealed_at")),
        f"progress={session.get('progress', {}).get('completed_pairs')} winner_entries={completed} status={session.get('status')}",
    )
    stored_hash = session.get("integrity", {}).get("payload_sha256")
    recomputed_hash = canonical_payload_sha256(session)
    check(
        "SES-06",
        stored_hash == recomputed_hash,
        f"stored={stored_hash} recomputed={recomputed_hash}",
    )
    backup = src.session_backup
    differing_keys = [
        key for key in session
        if key not in ("updated_at", "integrity") and backup.get(key) != session[key]
    ]
    check(
        "SES-07",
        session.get("session_id") == backup.get("session_id")
        and not differing_keys
        and backup.get("integrity", {}).get("payload_sha256") == canonical_payload_sha256(backup),
        f"backup differs only in updated_at/integrity; other differing keys={differing_keys}",
    )

    # ---- key / pair list / pack manifest -----------------------------------
    key_files = [row["file_id"] for row in src.key]
    pair_files = [row["file_X"] for row in src.pairs] + [row["file_Y"] for row in src.pairs]
    key_pair_errors = []
    for pair_number in range(1, PAIRS_COUNT + 1):
        slots = src.key_by_pair.get(pair_number, {})
        modes = sorted(normalize_mode(slots[s]["mode"]) for s in slots) if set(slots) == {"X", "Y"} else []
        if modes != sorted(MODES):
            key_pair_errors.append(f"pair {pair_number}: {modes}")
    check(
        "KEY-01",
        len(src.key) == 2 * PAIRS_COUNT
        and len(set(key_files)) == 2 * PAIRS_COUNT
        and sorted(key_files) == sorted(pair_files)
        and not key_pair_errors,
        f"key rows={len(src.key)} unique={len(set(key_files))} same_as_pairs={sorted(key_files) == sorted(pair_files)} pair_errors={key_pair_errors}",
    )
    check("PACK-01", sha256_file(src.dir / "listening_pack_sha256.txt") == EXPECTED_MANIFEST_SHA256, "listening_pack_sha256.txt == 297690d7...")
    check("PACK-02", sha256_file(src.dir / "listening_key.csv") == EXPECTED_KEY_SHA256, "listening_key.csv == 11453a2d...")
    check("PACK-03", sha256_file(src.dir / "listening_pairs.csv") == EXPECTED_PAIRS_SHA256, "listening_pairs.csv == 3acaa7e3...")
    manifest_entries = {}
    malformed = []
    for line in src.pack_manifest_text.splitlines():
        if not line.strip():
            continue
        match = re.match(r"^([0-9a-f]{64})\s{2}(.+)$", line)
        if not match:
            malformed.append(line[:40])
        else:
            manifest_entries[match.group(2)] = match.group(1)
    check(
        "PACK-04",
        not malformed
        and len(manifest_entries) == 26
        and sum(1 for name in manifest_entries if name.endswith(".wav")) == 24
        and {"pairs.csv", "LISTEN_README.txt"} <= set(manifest_entries),
        f"entries={len(manifest_entries)} wav={sum(1 for n in manifest_entries if n.endswith('.wav'))} malformed={malformed}",
    )
    check(
        "PACK-05",
        pack.get("manifest_sha256") == EXPECTED_MANIFEST_SHA256
        and pack.get("id", "").endswith(EXPECTED_MANIFEST_SHA256[:12]),
        f"session pack id={pack.get('id')} manifest={pack.get('manifest_sha256')}",
    )

    # ---- player's own generated report -------------------------------------
    report = src.player_report

    def report_value(pattern: str):
        match = re.search(pattern, report)
        return match.groups() if match else None

    counts = {
        "pack": report_value(r"Пакет: `([^`]+)`"),
        "manifest": report_value(r"Манифест SHA-256: `([0-9a-f]{64})`"),
        "session": report_value(r"Сессия: `([^`]+)`"),
        "report_date": report_value(r"Дата отчёта: ([^\s]+)"),
        "heard": report_value(r"Прослушано пар: \*\*(\d+) из (\d+)\*\*"),
        "scores": report_value(r"Заполнено оценок: \*\*(\d+) из (\d+)\*\*"),
        "decisions": report_value(r"Общих решений: \*\*(\d+) из (\d+)\*\*"),
        "prefix": report_value(r"\| Prefix \| (\d+) \|"),
        "baseline": report_value(r"\| Baseline \| (\d+) \|"),
        "tie": report_value(r"\| Ничья \| (\d+) \|"),
        "unacceptable": report_value(r"\| Оба неприемлемы \| (\d+) \|"),
    }
    scores_collected = sum(
        1 for row in src.blind for c in CRITERIA for side in ("A", "B") if parse_score(row[f"{c}_{side}"]) is not None
    )
    preferences = list(preference_by_id.values())
    expected_report = {
        "pack": (pack.get("id"),),
        "manifest": (EXPECTED_MANIFEST_SHA256,),
        "session": (session.get("session_id"),),
        "report_date": (session.get("revealed_at"),),
        "heard": (str(PAIRS_COUNT), str(PAIRS_COUNT)),
        "scores": (str(scores_collected), str(PAIRS_COUNT * 2 * len(CRITERIA))),
        "decisions": (str(PAIRS_COUNT), str(PAIRS_COUNT)),
        "prefix": (str(preferences.count("Prefix")),),
        "baseline": (str(preferences.count("Baseline")),),
        "tie": (str(preferences.count("Ничья")),),
        "unacceptable": ("0",),
    }
    report_errors = [f"{name}: report={counts[name]} expected={value}" for name, value in expected_report.items() if counts[name] != value]
    check("REP-01", not report_errors, "; ".join(report_errors))

    return checks, pair_detail, preference_by_id, scores_collected


# --------------------------------------------------------------------- summary
def _criterion_stats(src: Sources, pair_detail: dict[str, dict]) -> dict:
    stats = {}
    for criterion in CRITERIA:
        values = {"prefix": [], "baseline": []}
        for detail in pair_detail.values():
            for side, key in (("A", "mode_A"), ("B", "mode_B")):
                value = detail[f"scores_{side}"][criterion]
                if value is not None:
                    values[normalize_mode(detail[key])].append(value)
        entry = {}
        for mode in MODES:
            vals = sorted(values[mode])
            entry[mode] = {
                "n": len(vals),
                "values": vals,
                "distribution": {str(v): vals.count(v) for v in sorted(set(vals))},
                "mean": (sum(vals) / len(vals)) if vals else None,
                "median": statistics.median(vals) if vals else None,
            }
        stats[criterion] = entry
    return stats


def _sign_test(prefix_wins: int, baseline_wins: int) -> dict | None:
    decided = prefix_wins + baseline_wins
    if decided == 0:
        return None
    p_ge = sum(math.comb(decided, k) for k in range(prefix_wins, decided + 1)) / (2 ** decided)
    p_le = sum(math.comb(decided, k) for k in range(0, prefix_wins + 1)) / (2 ** decided)
    return {
        "decided_pairs": decided,
        "prefix_wins": prefix_wins,
        "baseline_wins": baseline_wins,
        "one_sided_prefix_p": p_ge,
        "two_sided_p": min(1.0, 2 * min(p_ge, p_le)),
        "model": "exact binomial, H0 p=0.5 per decided pair, ties excluded, independent pairs assumed",
        "interpretation": "not significant" if min(1.0, 2 * min(p_ge, p_le)) > ALPHA else "significant under the stated model",
    }


def compute_summary(src: Sources, pair_detail: dict[str, dict], preferences: dict[str, str], scores_collected: int) -> dict:
    preference_values = list(preferences.values())
    prefix_wins = preference_values.count("Prefix")
    baseline_wins = preference_values.count("Baseline")
    ties = preference_values.count("Ничья")
    unacceptable = len(preference_values) - prefix_wins - baseline_wins - ties
    decided = prefix_wins + baseline_wins
    criteria = _criterion_stats(src, pair_detail)
    confidences = {"high": 0, "medium": 0, "low": 0, "not_set": 0}
    for row in src.blind:
        confidence = (row["confidence"] or "").strip()
        confidences[confidence if confidence in CONFIDENCES else "not_set"] += 1

    ordered_items = sorted(pair_detail.items(), key=lambda item: item[1]["session_pair_number"])
    ordered = [detail for _, detail in ordered_items]
    theme_scan = {}
    for name, pattern in COMMENT_THEMES:
        theme_scan[name] = [d["session_pair_number"] for d in ordered if pattern.search(d["comment"])]

    return {
        "schema": 1,
        "session_id": src.session.get("session_id"),
        "player_version": src.session.get("utility", {}).get("version"),
        "pack_id": src.session.get("pack", {}).get("id"),
        "pack_manifest_sha256": src.session.get("pack", {}).get("manifest_sha256"),
        "pairs": PAIRS_COUNT,
        "completed_pairs": src.session.get("progress", {}).get("completed_pairs"),
        "rated_pairs": len(preferences),
        "prefix_wins": prefix_wins,
        "baseline_wins": baseline_wins,
        "ties": ties,
        "both_unacceptable": unacceptable,
        "prefix_win_pairs": [pid for pid, p in preferences.items() if p == "Prefix"],
        "baseline_win_pairs": [pid for pid, p in preferences.items() if p == "Baseline"],
        "tie_pairs": [pid for pid, p in preferences.items() if p == "Ничья"],
        "preference_shares": {
            "of_all_pairs": {
                "prefix": prefix_wins / PAIRS_COUNT,
                "baseline": baseline_wins / PAIRS_COUNT,
                "tie": ties / PAIRS_COUNT,
            },
            "of_decided_pairs": {
                "decided": decided,
                "prefix": (prefix_wins / decided) if decided else None,
                "baseline": (baseline_wins / decided) if decided else None,
            },
        },
        "listener_confidence": confidences,
        "criterion_scores": criteria,
        "criterion_scores_collected": scores_collected,
        "criterion_scores_possible": PAIRS_COUNT * 2 * len(CRITERIA),
        "sign_test": _sign_test(prefix_wins, baseline_wins),
        "pair_ids": [pair_id for pair_id, _ in ordered_items],
        "comment_theme_scan": {
            "note": (
                "heuristic keyword scan of the owner's free-text comments; it lists session pair "
                "numbers only and is NOT a per-mode attribution - the owner never named variant A or B"
            ),
            "themes": theme_scan,
        },
        "pairs_detail": [{"pair_id": pair_id, **detail} for pair_id, detail in ordered_items],
    }


def gate_status(check_status: str, prefix_wins: int, baseline_wins: int) -> str:
    if check_status != "PASS":
        return "BLOCKED"
    if baseline_wins > prefix_wins:
        return "FAIL"
    decided = prefix_wins + baseline_wins
    test = _sign_test(prefix_wins, baseline_wins)
    if decided >= MIN_DECIDED_PAIRS_FOR_PASS and test and test["one_sided_prefix_p"] <= ALPHA and prefix_wins > baseline_wins:
        return "PASS"
    return "INCONCLUSIVE"


def build_summary(src: Sources) -> dict:
    checks, pair_detail, preferences, scores_collected = validate_sources(src)
    issues = [f"{c['id']}: {c['detail']}" for c in checks if c["status"] != "PASS"]
    summary = compute_summary(src, pair_detail, preferences, scores_collected)
    summary["integrity_issues"] = issues
    summary["check_status"] = "PASS" if not issues else "FAIL"
    summary["human_listening_gate"] = gate_status(summary["check_status"], summary["prefix_wins"], summary["baseline_wins"])
    summary["production_integration_supported"] = summary["human_listening_gate"] == "PASS"
    return summary


# ------------------------------------------------------------ package integrity
def verify_package_integrity(package_dir: Path) -> dict:
    manifest_path = package_dir / INTEGRITY_FILE
    if not manifest_path.exists():
        return {"id": "PKG-01", "status": "FAIL", "detail": f"{INTEGRITY_FILE} missing"}
    entries = {}
    duplicates = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = re.match(r"^([0-9a-f]{64})\s{2}(.+)$", line)
        if not match:
            return {"id": "PKG-01", "status": "FAIL", "detail": f"malformed line: {line[:60]}"}
        name = match.group(2)
        if name in entries:
            duplicates.append(name)
        entries[name] = match.group(1)
    actual_files = {
        str(path.relative_to(package_dir)).replace("\\", "/")
        for path in package_dir.rglob("*")
        if path.is_file()
        and path.name != INTEGRITY_FILE
        and "__pycache__" not in path.parts
    }
    missing = sorted(set(entries) - actual_files)
    unlisted = sorted(actual_files - set(entries))
    mismatched = [
        name for name in sorted(set(entries) & actual_files)
        if sha256_file(package_dir / name) != entries[name]
    ]
    if duplicates or missing or unlisted or mismatched:
        return {
            "id": "PKG-02",
            "status": "FAIL",
            "detail": f"duplicates={duplicates} missing={missing} unlisted={unlisted} mismatched={mismatched}",
        }
    return {"id": "PKG-02", "status": "PASS", "detail": f"{len(entries)} files match {INTEGRITY_FILE}"}


def write_integrity_manifest(package_dir: Path) -> Path:
    files = sorted(
        str(path.relative_to(package_dir)).replace("\\", "/")
        for path in package_dir.rglob("*")
        if path.is_file() and path.name != INTEGRITY_FILE and "__pycache__" not in path.parts
    )
    lines = [f"{sha256_file(package_dir / name)}  {name}" for name in files]
    target = package_dir / INTEGRITY_FILE
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


# ------------------------------------------------------------------- pack check
def verify_pack(pack_dir: Path, manifest_path: Path) -> dict:
    entries = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([0-9a-f]{64})\s{2}(.+)$", line)
        if match:
            entries[match.group(2)] = match.group(1)
    missing, mismatched, bad_format = [], [], []
    durations = []
    for name, expected in sorted(entries.items()):
        path = pack_dir / name
        if not path.exists():
            missing.append(name)
            continue
        if sha256_file(path) != expected:
            mismatched.append(name)
            continue
        if name.endswith(".wav"):
            try:
                with wave.open(str(path), "rb") as handle:
                    if (handle.getnchannels(), handle.getsampwidth(), handle.getframerate()) != (1, 2, 44100):
                        bad_format.append(name)
                    else:
                        durations.append(handle.getnframes() / handle.getframerate())
            except wave.Error as exc:
                bad_format.append(f"{name}: {exc}")
    if missing or mismatched or bad_format:
        return {"id": "PACK-06", "status": "FAIL", "detail": f"missing={missing} mismatched={mismatched} bad_wav={bad_format}"}
    return {
        "id": "PACK-06",
        "status": "PASS",
        "detail": f"{len(entries)} files SHA-256 match; 24 WAV mono/16-bit/44.1 kHz, {min(durations):.2f}-{max(durations):.2f} s",
    }


# ------------------------------------------------------------------------ main
def verify(package_dir: Path, pack_dir: Path | None, verbose: bool) -> int:
    src = Sources(package_dir)
    checks, _, _, _ = validate_sources(src)
    checks.append(verify_package_integrity(package_dir))
    if pack_dir is not None:
        checks.append(verify_pack(pack_dir, package_dir / "listening_pack_sha256.txt"))

    summary_path = package_dir / SUMMARY_FILE
    if summary_path.exists():
        committed = read_json(summary_path)
        recomputed = build_summary(src)
        if committed == recomputed:
            checks.append({"id": "SUM-01", "status": "PASS", "detail": "recomputed summary equals committed human_gate_summary.json"})
        else:
            differing = [k for k in set(committed) | set(recomputed) if committed.get(k) != recomputed.get(k)]
            checks.append({"id": "SUM-01", "status": "FAIL", "detail": f"differing fields: {sorted(differing)}"})
    else:
        checks.append({"id": "SUM-01", "status": "FAIL", "detail": f"{SUMMARY_FILE} missing"})

    failed = [c for c in checks if c["status"] != "PASS"]
    for entry in checks:
        if verbose or entry["status"] != "PASS":
            print(f"[{entry['status']}] {entry['id']}: {entry['detail']}")
    print(f"\nchecks: {len(checks) - len(failed)} PASS, {len(failed)} FAIL")
    return 0 if not failed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--package-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--pack-dir", type=Path, default=None, help="external listening_pack directory (24 WAV) for the optional audio check")
    parser.add_argument("--write-summary", action="store_true", help="regenerate human_gate_summary.json from the source data")
    parser.add_argument("--write-integrity", action="store_true", help="regenerate integrity_manifest.sha256")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    package_dir = args.package_dir.resolve()
    if args.write_summary:
        summary = build_summary(Sources(package_dir))
        (package_dir / SUMMARY_FILE).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"wrote {package_dir / SUMMARY_FILE}")
    if args.write_integrity:
        print(f"wrote {write_integrity_manifest(package_dir)}")
    if args.write_summary or args.write_integrity:
        return 0
    return verify(package_dir, args.pack_dir, args.verbose)


if __name__ == "__main__":
    sys.exit(main())
