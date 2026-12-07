"""Auraloom Update Transaction Journal."""

from __future__ import annotations

import json
import os
import time
from typing import Any


class UpdateJournal:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "Auraloom", "component_journal.jsonl")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def _ensure_trailing_newline(self) -> None:
        """Отделяет оборванную запись: иначе следующая склеится с ней."""
        try:
            with open(self.path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                if fh.tell() == 0:
                    return
                fh.seek(-1, os.SEEK_END)
                last = fh.read(1)
        except FileNotFoundError:
            return
        if last != b"\n":
            with open(self.path, "ab") as fh:
                fh.write(b"\n")

    def record(self, event: str, transaction: Any) -> None:
        tx = transaction.to_dict() if hasattr(transaction, "to_dict") else dict(transaction or {})
        entry = {
            "event": event,
            "recorded_at": time.time(),
            "transaction": tx,
        }
        self._ensure_trailing_newline()
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def read(self, limit: int = 100) -> list[dict[str, Any]]:
        """Последние ``limit`` записей; ``limit <= 0`` возвращает пусто."""
        if limit <= 0:
            return []
        if not os.path.isfile(self.path):
            return []
        out: list[dict[str, Any]] = []
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return out[-limit:]
