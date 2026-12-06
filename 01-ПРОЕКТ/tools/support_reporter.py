"""Auraloom Support Reporter — добровольная отправка диагностики разработчику."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class SupportReporter:
    def __init__(self, endpoint: str | None = None, timeout: float = 30.0) -> None:
        self.endpoint = (endpoint or os.environ.get("AURALOOM_SUPPORT_ENDPOINT") or "").strip()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.endpoint) and self.endpoint.lower().startswith("https://")

    def status(self) -> dict[str, Any]:
        if not self.endpoint:
            return {"configured": False, "enabled": False,
                    "reason": "endpoint not configured"}
        if not self.endpoint.lower().startswith("https://"):
            return {"configured": False, "enabled": False,
                    "reason": "endpoint must use HTTPS"}
        return {"configured": True, "enabled": True, "endpoint": self.endpoint}

    def send(self, report_path: str, user_consent: bool = False,
             metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        if not user_consent:
            return {"ok": False, "sent": False, "reason": "user consent required"}
        if not self.configured:
            return {"ok": False, "sent": False,
                    "reason": "support endpoint is not configured",
                    "local_fallback": report_path}
        if not os.path.isfile(report_path):
            return {"ok": False, "sent": False, "reason": "report file not found"}
        try:
            with open(report_path, "rb") as fh:
                data = fh.read()
            req = urllib.request.Request(
                self.endpoint,
                data=data,
                headers={
                    "Content-Type": "application/zip",
                    "X-Auraloom-Consent": "explicit",
                },
                method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                code = getattr(resp, "status", 200)
                body = resp.read(4096)
            return {"ok": True, "sent": True, "http_status": code,
                    "response": body.decode("utf-8", errors="replace")[:500]}
        except urllib.error.URLError as exc:
            return {"ok": False, "sent": False, "reason": str(exc),
                    "local_fallback": report_path}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "sent": False,
                    "reason": f"{type(exc).__name__}: {exc}",
                    "local_fallback": report_path}
