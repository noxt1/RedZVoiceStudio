"""Functional tests of the Auraloom Blind Listening Player (research only).

Run from the utility directory:
  python -m unittest discover -s tests -v

The tests use the real listening pack on B: (read-only). Every session write
goes to a temporary directory. If the pack is absent they are skipped.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from blindplayer.pack import (  # noqa: E402
    DEFAULT_KEY,
    DEFAULT_MANIFEST,
    DEFAULT_PACK_DIR,
    EXPECTED_MANIFEST_SHA256,
    PackError,
    load_pack,
    sha256_file,
)
from blindplayer.session import (  # noqa: E402
    BLIND_CSV,
    BLIND_JSON,
    CONFIDENCES,
    CRITERIA,
    DECODED_CSV,
    DECODED_JSON,
    REPORT_MD,
    SESSION_FILE,
    Session,
    SessionError,
    RevealError,
    start_new_session,
)
from blindplayer.report import decode_rows  # noqa: E402

PACK_DIR = os.environ.get("AURALOOM_BLIND_PACK", DEFAULT_PACK_DIR)
MANIFEST = os.environ.get("AURALOOM_BLIND_MANIFEST", DEFAULT_MANIFEST)
KEY = os.environ.get("AURALOOM_BLIND_KEY", DEFAULT_KEY)
HAVE_PACK = (
    os.path.isdir(PACK_DIR)
    and os.path.isfile(MANIFEST)
    and os.path.isfile(KEY)
)

FORBIDDEN = ("prefix", "baseline", ".wav")


def require_pack(testcase: unittest.TestCase) -> None:
    if not HAVE_PACK:
        testcase.skipTest(f"listening pack not found at {PACK_DIR}")


def snapshot_pack() -> dict[str, str]:
    files = {}
    for name in sorted(os.listdir(PACK_DIR)):
        path = os.path.join(PACK_DIR, name)
        if os.path.isfile(path):
            files[path] = sha256_file(path)
    files[MANIFEST] = sha256_file(MANIFEST)
    files[KEY] = sha256_file(KEY)
    return files


class PackIntegrityMixin:
    """Every test class compares the source pack/key/manifest before/after."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._pack_before = snapshot_pack()

    @classmethod
    def tearDownClass(cls) -> None:
        after = snapshot_pack()
        if after != cls._pack_before:
            changed = sorted(set(after) ^ set(cls._pack_before)) + [
                k for k in after if k in cls._pack_before and after[k] != cls._pack_before[k]
            ]
            raise AssertionError(f"source pack/key/manifest changed: {changed}")


class TestPackValidation(PackIntegrityMixin, unittest.TestCase):
    def setUp(self) -> None:
        require_pack(self)

    def test_pack_valid_exact_24_wav_12_pairs(self) -> None:
        pack = load_pack(PACK_DIR, MANIFEST, KEY)
        self.assertEqual(len(pack.pairs), 12)
        self.assertEqual(len(pack.wav_paths), 24)
        self.assertEqual(pack.manifest_sha256, EXPECTED_MANIFEST_SHA256)
        self.assertTrue(pack.pack_id.startswith("blind-pack-"))
        self.assertEqual(pack.modes, ["baseline", "prefix"])
        wavs = [n for n in os.listdir(PACK_DIR) if n.lower().endswith(".wav")]
        self.assertEqual(len(wavs), 24)
        with open(os.path.join(PACK_DIR, "pairs.csv"), newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 12)
        referenced = {r["file_X"] for r in rows} | {r["file_Y"] for r in rows}
        self.assertEqual(referenced, {n[:-4] for n in wavs})

    def test_manifest_sha_matches_expected(self) -> None:
        self.assertEqual(sha256_file(MANIFEST), EXPECTED_MANIFEST_SHA256)

    def _copy_pack(self, tmp: str) -> tuple[str, str, str]:
        pack_copy = os.path.join(tmp, "listening_pack")
        shutil.copytree(PACK_DIR, pack_copy)
        manifest = os.path.join(tmp, "listening_pack_sha256.txt")
        key = os.path.join(tmp, "listening_key.csv")
        shutil.copyfile(MANIFEST, manifest)
        shutil.copyfile(KEY, key)
        return pack_copy, manifest, key

    def test_tampered_wav_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir, manifest, key = self._copy_pack(tmp)
            wav = sorted(n for n in os.listdir(pack_dir) if n.endswith(".wav"))[0]
            with open(os.path.join(pack_dir, wav), "ab") as fh:
                fh.write(b"\x00")
            with self.assertRaises(PackError):
                load_pack(pack_dir, manifest, key)

    def test_missing_wav_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir, manifest, key = self._copy_pack(tmp)
            wav = sorted(n for n in os.listdir(pack_dir) if n.endswith(".wav"))[0]
            os.unlink(os.path.join(pack_dir, wav))
            with self.assertRaises(PackError):
                load_pack(pack_dir, manifest, key)

    def test_tampered_key_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir, manifest, key = self._copy_pack(tmp)
            with open(key, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))
            for row in rows[1:]:
                if row[3] == "prefix":
                    row[3] = "baseline"
                    break
            with open(key, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerows(rows)
            with self.assertRaises(PackError):
                load_pack(pack_dir, manifest, key)

    def test_tampered_manifest_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir, manifest, key = self._copy_pack(tmp)
            with open(manifest, encoding="utf-8") as fh:
                text = fh.read()
            with open(manifest, "w", encoding="utf-8") as fh:
                fh.write(text.replace("LISTEN_README.txt", "LISTEN_README.tx_", 1))
            with self.assertRaises(PackError):
                load_pack(pack_dir, manifest, key)


def _sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _write_silent_wav(path: str, seconds: float = 0.2) -> None:
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * int(16000 * seconds))


def build_generic_pack(root: str, pair_count: int = 2) -> tuple[str, str, str]:
    """Synthetic pack with an arbitrary pair count and arbitrary mode names."""
    pack_dir = os.path.join(root, "listening_pack")
    os.makedirs(pack_dir)
    file_ids = [f"{i:08x}" for i in range(1, pair_count * 2 + 1)]
    pair_rows, key_rows = [], []
    for index in range(pair_count):
        pair = index + 1
        file_x, file_y = file_ids[2 * index], file_ids[2 * index + 1]
        pair_rows.append({"pair": pair, "file_X": file_x, "file_Y": file_y})
        for slot, file_id in (("X", file_x), ("Y", file_y)):
            mode = "engine_a" if (index + (slot == "Y")) % 2 == 0 else "engine_b"
            key_rows.append(
                {
                    "pair": pair,
                    "file_id": file_id,
                    "slot": slot,
                    "mode": mode,
                    "phrase_id": f"p{pair}",
                    "text": f"Фраза {pair}",
                }
            )
            _write_silent_wav(os.path.join(pack_dir, f"{file_id}.wav"))
    with open(os.path.join(pack_dir, "pairs.csv"), "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["pair", "file_X", "file_Y"])
        writer.writeheader()
        writer.writerows(pair_rows)
    key = os.path.join(root, "listening_key.csv")
    with open(key, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["pair", "file_id", "slot", "mode", "phrase_id", "text"]
        )
        writer.writeheader()
        writer.writerows(key_rows)
    manifest = os.path.join(root, "listening_pack_sha256.txt")
    with open(manifest, "w", encoding="utf-8") as fh:
        for name in sorted(os.listdir(pack_dir)):
            fh.write(f"{_sha256(os.path.join(pack_dir, name))}  {name}\n")
    return pack_dir, manifest, key


class TestGenericPack(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_two_pair_pack_with_arbitrary_modes(self) -> None:
        pack_dir, manifest, key = build_generic_pack(self.tmp, pair_count=2)
        pack = load_pack(pack_dir, manifest, key)
        self.assertEqual(len(pack.pairs), 2)
        self.assertEqual(len(pack.wav_paths), 4)
        self.assertEqual(pack.modes, ["engine_a", "engine_b"])

        results = os.path.join(self.tmp, "results")
        session = Session.create(pack, results, seed=5)
        self.assertEqual(len(session.pair_ids_in_order()), 2)
        for pair_id in session.pair_ids_in_order():
            session.set_winner(pair_id, "A")
        session.finish_and_save()
        session.reveal(confirmed=True)
        with open(session.decoded_json_path, encoding="utf-8") as fh:
            decoded = json.load(fh)
        self.assertEqual(len(decoded["hidden_mapping"]), 2)
        with open(session.report_path, encoding="utf-8") as fh:
            report = fh.read()
        self.assertIn("engine_a", report)
        self.assertIn("engine_b", report)

    def test_pair_count_mismatch_detected(self) -> None:
        pack_dir, manifest, key = build_generic_pack(self.tmp, pair_count=3)
        wav = sorted(n for n in os.listdir(pack_dir) if n.endswith(".wav"))[0]
        with open(os.path.join(pack_dir, wav), "ab") as fh:
            fh.write(b"\x00")
        with self.assertRaises(PackError):
            load_pack(pack_dir, manifest, key)


class TestRandomization(unittest.TestCase):
    def setUp(self) -> None:
        require_pack(self)
        self.pack = load_pack(PACK_DIR, MANIFEST, KEY)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create(self, seed: int, name: str) -> Session:
        return Session.create(self.pack, os.path.join(self.tmp, name), seed=seed)

    def test_pair_order_is_a_permutation_and_seeded(self) -> None:
        one = self._create(11, "one")
        two = self._create(22, "two")
        again = self._create(11, "again")
        self.assertEqual(sorted(one.pair_order()), list(range(1, 13)))
        self.assertNotEqual(one.pair_order(), two.pair_order())
        self.assertEqual(one.pair_order(), again.pair_order())

    def test_ab_assignment_is_randomized_and_seeded(self) -> None:
        one = self._create(11, "one")
        two = self._create(22, "two")
        again = self._create(11, "again")
        mapping_one = {pid: (e["file_A"], e["file_B"]) for pid, e in one.data["randomization"]["pairs"].items()}
        mapping_two = {pid: (e["file_A"], e["file_B"]) for pid, e in two.data["randomization"]["pairs"].items()}
        mapping_again = {pid: (e["file_A"], e["file_B"]) for pid, e in again.data["randomization"]["pairs"].items()}
        self.assertNotEqual(mapping_one, mapping_two)
        self.assertEqual(mapping_one, mapping_again)
        slots = {e["slot_A"] for e in one.data["randomization"]["pairs"].values()}
        self.assertEqual(slots, {"X", "Y"}, "both A/B orientations must occur")

    def test_blind_ids_are_opaque(self) -> None:
        session = self._create(33, "opaque")
        file_ids = set(self.pack.wav_paths)
        for pair_id, entry in session.data["randomization"]["pairs"].items():
            self.assertRegex(pair_id, r"^BP-[0-9A-F]{6}$")
            self.assertRegex(entry["variant_A_id"], r"^VA-[0-9A-F]{8}$")
            self.assertRegex(entry["variant_B_id"], r"^VB-[0-9A-F]{8}$")
            self.assertNotIn(entry["file_A"], pair_id)
            self.assertNotIn(entry["file_B"], pair_id)
            self.assertIn(entry["file_A"], file_ids)
            self.assertIn(entry["file_B"], file_ids)

    def test_seed_is_stored_once_and_restored(self) -> None:
        session = self._create(44, "seed")
        seed = session.seed
        loaded = Session.load(self.pack, session.results_dir)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.seed, seed)
        self.assertEqual(loaded.pair_order(), session.pair_order())


class TestPersistence(unittest.TestCase):
    def setUp(self) -> None:
        require_pack(self)
        self.pack = load_pack(PACK_DIR, MANIFEST, KEY)
        self._tmp = tempfile.TemporaryDirectory()
        self.results = os.path.join(self._tmp.name, "results")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_restore_keeps_order_mapping_progress_and_partial_scores(self) -> None:
        session = Session.create(self.pack, self.results, seed=77)
        pair_id = session.current_pair_id()
        session.set_score(pair_id, "A", "naturalness", 4)
        session.set_score(pair_id, "B", "intonation", 2)
        session.set_comment(pair_id, "частичный комментарий")
        session.save()

        restored = Session.load(self.pack, self.results)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.seed, session.seed)
        self.assertEqual(restored.pair_order(), session.pair_order())
        self.assertEqual(restored.current_pair_id(), pair_id)
        entry = restored.pair_scores(pair_id)
        self.assertEqual(entry["A"]["naturalness"], 4)
        self.assertEqual(entry["B"]["intonation"], 2)
        self.assertEqual(entry["comment"], "частичный комментарий")
        self.assertIsNone(entry["winner"])

    def test_completed_pair_survives_restart(self) -> None:
        session = Session.create(self.pack, self.results, seed=78)
        pair_id = session.current_pair_id()
        session.set_winner(pair_id, "A")
        session.save()
        restored = Session.load(self.pack, self.results)
        self.assertEqual(restored.completed_pairs(), 1)
        self.assertEqual(restored.pair_scores(pair_id)["winner"], "A")
        self.assertEqual(restored.pair_entry(pair_id), session.pair_entry(pair_id))

    def test_backup_recovery_when_primary_is_corrupt(self) -> None:
        session = Session.create(self.pack, self.results, seed=79)
        session.set_comment(session.current_pair_id(), "первое")
        session.save()  # backup now holds the previous state
        session.set_comment(session.current_pair_id(), "второе")
        session.save()
        with open(os.path.join(self.results, SESSION_FILE), "w", encoding="utf-8") as fh:
            fh.write("{ broken json")
        restored = Session.load(self.pack, self.results)
        self.assertIsNotNone(restored)
        self.assertTrue(restored.recovered_from_backup)
        self.assertEqual(restored.seed, session.seed)

    def test_corrupt_session_is_not_silently_rerandomized(self) -> None:
        session = Session.create(self.pack, self.results, seed=80)
        session.save()
        for name in (SESSION_FILE, "session.json.bak"):
            with open(os.path.join(self.results, name), "w", encoding="utf-8") as fh:
                fh.write("{ broken")
        with self.assertRaises(SessionError):
            Session.load(self.pack, self.results)
        # no new session was created behind the user's back
        with open(os.path.join(self.results, SESSION_FILE), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "{ broken")

    def test_no_files_means_no_session(self) -> None:
        self.assertIsNone(Session.load(self.pack, self.results))

    def test_new_session_refused_while_unfinished(self) -> None:
        Session.create(self.pack, self.results, seed=81)
        with self.assertRaises(SessionError):
            start_new_session(self.pack, self.results, seed=82)

    def test_new_session_archives_completed_results(self) -> None:
        session = Session.create(self.pack, self.results, seed=83)
        for pair_id in session.pair_ids_in_order():
            session.set_winner(pair_id, "A")
        session.finish_and_save()
        fresh = start_new_session(self.pack, self.results, seed=84)
        self.assertEqual(fresh.seed, 84)
        archives = [n for n in os.listdir(self.results) if n.startswith("archive-")]
        self.assertEqual(len(archives), 1)
        archived = os.listdir(os.path.join(self.results, archives[0]))
        self.assertIn(SESSION_FILE, archived)
        self.assertIn(BLIND_CSV, archived)
        self.assertIn(BLIND_JSON, archived)


class TestFlowAndReport(unittest.TestCase):
    def setUp(self) -> None:
        require_pack(self)
        self.pack = load_pack(PACK_DIR, MANIFEST, KEY)
        self._tmp = tempfile.TemporaryDirectory()
        self.results = os.path.join(self._tmp.name, "results")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _fill(self, session: Session, winners: list[str], scores: dict | None = None) -> None:
        for index, pair_id in enumerate(session.pair_ids_in_order()):
            session.set_winner(pair_id, winners[index % len(winners)])
            if scores:
                for variant, criterion, value in scores.get(index, []):
                    session.set_score(pair_id, variant, criterion, value)
            session.set_confidence(pair_id, CONFIDENCES[index % len(CONFIDENCES)])
            if index % 3 == 0:
                session.set_comment(pair_id, f"Комментарий, «тест» {index + 1}")
        session.save()

    def test_next_requires_overall_decision(self) -> None:
        session = Session.create(self.pack, self.results, seed=91)
        pair_id = session.current_pair_id()
        self.assertIsNone(session.pair_scores(pair_id)["winner"])
        session.set_winner(pair_id, "tie")
        self.assertEqual(session.completed_pairs(), 1)

    def test_reveal_refused_early_and_unconfirmed(self) -> None:
        session = Session.create(self.pack, self.results, seed=92)
        for pair_id in session.pair_ids_in_order()[:11]:
            session.set_winner(pair_id, "A")
        session.save()
        with self.assertRaises(RevealError):
            session.reveal(confirmed=True)
        self.assertFalse(os.path.exists(session.decoded_csv_path))
        self.assertFalse(os.path.exists(session.decoded_json_path))
        self.assertFalse(os.path.exists(session.report_path))
        for pair_id in session.pair_ids_in_order():
            session.set_winner(pair_id, "A")
        session.save()
        with self.assertRaises(RevealError):
            session.reveal(confirmed=False)
        self.assertFalse(os.path.exists(session.decoded_csv_path))
        self.assertFalse(os.path.exists(session.decoded_json_path))

    def test_finish_save_then_reveal(self) -> None:
        session = Session.create(self.pack, self.results, seed=93)
        self._fill(session, ["A", "B", "tie", "both_unacceptable"])
        session.finish_and_save()
        self.assertTrue(os.path.exists(session.blind_csv_path))
        self.assertTrue(os.path.exists(session.blind_json_path))
        self.assertFalse(os.path.exists(session.decoded_csv_path))
        self.assertFalse(os.path.exists(session.decoded_json_path))
        self.assertFalse(os.path.exists(session.report_path))

        result = session.reveal(confirmed=True)
        self.assertEqual(len(result["decoded"]), 12)
        self.assertTrue(os.path.exists(session.decoded_csv_path))
        self.assertTrue(os.path.exists(session.decoded_json_path))
        self.assertTrue(os.path.exists(session.report_path))
        self.assertEqual(session.status, "revealed")

        with open(session.decoded_csv_path, newline="", encoding="utf-8-sig") as fh:
            decoded = list(csv.DictReader(fh))
        self.assertEqual(len(decoded), 12)
        with open(session.blind_csv_path, newline="", encoding="utf-8-sig") as fh:
            blind = list(csv.DictReader(fh))
        self.assertEqual(len(blind), 12)
        by_pair = {row["pair_id"]: row for row in blind}
        for row in decoded:
            blind_row = by_pair[row["pair_id"]]
            labels = {"prefix": "Prefix", "baseline": "Baseline"}
            self.assertEqual(row["file_A"], session.pair_entry(row["pair_id"])["file_A"])
            self.assertEqual(row["mode_A"], self.pack.mode_for(int(row["pack_pair"]), row["file_A"]))
            self.assertEqual(row["mode_B"], self.pack.mode_for(int(row["pack_pair"]), row["file_B"]))
            self.assertEqual(row["mode_A_label"], labels[row["mode_A"]])
            self.assertEqual(row["mode_B_label"], labels[row["mode_B"]])
            self.assertNotEqual(row["mode_A"], row["mode_B"])
            self.assertEqual(blind_row["winner"], row["winner"])
            self.assertEqual(blind_row["pair_number"], row["pair_number"])

    def test_blind_csv_has_no_origin_information(self) -> None:
        session = Session.create(self.pack, self.results, seed=94)
        self._fill(session, ["A", "B"])
        session.finish_and_save()
        with open(session.blind_csv_path, encoding="utf-8-sig") as fh:
            text = fh.read()
        lowered = text.lower()
        for token in FORBIDDEN:
            self.assertNotIn(token, lowered)
        for file_id in self.pack.wav_paths:
            self.assertNotIn(file_id, text)
        self.assertNotIn(os.path.basename(PACK_DIR).lower(), lowered)
        header = text.splitlines()[0]
        self.assertEqual(
            header,
            "session_id,pair_number,pair_id,variant_A_id,variant_B_id,"
            "pair_completed,winner,is_tie,is_cannot,pair_valid,pair_invalid_reason,"
            "confidence,comment,completed_at,"
            "naturalness_A,pronunciation_A,intonation_A,artifacts_A,intelligibility_A,"
            "naturalness_B,pronunciation_B,intonation_B,artifacts_B,intelligibility_B",
        )
        with open(session.blind_json_path, encoding="utf-8") as fh:
            payload = json.load(fh)
        json_text = json.dumps(payload, ensure_ascii=False).lower()
        for token in FORBIDDEN:
            self.assertNotIn(token, json_text)
        for file_id in self.pack.wav_paths:
            self.assertNotIn(file_id, json_text)
        self.assertEqual(payload["test_id"], session.session_id)
        self.assertEqual(payload["pairs_total"], 12)
        self.assertEqual(payload["pairs_completed"], 12)
        self.assertEqual(payload["completion"], "complete")
        self.assertTrue(all("pair_number" in row for row in payload["pairs"]))

    def test_cannot_and_pair_validity_persist_and_export(self) -> None:
        session = Session.create(self.pack, self.results, seed=110)
        pair_id = session.current_pair_id()
        session.set_winner(pair_id, "cannot")
        session.set_pair_valid(pair_id, False, "phrases_differ")
        session.set_comment(pair_id, "разные фразы")
        session.save()

        restored = Session.load(self.pack, self.results)
        entry = restored.pair_scores(pair_id)
        self.assertEqual(entry["winner"], "cannot")
        self.assertFalse(entry["pair_valid"])
        self.assertEqual(entry["pair_invalid_reason"], "phrases_differ")

        with open(restored.blind_json_path, encoding="utf-8") as fh:
            payload = json.load(fh)
        row = next(r for r in payload["pairs"] if r["pair_id"] == pair_id)
        self.assertTrue(row["is_cannot"])
        self.assertFalse(row["is_tie"])
        self.assertFalse(row["pair_valid"])
        self.assertTrue(row["completed"])
        self.assertEqual(row["comment"], "разные фразы")
        self.assertEqual(payload["pairs_completed"], 1)

        with open(restored.blind_csv_path, newline="", encoding="utf-8-sig") as fh:
            csv_row = next(r for r in csv.DictReader(fh) if r["pair_id"] == pair_id)
        self.assertEqual(csv_row["is_cannot"], "true")
        self.assertEqual(csv_row["pair_valid"], "false")
        self.assertEqual(csv_row["pair_invalid_reason"], "phrases_differ")

    def test_json_exports_after_save_and_reveal(self) -> None:
        session = Session.create(self.pack, self.results, seed=111)
        pair_id = session.current_pair_id()
        session.set_winner(pair_id, "A")
        session.save()
        self.assertTrue(os.path.exists(session.blind_json_path))
        self.assertFalse(os.path.exists(session.decoded_json_path))
        self._fill(session, ["A", "B"])
        session.finish_and_save()
        session.reveal(confirmed=True)
        self.assertTrue(os.path.exists(session.decoded_json_path))
        with open(session.decoded_json_path, encoding="utf-8") as fh:
            decoded = json.load(fh)
        self.assertEqual(decoded["test_id"], session.session_id)
        self.assertEqual(len(decoded["hidden_mapping"]), 12)
        self.assertEqual(
            {row["mode_A"] for row in decoded["hidden_mapping"]}
            | {row["mode_B"] for row in decoded["hidden_mapping"]},
            {"prefix", "baseline"},
        )
        for row in decoded["hidden_mapping"]:
            self.assertIn(row["file_A"], self.pack.wav_paths)
            self.assertIn(row["file_B"], self.pack.wav_paths)
            self.assertNotEqual(row["mode_A"], row["mode_B"])
        self.assertIsInstance(decoded["pairs"][0]["pair_valid"], bool)

    def test_session_json_contains_no_mode_names(self) -> None:
        session = Session.create(self.pack, self.results, seed=95)
        with open(session.session_path, encoding="utf-8") as fh:
            lowered = fh.read().lower()
        self.assertNotIn("prefix", lowered)
        self.assertNotIn("baseline", lowered)

    def test_skipped_scores_are_not_treated_as_positive(self) -> None:
        session = Session.create(self.pack, self.results, seed=96)
        for index, pair_id in enumerate(session.pair_ids_in_order()):
            session.set_winner(pair_id, "B")
            if index == 0:
                session.set_score(pair_id, "B", "naturalness", 5)
        session.finish_and_save()
        session.reveal(confirmed=True)
        with open(session.report_path, encoding="utf-8") as fh:
            report = fh.read()
        rows = [line for line in report.splitlines() if line.startswith("| Естественность |")]
        self.assertEqual(len(rows), 1, report)
        self.assertRegex(
            rows[0],
            r"\| Естественность \| (5\.00 \(1\) \| нет оценок \(0\)|нет оценок \(0\) \| 5\.00 \(1\)) \|",
        )
        self.assertIn("Пропущенные критерии не считались положительными", report)
        self.assertEqual(session.provided_ratings(), 1)

    def test_report_counts_and_disclaimers(self) -> None:
        session = Session.create(self.pack, self.results, seed=97)
        self._fill(
            session,
            ["A", "B", "A", "tie", "B", "both_unacceptable"],
            scores={0: [("A", "naturalness", 1)], 1: [("B", "intonation", 2)]},
        )
        session.finish_and_save()
        session.reveal(confirmed=True)
        with open(session.report_path, encoding="utf-8") as fh:
            report = fh.read()

        decoded = decode_rows(self.pack, session)
        expected = {"Prefix": 0, "Baseline": 0, "Ничья": 0, "Оба неприемлемы": 0}
        for row in decoded:
            if row["user_preference"] in expected:
                expected[row["user_preference"]] += 1
        for label, count in expected.items():
            self.assertIn(f"| {label} | {count} |", report)
        self.assertIn("не является объективной метрикой качества", report)
        self.assertIn("предварительная человеческая оценка", report)
        self.assertIn("не доказывает отсутствие дефектов", report)
        self.assertIn("Пара 1", report)
        self.assertIn("«Комментарий, «тест» 1»", report)

    def test_explicit_defects_listed(self) -> None:
        session = Session.create(self.pack, self.results, seed=98)
        for pair_id in session.pair_ids_in_order():
            session.set_winner(pair_id, "tie")
        first = session.pair_ids_in_order()[0]
        session.set_score(first, "A", "artifacts", 1)
        session.save()
        session.reveal(confirmed=True)
        with open(session.report_path, encoding="utf-8") as fh:
            report = fh.read()
        self.assertIn("## Явные дефекты, отмеченные слушателем", report)
        self.assertIn("«Без обрывов и артефактов» = 1", report)

    def test_decoded_csv_never_overwritten(self) -> None:
        session = Session.create(self.pack, self.results, seed=99)
        self._fill(session, ["A"])
        session.finish_and_save()
        session.reveal(confirmed=True)
        with open(session.decoded_csv_path, encoding="utf-8-sig") as fh:
            original = fh.read()
        with self.assertRaises(RevealError):
            session.reveal(confirmed=True)
        with open(session.decoded_csv_path, encoding="utf-8-sig") as fh:
            self.assertEqual(fh.read(), original)


class TestPlayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_pack(cls)
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.pack = load_pack(PACK_DIR, MANIFEST, KEY)
        cls.file_ids = sorted(cls.pack.wav_paths)

    def _controller(self):
        from blindplayer.player import AudioController

        return AudioController()

    @staticmethod
    def _wait(predicate, timeout_ms: int = 15000) -> bool:
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + timeout_ms / 1000
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if predicate():
                return True
            time.sleep(0.02)
        QApplication.processEvents()
        return predicate()

    def test_play_switch_pause_replay_stop_volume_seek(self) -> None:
        from blindplayer.player import STATE_PAUSED, STATE_PLAYING, STATE_STOPPED

        audio = self._controller()
        errors = []
        audio.error_message.connect(errors.append)
        audio.set_volume(80)
        self.assertEqual(audio.volume(), 80)
        path_a = self.pack.wav_paths[self.file_ids[0]]
        path_b = self.pack.wav_paths[self.file_ids[1]]
        audio.play_variant("A", path_a)
        self.assertTrue(self._wait(lambda: audio.state == STATE_PLAYING and int(audio._position()) > 0))
        self.assertEqual(audio.variant, "A")
        audio.play_variant("B", path_b)
        self.assertTrue(self._wait(lambda: audio.state == STATE_PLAYING and audio.variant == "B"))
        # one player instance only: A cannot continue while B plays
        self.assertEqual(len(audio.findChildren(type(audio._player))), 1)
        audio.pause()
        self.assertTrue(self._wait(lambda: audio.state == STATE_PAUSED))
        audio.play_variant("B", path_b)  # resumes the paused B
        self.assertTrue(self._wait(lambda: audio.state == STATE_PLAYING))
        audio.replay()
        self.assertTrue(self._wait(lambda: int(audio._position()) < 1500))
        audio.seek(1000)
        self.assertTrue(self._wait(lambda: 700 <= int(audio._position()) <= 2500))
        audio.stop()
        self.assertEqual(audio.state, STATE_STOPPED)
        self.assertEqual(errors, [])
        audio.shutdown()

    def test_end_of_file_and_error(self) -> None:
        from blindplayer.player import STATE_ENDED, STATE_ERROR

        audio = self._controller()
        errors = []
        audio.error_message.connect(errors.append)
        shortest = min(
            self.pack.wav_paths.values(),
            key=lambda p: _wav_seconds(p),
        )
        audio.play_variant("A", shortest)
        self.assertTrue(self._wait(lambda: audio.state == STATE_ENDED, 20000))
        self.assertGreater(int(audio._player.duration()), 0)
        self.assertEqual(int(audio._player.position()), int(audio._player.duration()))
        audio.play_variant("A", os.path.join(tempfile.gettempdir(), "no-such-blind-file.wav"))
        self.assertTrue(self._wait(lambda: audio.state == STATE_ERROR, 10000))
        self.assertTrue(errors)
        self.assertNotIn("no-such-blind-file", errors[0])
        audio.shutdown()

    def test_output_device_switch(self) -> None:
        audio = self._controller()
        devices = audio.output_devices()
        self.assertTrue(devices, "no Windows audio output devices")
        original = audio.current_device()
        other = next((d for d in devices if d.description() != original.description()), None)
        if other is None:
            self.skipTest("only one output device")
        audio.set_output_device(other)
        self.assertEqual(audio.current_device().description(), other.description())
        audio.set_output_device(original)
        self.assertEqual(audio.current_device().description(), original.description())
        audio.shutdown()

    def test_long_wav_seek_and_stop(self) -> None:
        from blindplayer.player import STATE_PLAYING

        path = os.path.join(tempfile.gettempdir(), "blind_long_test.wav")
        try:
            with wave.open(path, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b"\x00\x00" * 16000 * 40)
            audio = self._controller()
            audio.play_variant("A", path)
            self.assertTrue(self._wait(lambda: audio.state == STATE_PLAYING and int(audio._position()) > 0))
            audio.seek(30_000)
            self.assertTrue(self._wait(lambda: int(audio._position()) >= 29_000))
            audio.stop()
            audio.shutdown()
        finally:
            if os.path.exists(path):
                os.unlink(path)


def _wav_seconds(path: str) -> float:
    with wave.open(path, "rb") as wav:
        return wav.getnframes() / wav.getframerate()


class TestGui(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_pack(cls)
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.pack = load_pack(PACK_DIR, MANIFEST, KEY)

    def _collect_texts(self, widget) -> list[str]:
        from PySide6.QtWidgets import (
            QAbstractButton,
            QComboBox,
            QGroupBox,
            QLabel,
            QPlainTextEdit,
            QProgressBar,
        )

        texts = []
        for child in widget.findChildren(object):
            if isinstance(child, QLabel):
                texts.append(child.text())
            elif isinstance(child, QAbstractButton):
                texts.append(child.text())
            elif isinstance(child, QGroupBox):
                texts.append(child.title())
            elif isinstance(child, QComboBox):
                texts.extend(child.itemText(i) for i in range(child.count()))
            elif isinstance(child, QPlainTextEdit):
                texts.append(child.placeholderText())
                texts.append(child.toPlainText())
            elif isinstance(child, QProgressBar):
                texts.append(child.format())
        return texts

    def test_listening_ui_never_leaks_origin(self) -> None:
        from blindplayer.player import AudioController
        from blindplayer.ui import ListenPage

        with tempfile.TemporaryDirectory() as tmp:
            session = Session.create(self.pack, tmp, seed=101)
            audio = AudioController()
            page = ListenPage(self.pack, session, audio)
            page.load_index(0)
            texts = self._collect_texts(page)
            joined = "\n".join(texts).lower()
            for token in FORBIDDEN:
                self.assertNotIn(token, joined)
            for file_id in self.pack.wav_paths:
                self.assertNotIn(file_id, joined)
            self.assertNotIn(os.path.basename(PACK_DIR).lower(), joined)
            self.assertIn("Пара 1 из 12", texts)
            self.assertIn("Вариант A", texts)
            self.assertIn("Вариант B", texts)
            audio.shutdown()

    def test_full_flow_through_main_window(self) -> None:
        from PySide6.QtWidgets import QDialog, QMessageBox

        from blindplayer import ui

        infos, warnings = [], []
        originals = (QMessageBox.information, QMessageBox.warning, ui.RevealDialog.exec)
        QMessageBox.information = lambda *a, **k: infos.append(a)
        QMessageBox.warning = lambda *a, **k: warnings.append(a)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                window = ui.MainWindow(ui.PlayerOptions(results_dir=tmp, seed=123))
                try:
                    window.begin_session()
                    page = window.listen_page
                    for _ in range(12):
                        page._winner_buttons["A"].setChecked(True)
                        page._save_now()
                        page._on_next()
                    self.assertIs(window.stack.currentWidget(), window.finish_page)
                    window.finish_and_save()
                    self.assertTrue(os.path.exists(os.path.join(tmp, BLIND_CSV)))
                    ui.RevealDialog.exec = lambda self: QDialog.DialogCode.Rejected
                    window.finish_and_reveal()
                    self.assertFalse(os.path.exists(os.path.join(tmp, DECODED_CSV)))
                    ui.RevealDialog.exec = lambda self: QDialog.DialogCode.Accepted
                    window.finish_and_reveal()
                    self.assertTrue(os.path.exists(os.path.join(tmp, DECODED_CSV)))
                    self.assertTrue(os.path.exists(os.path.join(tmp, DECODED_JSON)))
                    self.assertTrue(os.path.exists(os.path.join(tmp, REPORT_MD)))
                    self.assertIn("Prefix", window.finish_page._table.toPlainText())
                    self.assertEqual(warnings, [])
                finally:
                    window.close()
        finally:
            QMessageBox.information, QMessageBox.warning, ui.RevealDialog.exec = originals

    def test_start_and_finish_pages_have_no_origin_labels(self) -> None:
        from blindplayer.ui import FinishPage, StartPage

        for widget in (StartPage(), FinishPage()):
            joined = "\n".join(self._collect_texts(widget)).lower()
            for token in FORBIDDEN:
                self.assertNotIn(token, joined)
            for file_id in self.pack.wav_paths:
                self.assertNotIn(file_id, joined)

    def test_form_edits_persist_and_restore(self) -> None:
        from blindplayer.player import AudioController
        from blindplayer.ui import ListenPage

        with tempfile.TemporaryDirectory() as tmp:
            session = Session.create(self.pack, tmp, seed=102)
            audio = AudioController()
            page = ListenPage(self.pack, session, audio)
            page.load_index(0)
            page._score_boxes["A"]["naturalness"].setCurrentIndex(
                page._score_boxes["A"]["naturalness"].findData(4)
            )
            page._winner_buttons["B"].setChecked(True)
            page._comment.setPlainText("проверка сохранения")
            page._save_now()
            restored = Session.load(self.pack, tmp)
            entry = restored.pair_scores(restored.current_pair_id())
            self.assertEqual(entry["A"]["naturalness"], 4)
            self.assertEqual(entry["winner"], "B")
            self.assertEqual(entry["comment"], "проверка сохранения")
            audio.shutdown()

    def test_every_rating_is_saved_immediately(self) -> None:
        from blindplayer.player import AudioController
        from blindplayer.ui import ListenPage

        with tempfile.TemporaryDirectory() as tmp:
            session = Session.create(self.pack, tmp, seed=103)
            audio = AudioController()
            page = ListenPage(self.pack, session, audio)
            page.load_index(0)
            pair_id = session.current_pair_id()

            combo = page._score_boxes["A"]["naturalness"]
            combo.setCurrentIndex(combo.findData(3))
            restored = Session.load(self.pack, tmp)
            self.assertEqual(restored.pair_scores(pair_id)["A"]["naturalness"], 3)

            page._pair_invalid.setChecked(True)
            restored = Session.load(self.pack, tmp)
            self.assertFalse(restored.pair_scores(pair_id)["pair_valid"])
            self.assertEqual(
                restored.pair_scores(pair_id)["pair_invalid_reason"], "phrases_differ"
            )

            page._winner_buttons["cannot"].setChecked(True)
            restored = Session.load(self.pack, tmp)
            self.assertEqual(restored.pair_scores(pair_id)["winner"], "cannot")
            self.assertEqual(restored.completed_pairs(), 1)
            audio.shutdown()


class TestCli(unittest.TestCase):
    def test_check_mode(self) -> None:
        require_pack(self)
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, os.path.join(BASE, "blind_player.py"), "--check"],
            capture_output=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        out = proc.stdout.decode("utf-8", "replace")
        self.assertIn("Ключ: найден и проверен", out)
        self.assertIn("SHA-256 297690d7", out)
        lowered = out.lower()
        self.assertNotIn("prefix", lowered)
        self.assertNotIn("baseline", lowered)
        for file_id in re.findall(r"\b[0-9a-f]{8}\b", out):
            self.fail(f"file id leaked in check output: {file_id}")

    def test_launcher_check(self) -> None:
        require_pack(self)
        launcher = os.path.join(BASE, "launch_player.bat")
        if not os.path.exists(launcher):
            self.skipTest("launcher not created yet")
        proc = subprocess.run(
            ["cmd", "/c", launcher, "--check"],
            capture_output=True,
            timeout=180,
            cwd=BASE,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout.decode("cp866", "replace") + proc.stderr.decode("cp866", "replace"))

    def test_scaling_and_clean_exit(self) -> None:
        require_pack(self)
        script = os.path.join(BASE, "tests", "scaling_smoke.py")
        for scale in ("1", "1.5", "2"):
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env["QT_SCALE_FACTOR"] = scale
            proc = subprocess.run(
                [sys.executable, script],
                capture_output=True,
                timeout=120,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            out = proc.stdout.decode("utf-8", "replace")
            self.assertIn("SIZE", out)
            match = re.search(r"MIN (\d+) (\d+)", out)
            self.assertIsNotNone(match, out)
            self.assertLess(int(match.group(1)), 1600)
            self.assertLess(int(match.group(2)), 1200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
