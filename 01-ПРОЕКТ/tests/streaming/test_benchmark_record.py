"""I-04 benchmark record schema tests (L1).

Proves that the record validator accepts a complete honest record and rejects
missing fields, level/synthetic contradictions and impossible percentiles.
Pure JSON logic - no model, no GPU, no audio.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tools.benchmark_record import (  # noqa: E402
    LEVELS,
    NOT_MEASURED,
    BenchmarkRecordError,
    aggregate,
    assert_valid,
    make_record,
    record_digest,
    validate_record,
)


def _errors(record) -> list[str]:
    return validate_record(record)


class Schema(unittest.TestCase):
    def test_template_is_valid(self):
        """L1 | schema: the complete template passes validation."""
        self.assertEqual(_errors(make_record()), [])
        assert_valid(make_record())

    def test_missing_required_field_rejected(self):
        """L1 | schema: a missing field is an error, not a default."""
        record = make_record()
        del record["commit_sha"]
        errors = _errors(record)
        self.assertTrue(any("commit_sha" in error for error in errors), errors)
        with self.assertRaises(BenchmarkRecordError):
            assert_valid(record)

    def test_unknown_level_rejected(self):
        """L1 | taxonomy: only L1-L5 are valid levels."""
        record = make_record(level="L9")
        self.assertTrue(any("level" in error for error in _errors(record)))
        self.assertEqual(LEVELS, ("L1", "L2", "L3", "L4", "L5"))

    def test_synthetic_level_cannot_claim_first_audible(self):
        """L1 | honesty: L1/L2 never claim an audible start (that is L4/T7)."""
        record = make_record()
        record["first_audible_ms"] = 120.0
        errors = _errors(record)
        self.assertTrue(any("first_audible_ms" in error for error in errors),
                        errors)
        # ... while an explicit NOT MEASURED is valid.
        record["first_audible_ms"] = NOT_MEASURED
        self.assertEqual(_errors(record), [])

    def test_real_model_level_cannot_be_synthetic(self):
        """L1 | honesty: L3-L5 need a real model, L1/L2 must be synthetic."""
        self.assertTrue(any("L3" in error
                            for error in _errors(make_record(level="L3"))))
        real = make_record(level="L3", model="Zyphra/ZONOS3-Mini-hf",
                           revision="e39d30df560125d9c434acd5cb0e83e4c2d64e0d",
                           vram_mb=5400.0)
        self.assertEqual(_errors(real), [])
        mislabeled = make_record(level="L2", model="Zyphra/ZONOS3-Mini-hf",
                                 revision="e39d30df560125d9c434acd5cb0e83e4c2d64e0d")
        self.assertTrue(any("synthetic" in error
                            for error in _errors(mislabeled)))

    def test_percentiles_must_be_ordered(self):
        """L1 | schema: p50 <= p90 <= p95 per metric."""
        record = make_record()
        record["p50"]["inter_chunk_ms"] = 99.0
        errors = _errors(record)
        self.assertTrue(any("p50 <= p90 <= p95" in error for error in errors),
                        errors)

    def test_percentile_metric_sets_must_match(self):
        """L1 | schema: a metric present in one percentile needs all three."""
        record = make_record()
        record["p50"]["extra_metric"] = 5.0
        errors = _errors(record)
        self.assertTrue(any("extra_metric" in error for error in errors),
                        errors)

    def test_negative_counts_rejected(self):
        """L1 | schema: underrun/dropped counters are non-negative ints."""
        record = make_record()
        record["underrun"]["frames"] = -1
        self.assertTrue(any("underrun.frames" in error
                            for error in _errors(record)))
        record = make_record()
        record["dropped"]["count"] = 1.5
        self.assertTrue(any("dropped.count" in error
                            for error in _errors(record)))

    def test_not_measured_is_explicit_not_absent(self):
        """L1 | honesty: unmeasured values are written, never omitted or faked."""
        self.assertEqual(_errors(make_record()), [])
        record = make_record()
        del record["ram_mb"]
        self.assertTrue(any("ram_mb" in error for error in _errors(record)))
        record = make_record()
        record["vram_mb"] = 0.0
        errors = _errors(record)
        self.assertTrue(any("vram_mb" in error for error in errors), errors)

    def test_ttfa_and_first_audible_are_separate_fields(self):
        """L1 | honesty: TTFA and T7 audible start live in different fields."""
        record = make_record(ttfa_ms=300.0)
        self.assertEqual(_errors(record), [])
        self.assertIn("ttfa_ms", record)
        self.assertIn("first_audible_ms", record)
        self.assertEqual(record["first_audible_ms"], NOT_MEASURED)
        l4 = make_record(level="L4", model="Zyphra/ZONOS3-Mini-hf",
                         revision="e39d30df560125d9c434acd5cb0e83e4c2d64e0d",
                         ttfa_ms=300.0, first_audible_ms=1448.6, vram_mb=5400.0)
        self.assertEqual(_errors(l4), [])

    def test_hardware_and_generation_blocks_are_complete(self):
        """L1 | schema: generation params and hardware blocks are mandatory."""
        record = make_record()
        del record["generation_params"]["seed"]
        del record["hardware"]["driver"]
        errors = _errors(record)
        self.assertTrue(any("seed" in error for error in errors), errors)
        self.assertTrue(any("driver" in error for error in errors), errors)


class Aggregation(unittest.TestCase):
    def test_nearest_rank_percentiles(self):
        """L1 | reproducibility: nearest-rank aggregation is exact and documented."""
        result = aggregate([4, 1, 3, 2])
        self.assertEqual(result["count"], 4)
        self.assertEqual(result["p50"], 2.0)
        self.assertEqual(result["p90"], 4.0)
        self.assertEqual(result["p95"], 4.0)
        self.assertEqual(result["min"], 1.0)
        self.assertEqual(result["max"], 4.0)
        self.assertEqual(aggregate([10])["p50"], 10.0)

    def test_aggregate_rejects_empty(self):
        """L1 | schema: aggregation of nothing is an error, not zero."""
        with self.assertRaises(ValueError):
            aggregate([])

    def test_digest_is_stable_and_content_sensitive(self):
        """L1 | reproducibility: same record -> same digest; edits change it."""
        record = make_record()
        self.assertEqual(record_digest(record), record_digest(make_record()))
        changed = make_record()
        changed["total_duration_ms"] = 81.0
        self.assertNotEqual(record_digest(record), record_digest(changed))

    def test_cli_roundtrip(self):
        """L1 | schema: template written by the CLI validates, a broken one fails."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "record.json")
            template = subprocess.run(
                [sys.executable, "tools/benchmark_record.py",
                 "template", "--out", path],
                cwd=PROJECT, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(template.returncode, 0, template.stderr)
            validate = subprocess.run(
                [sys.executable, "tools/benchmark_record.py",
                 "validate", path],
                cwd=PROJECT, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(validate.returncode, 0, validate.stderr)
            self.assertIn("OK", validate.stdout)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"level": "L2"}, handle)
            broken = subprocess.run(
                [sys.executable, "tools/benchmark_record.py",
                 "validate", path],
                cwd=PROJECT, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(broken.returncode, 1)
            self.assertIn("INVALID", broken.stderr)


if __name__ == "__main__":
    unittest.main()
