"""Auraloom Component Health Monitor.

Проверки возвращают структурированный результат и никогда не должны
подменять реальную проверку успешным импортом или кодом выхода процесса.
"""

from __future__ import annotations

import importlib
import time
from typing import Any, Callable, Iterable

from component_contracts import HealthResult, HealthStatus


class ComponentHealthMonitor:
    def __init__(self) -> None:
        self._profiles: dict[str, list[tuple[int, str, Callable[[dict[str, Any]], tuple[str, str, dict[str, Any]]]]]] = {}

    def register_profile(self, name: str, checks: Iterable[tuple[int, str, Callable[[dict[str, Any]], tuple[str, str, dict[str, Any]]]]]) -> None:
        self._profiles[name] = list(checks)

    def run_check(self, component_id: str, level: int, stage: str,
                  check: Callable[[dict[str, Any]], tuple[str, str, dict[str, Any]]],
                  context: dict[str, Any] | None = None) -> HealthResult:
        context = context or {}
        t0 = time.time()
        try:
            status, detail, metrics = check(context)
            status = str(status).upper()
            if status not in {s.value for s in HealthStatus}:
                status = HealthStatus.INCONCLUSIVE.value
        except Exception as exc:  # noqa: BLE001
            status = HealthStatus.FAIL.value
            detail = f"{type(exc).__name__}: {exc}"
            metrics = {"exception": type(exc).__name__}
        return HealthResult(
            component_id=component_id,
            level=level,
            stage=stage,
            status=status,
            detail=detail,
            elapsed_s=time.time() - t0,
            metrics=metrics or {},
        )

    def run_profile(self, component_id: str, profile: str,
                    context: dict[str, Any] | None = None) -> list[HealthResult]:
        context = context or {}
        results: list[HealthResult] = []
        checks = self._profiles.get(profile, [])
        for level, stage, check in checks:
            result = self.run_check(component_id, level, stage, check, context)
            results.append(result)
            if result.status == HealthStatus.FAIL.value:
                # Последующие зависимые проверки помечаем SKIPPED, чтобы не
                # создавать ложный прогресс.
                for skipped_level, skipped_stage, _ in checks[len(results):]:
                    results.append(HealthResult(
                        component_id=component_id,
                        level=skipped_level,
                        stage=skipped_stage,
                        status="SKIPPED",
                        detail="skipped after failure",
                    ))
                break
        return results

    def summarize(self, results: list[HealthResult]) -> dict[str, Any]:
        statuses = [r.status for r in results]
        failed = [r for r in results if r.status == HealthStatus.FAIL.value]
        warned = [r for r in results if r.status == HealthStatus.WARN.value]
        if failed:
            overall = HealthStatus.FAIL.value
        elif warned:
            overall = HealthStatus.WARN.value
        elif not results:
            overall = HealthStatus.INCONCLUSIVE.value
        else:
            overall = HealthStatus.PASS.value
        return {
            "overall": overall,
            "total": len(results),
            "passed": sum(1 for r in results if r.status == HealthStatus.PASS.value),
            "failed": len(failed),
            "warned": len(warned),
            "skipped": sum(1 for r in results if r.status == "SKIPPED"),
            "failed_stages": [r.stage for r in failed],
        }

    @staticmethod
    def import_check(module_name: str, import_path: str | None = None) -> tuple[str, str, dict[str, Any]]:
        try:
            if import_path:
                import sys
                if import_path not in sys.path:
                    sys.path.insert(0, import_path)
            module = importlib.import_module(module_name)
            return HealthStatus.PASS.value, f"imported {module_name}", {"module": module.__name__}
        except Exception as exc:  # noqa: BLE001
            return HealthStatus.FAIL.value, f"{type(exc).__name__}: {exc}", {"exception": type(exc).__name__}

    @staticmethod
    def file_check(path: str) -> tuple[str, str, dict[str, Any]]:
        if os_path_exists(path):
            return HealthStatus.PASS.value, f"present: {path}", {"path": path}
        return HealthStatus.FAIL.value, f"missing: {path}", {"path": path}

    @staticmethod
    def sha_check(path: str, expected: str) -> tuple[str, str, dict[str, Any]]:
        if not os_path_exists(path):
            return HealthStatus.FAIL.value, f"missing: {path}", {"path": path}
        from component_contracts import sha256_file
        actual = sha256_file(path)
        if expected and actual != expected:
            return HealthStatus.FAIL.value, f"sha256 mismatch: {actual} != {expected}", {
                "path": path, "actual": actual, "expected": expected}
        return HealthStatus.PASS.value, "sha256 ok", {"path": path, "sha256": actual}


def os_path_exists(path: str) -> bool:
    import os
    return os.path.exists(path)
