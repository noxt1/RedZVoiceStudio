"""UpdateJournal: JSONL-журнал транзакций, устойчивый к обрыву записи.

Проверяется формат записей, порядок, limit, устойчивость чтения к
обрезанным/битым строкам, идемпотентность повторного чтения и семантика
восстановления после принудительного прерывания (незавершённая транзакция в
хвосте файла).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_contracts import UpdateTransaction  # noqa: E402
from update_journal import UpdateJournal  # noqa: E402


class UpdateJournalTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "component_journal.jsonl")
        self.journal = UpdateJournal(self.path)

    def tearDown(self):
        self._tmp.cleanup()

    def _append_raw(self, text):
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(text)

    # ------------------------------------------------------------- records
    def test_record_and_read_transaction(self):
        tx = UpdateTransaction(transaction_id="t1", component_id="c1",
                               status="STARTED")
        tx.add_stage("compatibility", "PASS", elapsed_s=0.5)
        before = time.time()
        self.journal.record("started", tx)
        after = time.time()
        entries = self.journal.read()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["event"], "started")
        self.assertGreaterEqual(entry["recorded_at"], before)
        self.assertLessEqual(entry["recorded_at"], after)
        self.assertEqual(entry["transaction"]["transaction_id"], "t1")
        self.assertEqual(entry["transaction"]["stages"][0]["name"],
                         "compatibility")

    def test_record_accepts_mapping_none_and_unicode(self):
        self.journal.record("custom", {"компонент": "тест"})
        self.journal.record("empty", None)
        entries = self.journal.read()
        self.assertEqual(entries[0]["transaction"], {"компонент": "тест"})
        self.assertEqual(entries[1]["transaction"], {})
        with open(self.path, encoding="utf-8") as fh:
            self.assertIn("тест", fh.read())

    def test_read_returns_last_entries_in_order(self):
        for index in range(5):
            self.journal.record(f"e{index}", {"i": index})
        self.assertEqual([e["event"] for e in self.journal.read()],
                         [f"e{i}" for i in range(5)])
        self.assertEqual([e["event"] for e in self.journal.read(limit=2)],
                         ["e3", "e4"])

    def test_read_missing_file_returns_empty(self):
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(self.journal.read(), [])

    def test_each_line_is_an_independent_json_document(self):
        self.journal.record("a", {"x": 1})
        self.journal.record("b", {"x": 2})
        with open(self.path, encoding="utf-8") as fh:
            lines = [line for line in fh.read().splitlines() if line]
        self.assertEqual(len(lines), 2)
        self.assertEqual([json.loads(line)["event"] for line in lines], ["a", "b"])

    def test_record_creates_parent_directory(self):
        path = os.path.join(self._tmp.name, "nested", "deeper", "journal.jsonl")
        journal = UpdateJournal(path)
        journal.record("x", {})
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(len(journal.read()), 1)

    # ------------------------------------------------- integrity/recovery
    def test_truncated_tail_is_skipped_and_reread_is_idempotent(self):
        self.journal.record("first", {"n": 1})
        self._append_raw('{"event": "started", "transaction": {"transa')
        entries = self.journal.read()
        self.assertEqual([e["event"] for e in entries], ["first"])
        self.assertEqual(self.journal.read(), entries)

    def test_recovery_after_interruption_keeps_old_and_new_entries(self):
        self.journal.record("before-crash", {"n": 1})
        # Принудительное прерывание посреди записи: строка без "\n".
        self._append_raw('{"event": "torn"')
        # Восстановление: обрывочный хвост отделяется переводом строки,
        # после чего журнал снова можно дописывать.
        self._append_raw("\n")
        self.journal.record("after-recovery", {"n": 2})
        self.assertEqual([e["event"] for e in self.journal.read()],
                         ["before-crash", "after-recovery"])

    def test_torn_tail_does_not_swallow_next_record(self):
        self.journal.record("first", {"n": 1})
        self._append_raw('{"event": "torn"')  # оборванная запись без "\n"
        self.journal.record("after", {"n": 2})
        self.assertEqual([e["event"] for e in self.journal.read()],
                         ["first", "after"])
        entries = self.journal.read()
        self.assertEqual(self.journal.read(), entries)

    def test_read_limit_zero_or_negative_returns_nothing(self):
        for index in range(3):
            self.journal.record(f"e{index}", {})
        self.assertEqual(self.journal.read(limit=0), [])
        self.assertEqual(self.journal.read(limit=-1), [])
        self.assertEqual([e["event"] for e in self.journal.read(limit=1)],
                         ["e2"])

    def test_corrupt_middle_line_does_not_hide_later_entries(self):
        self.journal.record("a", {})
        self._append_raw("not json\n")
        self._append_raw("\n   \n")
        self.journal.record("b", {})
        self.assertEqual([e["event"] for e in self.journal.read()], ["a", "b"])

    def test_read_does_not_modify_journal(self):
        self.journal.record("a", {"x": 1})
        with open(self.path, "rb") as fh:
            before = fh.read()
        self.journal.read()
        self.journal.read()
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), before)


if __name__ == "__main__":
    unittest.main()
