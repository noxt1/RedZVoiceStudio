"""Auraloom Build Profile — TEST BUILD vs COMMERCIAL BUILD."""

from __future__ import annotations

import os
from typing import Any


def current_profile() -> str:
    value = (os.environ.get("AURALOOM_BUILD_PROFILE")
             or os.environ.get("AURALOOM_BUILD")
             or "commercial").strip().lower()
    if value in ("test", "testing", "tester"):
        return "test"
    return "commercial"


def is_test_build() -> bool:
    return current_profile() == "test"


def profile_config() -> dict[str, Any]:
    test = is_test_build()
    return {
        "profile": current_profile(),
        "show_technical_details": test,
        "auto_create_diagnostic_zip_on_failure": test,
        "allow_save_directory_choice": test,
        "simplified_user_messages": not test,
        "voluntary_report_upload": True,
        "local_zip_fallback": True,
        "internal_validation_strictness": "same",
        "min_validation_strictness": "same_as_test",
    }
