"""Conditioning-cache contract tests (L1) against the in-memory double.

Proves key identity (revision/schema never reuse), budget accounting in the
declared memory domain, thread safety and single-flight, lease-safe eviction,
unload/reload, restore errors, exactly-once release and the no-user-data rule.
No GPU: CUDA memory domains stay UNVERIFIED.
"""
import os
import sys
import threading
import time
import tracemalloc
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core.conditioning import (  # noqa: E402
    CACHE_KEY_SCHEMA_VERSION,
    CacheBudget,
    ConditioningKey,
    MemoryDomain,
    artifact_bytes,
    cache_key,
    new_artifact,
)
from auraloom_stream.core.types import ReferenceInput  # noqa: E402
from fakes.conditioning_cache import InMemoryConditioningCache  # noqa: E402
from fakes.fake_tts_backend import FakeScenario, FakeTTSBackend  # noqa: E402

_REF_PATH = os.path.join(PROJECT, "tests", "streaming", "README.md")


def _ref(text=None) -> ReferenceInput:
    return ReferenceInput.from_path(_REF_PATH, text=text)


def _key(ref=None, **kwargs) -> tuple:
    return cache_key("fake", ref or _ref(), **kwargs)


class KeyIdentity(unittest.TestCase):
    def test_same_inputs_same_key(self):
        """L1 | key: the same inputs produce the same key."""
        self.assertEqual(_key(), _key())

    def test_revision_change_never_reuses(self):
        """L1 | key: model_revision is part of identity."""
        self.assertNotEqual(_key(model_revision="r1"), _key(model_revision="r2"))

    def test_schema_change_never_reuses(self):
        """L1 | key: the artifact schema version is part of identity."""
        self.assertNotEqual(
            _key(schema_version="auraloom.condcache/1"),
            _key(schema_version="auraloom.condcache/2"))

    def test_artifact_identity_and_params_change_key(self):
        """L1 | key: artifact id/version and compatibility params change it."""
        base = _key()
        self.assertNotEqual(base, _key(artifact_id="cond-a"))
        self.assertNotEqual(base, _key(artifact_version="2"))
        self.assertNotEqual(base, _key(params_digest="deadbeef"))
        self.assertNotEqual(base, _key(model_id="zonos"))

    def test_key_never_leaks_the_reference_path_in_diagnostics(self):
        """L1 | privacy: digest is one-way and repr hides the path."""
        key = ConditioningKey(backend_id="fake", reference_path=_REF_PATH,
                              reference_size=10, reference_mtime_ns=20)
        self.assertNotIn(_REF_PATH, key.digest())
        self.assertNotIn(_REF_PATH, repr(key))
        self.assertNotIn("reference.wav", key.digest())


class CacheBehaviour(unittest.TestCase):
    def setUp(self):
        self.cache = InMemoryConditioningCache(
            CacheBudget(max_entries=2, max_bytes=1024,
                        domain=MemoryDomain.HOST_RAM))
        self.backend = FakeTTSBackend(FakeScenario.steady(rows=2))
        self.ref = _ref()

    def test_miss_then_hit(self):
        """L1 | cache: first call prepares, second is a hit of the same object."""
        first, hit = self.cache.get_or_prepare(self.backend, self.ref)
        self.assertFalse(hit)
        second, hit = self.cache.get_or_prepare(self.backend, self.ref)
        self.assertTrue(hit)
        self.assertIs(first, second)
        self.assertEqual(self.cache.stats().hits, 1)
        self.assertEqual(self.cache.stats().misses, 1)

    def test_revision_change_is_a_miss(self):
        """L1 | cache: a revision change never returns the old artifact."""
        old, _ = self.cache.get_or_prepare(self.backend, self.ref,
                                          key=_key(model_revision="r1"))
        new, hit = self.cache.get_or_prepare(self.backend, self.ref,
                                            key=_key(model_revision="r2"))
        self.assertFalse(hit)
        self.assertIsNot(old, new)

    def test_parallel_load_single_flight(self):
        """L1 | cache: N concurrent callers compute the artifact once."""
        cache = InMemoryConditioningCache()
        start = threading.Barrier(6)
        calls = {"n": 0}
        guard = threading.Lock()

        class SlowBackend(FakeTTSBackend):
            def prepare_conditioning(self, ref, token=None):
                with guard:
                    calls["n"] += 1
                time.sleep(0.05)
                return super().prepare_conditioning(ref, token)

        backend = SlowBackend(FakeScenario.steady(rows=2))
        results, errors = [], []

        def worker():
            try:
                start.wait(timeout=5)
                results.append(cache.get_or_prepare(backend, self.ref))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(calls["n"], 1)
        self.assertEqual(len(results), 6)
        self.assertEqual(len({id(artifact) for artifact, _ in results}), 1)
        self.assertEqual(sum(1 for _, hit in results if hit), 5)

    def test_concurrent_reads_are_safe(self):
        """L1 | cache: parallel reads of a present entry never corrupt it."""
        artifact, _ = self.cache.get_or_prepare(self.backend, self.ref)
        key = self.cache.keys()[0]
        seen, errors = [], []

        def reader():
            try:
                for _ in range(50):
                    with self.cache.checkout(key) as leased:
                        seen.append(int(leased.size_bytes))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(len(seen), 200)
        self.assertTrue(all(size == artifact.size_bytes for size in seen))

    def test_eviction_respects_lease_then_releases_once(self):
        """L1 | cache: a leased artifact is not released under the reader."""
        cache = InMemoryConditioningCache(
            CacheBudget(max_entries=1, max_bytes=1024,
                        domain=MemoryDomain.HOST_RAM))
        artifact, _ = cache.get_or_prepare(self.backend, self.ref)
        key = cache.keys()[0]
        with cache.checkout(key):
            other = new_artifact("fake", _ref(), np.zeros(8, np.float32),
                                 size_bytes=8)
            cache.put_by_key(("other",), other)
            self.assertFalse(artifact.released)
            self.assertEqual(cache.trim(), 0)
        final = new_artifact("fake", _ref(), np.zeros(8, np.float32),
                             size_bytes=8)
        cache.put_by_key(("final",), final)
        self.assertTrue(artifact.released)
        self.assertTrue(other.released)
        # Two payloads were released exactly once each: the temporary entry
        # evicted during the lease, and the leased artifact after it ended.
        self.assertEqual(cache.stats().releases, 2)

    def test_eviction_enforces_entries_and_bytes(self):
        """L1 | cache: LRU evicts on the declared entry/byte budget."""
        small = InMemoryConditioningCache(
            CacheBudget(max_entries=1, max_bytes=1024,
                        domain=MemoryDomain.HOST_RAM))
        first = new_artifact("fake", _ref(), np.zeros(8, dtype=np.float32),
                             size_bytes=8)
        second = new_artifact("fake", _ref(), np.zeros(8, dtype=np.float32),
                              size_bytes=8)
        small.put_by_key(("k1",), first)
        small.put_by_key(("k2",), second)
        self.assertEqual(small.stats().entries, 1)
        self.assertTrue(first.released)
        self.assertFalse(second.released)

    def test_unload_and_reload(self):
        """L1 | cache: unload drops everything; reload recomputes cleanly."""
        artifact, _ = self.cache.get_or_prepare(self.backend, self.ref)
        self.assertEqual(self.cache.unload(), 1)
        self.assertTrue(artifact.released)
        self.assertEqual(self.cache.stats().entries, 0)
        again, hit = self.cache.get_or_prepare(self.backend, self.ref)
        self.assertFalse(hit)
        self.assertIsNot(again, artifact)
        self.assertFalse(again.released)

    def test_restore_error_leaves_no_half_entry(self):
        """L1 | cache: a failing prepare caches nothing and the next call works."""
        class FailingBackend(FakeTTSBackend):
            fail = True

            def prepare_conditioning(self, ref, token=None):
                if self.fail:
                    raise RuntimeError("synthetic restore error")
                return super().prepare_conditioning(ref, token)

        backend = FailingBackend(FakeScenario.steady(rows=2))
        with self.assertRaises(RuntimeError):
            self.cache.get_or_prepare(backend, self.ref)
        self.assertEqual(self.cache.stats().entries, 0)
        self.assertEqual(self.cache.counters()["inflight"], 0)
        backend.fail = False
        artifact, hit = self.cache.get_or_prepare(backend, self.ref)
        self.assertFalse(hit)
        self.assertFalse(artifact.released)

    def test_resource_release_is_exactly_once(self):
        """L1 | cache: invalidate releases once; a second call releases nothing."""
        artifact, _ = self.cache.get_or_prepare(self.backend, self.ref)
        self.assertEqual(self.cache.invalidate("fake"), 1)
        self.assertTrue(artifact.released)
        releases = self.cache.stats().releases
        self.assertEqual(self.cache.invalidate("fake"), 0)
        self.assertEqual(self.cache.stats().releases, releases)

    def test_no_user_data_in_stats(self):
        """L1 | privacy: stats carry numbers only, never keys or payloads."""
        self.cache.get_or_prepare(self.backend, self.ref)
        stats = self.cache.stats().as_dict()
        blob = repr(stats)
        self.assertNotIn(_REF_PATH, blob)
        self.assertNotIn("speaker", blob)
        self.assertNotIn("prefix", blob)
        for value in stats.values():
            self.assertIsInstance(value, (int, float))


class BudgetAndMeasurement(unittest.TestCase):
    def test_budget_validation(self):
        """L1 | budget: entries/bytes must be positive, domain explicit."""
        with self.assertRaises(ValueError):
            CacheBudget(max_entries=0)
        with self.assertRaises(ValueError):
            CacheBudget(max_bytes=0)
        with self.assertRaises(ValueError):
            CacheBudget(domain="ram")
        self.assertEqual(CacheBudget().domain, MemoryDomain.HOST_RAM)

    def test_host_ram_accounting_matches_the_payload(self):
        """L1 | measurement: artifact_bytes is the real numpy payload size."""
        payload = np.zeros(256 * 1024, dtype=np.float32)  # 1 MiB
        self.assertEqual(artifact_bytes(payload), 1024 * 1024)
        cache = InMemoryConditioningCache(
            CacheBudget(max_entries=4, max_bytes=4 * 1024 * 1024,
                        domain=MemoryDomain.HOST_RAM))
        artifact = new_artifact("fake", _ref(), payload)
        cache.put_by_key(("measured",), artifact)
        self.assertEqual(cache.stats().bytes, 1024 * 1024)

    def test_tracemalloc_confirms_ram_scale(self):
        """L1 | measurement: measured heap for a 1 MiB artifact is ~1 MiB."""
        tracemalloc.start()
        try:
            before = tracemalloc.get_traced_memory()[0]
            payload = np.zeros(256 * 1024, dtype=np.float32)
            artifact = new_artifact("fake", _ref(), payload)
            cache = InMemoryConditioningCache()
            cache.put_by_key(("measured",), artifact)
            after = tracemalloc.get_traced_memory()[0]
        finally:
            tracemalloc.stop()
        self.assertGreaterEqual(after - before, 1024 * 1024)
        self.assertLess(after - before, 4 * 1024 * 1024)

    def test_gpu_domain_is_declared_unverified(self):
        """L1 | honesty: the double declares HOST_RAM; CUDA stays UNVERIFIED."""
        cache = InMemoryConditioningCache()
        self.assertEqual(cache.memory_domain, MemoryDomain.HOST_RAM)
        self.assertNotIn(cache.memory_domain,
                         (MemoryDomain.CUDA_ALLOCATED,
                          MemoryDomain.CUDA_RESERVED))


if __name__ == "__main__":
    unittest.main()
