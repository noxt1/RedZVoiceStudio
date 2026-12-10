#!/usr/bin/env python3
"""Tests for check_human_gate.py - the Stage 3.1 human listening gate check.

Run from this directory:
  python -m unittest discover -s . -p "test_*.py" -v

The tamper tests work on temporary copies only; the package and the original
listening results are never modified.
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import check_human_gate as chk

PACKAGE = Path(__file__).resolve().parent


class PackageChecks(unittest.TestCase):
    """The shipped package verifies cleanly and the summary is reproducible."""

    @classmethod
    def setUpClass(cls):
        cls.src = chk.Sources(PACKAGE)

    def test_package_integrity_manifest(self):
        result = chk.verify_package_integrity(PACKAGE)
        self.assertEqual(result["status"], "PASS", result["detail"])

    def test_all_source_checks_pass(self):
        checks, _, _, _ = chk.validate_sources(self.src)
        failed = [check for check in checks if check["status"] != "PASS"]
        self.assertEqual(failed, [])

    def test_exactly_12_completed_pairs(self):
        self.assertEqual(len(self.src.blind), 12)
        self.assertEqual(len(self.src.decoded), 12)
        self.assertEqual(self.src.session["progress"]["completed_pairs"], 12)
        self.assertEqual(len(self.src.session["scores"]), 12)
        for row in self.src.blind:
            self.assertIn(row["winner"], chk.WINNERS)
            self.assertTrue(row["completed_at"])

    def test_ab_to_prefix_baseline_mapping(self):
        _, detail, preferences, _ = chk.validate_sources(self.src)
        self.assertEqual(len(detail), 12)
        for pair in detail.values():
            self.assertEqual({pair["mode_A"], pair["mode_B"]}, {"Prefix", "Baseline"})
            if pair["winner_slot"] == "A":
                self.assertEqual(pair["preference"], pair["mode_A"])
            elif pair["winner_slot"] == "B":
                self.assertEqual(pair["preference"], pair["mode_B"])
            else:
                self.assertEqual(pair["preference"], "Ничья")
        self.assertEqual(sorted(preferences.values()).count("Prefix"), 2)
        self.assertEqual(sorted(preferences.values()).count("Baseline"), 0)

    def test_preference_counts(self):
        summary = chk.build_summary(self.src)
        self.assertEqual(
            (summary["prefix_wins"], summary["baseline_wins"], summary["ties"], summary["both_unacceptable"]),
            (2, 0, 10, 0),
        )
        self.assertEqual(summary["preference_shares"]["of_decided_pairs"]["prefix"], 1.0)

    def test_summary_matches_committed_file(self):
        committed = chk.read_json(PACKAGE / chk.SUMMARY_FILE)
        self.assertEqual(chk.build_summary(self.src), committed)

    def test_session_payload_hash(self):
        stored = self.src.session["integrity"]["payload_sha256"]
        self.assertEqual(chk.canonical_payload_sha256(self.src.session), stored)

    def test_session_backup_differs_only_in_updated_at_and_hash(self):
        session, backup = self.src.session, self.src.session_backup
        for key in session:
            if key in ("updated_at", "integrity"):
                continue
            self.assertEqual(backup[key], session[key], key)
        self.assertEqual(chk.canonical_payload_sha256(backup), backup["integrity"]["payload_sha256"])

    def test_control_hashes(self):
        self.assertEqual(chk.sha256_file(PACKAGE / "listening_pack_sha256.txt"), chk.EXPECTED_MANIFEST_SHA256)
        self.assertEqual(chk.sha256_file(PACKAGE / "listening_key.csv"), chk.EXPECTED_KEY_SHA256)
        self.assertEqual(chk.sha256_file(PACKAGE / "listening_pairs.csv"), chk.EXPECTED_PAIRS_SHA256)

    def test_gate_is_inconclusive_and_blocks_production(self):
        summary = chk.build_summary(self.src)
        self.assertEqual(summary["check_status"], "PASS")
        self.assertEqual(summary["human_listening_gate"], "INCONCLUSIVE")
        self.assertFalse(summary["production_integration_supported"])

    def test_sign_test_not_significant(self):
        test = chk._sign_test(2, 0)
        self.assertEqual(test["two_sided_p"], 0.5)
        self.assertEqual(test["one_sided_prefix_p"], 0.25)
        self.assertIn("not significant", test["interpretation"])


class TamperDetection(unittest.TestCase):
    """Deliberate corruption of temporary copies must be caught."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="human_gate_"))
        for name in chk.SOURCE_FILES:
            shutil.copyfile(PACKAGE / name, self.tmp / name)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _checks(self) -> dict[str, dict]:
        src = chk.Sources(self.tmp)
        checks, _, _, _ = chk.validate_sources(src)
        return {check["id"]: check for check in checks}

    def _blind_rows(self) -> list[dict]:
        return chk.read_csv(self.tmp / "blind_results.csv")

    def _write_blind(self, rows: list[dict]) -> None:
        with open(self.tmp / "blind_results.csv", "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def test_tampered_pack_manifest_detected(self):
        path = self.tmp / "listening_pack_sha256.txt"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("20bd6031", "20bd6032", 1), encoding="utf-8")
        self.assertEqual(self._checks()["PACK-01"]["status"], "FAIL")

    def test_tampered_key_detected(self):
        path = self.tmp / "listening_key.csv"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(",prefix,", ",baseline,", 1), encoding="utf-8")
        checks = self._checks()
        self.assertEqual(checks["PACK-02"]["status"], "FAIL")
        self.assertEqual(checks["KEY-01"]["status"], "FAIL")

    def test_tampered_pairs_detected(self):
        path = self.tmp / "listening_pairs.csv"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("8e469713", "8e469714", 1), encoding="utf-8")
        checks = self._checks()
        self.assertEqual(checks["PACK-03"]["status"], "FAIL")
        self.assertEqual(checks["KEY-01"]["status"], "FAIL")

    def test_flipped_winner_detected(self):
        rows = self._blind_rows()
        for row in rows:
            if row["pair_id"] == "BP-5E7E2F":  # the owner preferred B = Prefix here
                row["winner"] = "tie"
        self._write_blind(rows)
        checks = self._checks()
        self.assertEqual(checks["DEC-05"]["status"], "FAIL")
        self.assertEqual(checks["DEC-06"]["status"], "FAIL")
        self.assertEqual(checks["SES-04"]["status"], "FAIL")

    def test_missing_pair_detected(self):
        rows = self._blind_rows()[1:]
        self._write_blind(rows)
        checks = self._checks()
        self.assertEqual(checks["BL-01"]["status"], "FAIL")
        self.assertEqual(checks["DEC-01"]["status"], "FAIL")

    def test_session_tamper_detected(self):
        path = self.tmp / "session.json"
        session = json.loads(path.read_text(encoding="utf-8"))
        session["scores"]["BP-49F2D8"]["winner"] = "tie"
        path.write_text(json.dumps(session, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        checks = self._checks()
        self.assertEqual(checks["SES-04"]["status"], "FAIL")
        self.assertEqual(checks["SES-06"]["status"], "FAIL")

    def test_duplicate_variant_detected(self):
        rows = self._blind_rows()
        rows[1]["variant_A_id"] = rows[0]["variant_A_id"]
        rows[1]["variant_B_id"] = rows[0]["variant_B_id"]
        self._write_blind(rows)
        checks = self._checks()
        self.assertEqual(checks["BL-02"]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
