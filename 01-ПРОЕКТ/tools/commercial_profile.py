"""Машинно-читаемый Commercial Release Profile: валидация и проверка сборки.

Модуль не меняет политику (tools/release_policy.py) и не запускает модели.
Он только читает профиль, проверяет его структуру/доказательства и
сопоставляет фактический состав bundle с профилем (fail closed).

Использование:
    python -c "import commercial_profile as cp; p=cp.load_profile('tools/commercial_release_profile.json'); print(cp.validate_profile(p))"
"""

from __future__ import annotations

import hashlib

import fnmatch
import hashlib
import json
import os

VALID_STATUSES = {"APPROVED", "CONDITIONAL", "BLOCKED", "RESEARCH_ONLY", "UNVERIFIED"}

REQUIRED_FIELDS = [
    "id", "name", "type", "source_repo", "revision", "weights_id",
    "code_license", "weights_license", "commercial_use", "redistribution",
    "third_party_executable_code", "attribution", "status",
    "evidence_url", "checked_at",
]

STR_FIELDS = [
    "name", "type", "source_repo", "code_license", "weights_license",
    "commercial_use", "redistribution", "attribution", "evidence_url", "checked_at",
]


def load_profile(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


def validate_profile(profile):
    """Вернуть (ok, errors). Fail closed: любая ошибка -> False."""
    errors = []
    if not isinstance(profile, dict):
        return False, ["profile must be a JSON object"]
    if profile.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if profile.get("profile") != "commercial":
        errors.append("profile must be 'commercial'")
    components = profile.get("components")
    if not isinstance(components, list) or not components:
        errors.append("components must be a non-empty list")
        return False, errors

    # уникальность id
    seen = set()
    for c in components:
        if not isinstance(c, dict):
            errors.append("component is not an object")
            continue
        cid = c.get("id")
        if cid in seen:
            errors.append(f"duplicate component id: {cid!r}")
        seen.add(cid)

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        cid = comp.get("id", f"#{idx}")

        for f in REQUIRED_FIELDS:
            if f not in comp:
                errors.append(f"{cid}: missing field {f!r}")

        if not _nonempty_str(cid):
            errors.append(f"component #{idx}: invalid id")

        status = comp.get("status")
        if status not in VALID_STATUSES:
            errors.append(f"{cid}: invalid status {status!r}")

        for f in STR_FIELDS:
            if f in comp and not _nonempty_str(comp.get(f)):
                errors.append(f"{cid}: field {f!r} must be non-empty string")

        if "third_party_executable_code" in comp and not isinstance(
                comp.get("third_party_executable_code"), bool):
            errors.append(f"{cid}: third_party_executable_code must be bool")

        # revision для tts_engine
        if comp.get("type") == "tts_engine":
            if not _nonempty_str(comp.get("revision")):
                errors.append(f"{cid}: tts_engine requires non-empty revision")

        # sha256
        if "sha256" in comp and comp.get("sha256") is not None:
            sha = comp.get("sha256")
            if not (_nonempty_str(sha) and len(sha) == 64):
                errors.append(f"{cid}: sha256 must be 64-char hex or null")

        # evidence_url (непустая строка: URL или путь к документу)
        eu = comp.get("evidence_url")
        if not _nonempty_str(eu):
            errors.append(f"{cid}: evidence_url must be non-empty string")

        # conditions
        if status == "CONDITIONAL":
            conds = comp.get("conditions")
            if not isinstance(conds, list):
                errors.append(f"{cid}: CONDITIONAL requires conditions list")
            if comp.get("commercial_use") not in ("allowed", "conditional"):
                errors.append(
                    f"{cid}: CONDITIONAL commercial_use must be 'allowed' or 'conditional'")
        else:
            if "conditions" in comp and comp.get("conditions") is not None:
                if not isinstance(comp.get("conditions"), list):
                    errors.append(f"{cid}: conditions must be list or null")

        if "conditions_verified" in comp and comp.get("conditions_verified") is not None:
            if not isinstance(comp.get("conditions_verified"), bool):
                errors.append(f"{cid}: conditions_verified must be bool or null")

        if "bundle_paths" in comp and comp.get("bundle_paths") is not None:
            if not isinstance(comp.get("bundle_paths"), list):
                errors.append(f"{cid}: bundle_paths must be list or null")

        # согласованность статуса и лицензий/прав
        cu = comp.get("commercial_use")
        rd = comp.get("redistribution")
        wl = comp.get("weights_license")
        if status == "APPROVED":
            if cu != "allowed" or rd != "allowed":
                errors.append(
                    f"{cid}: APPROVED requires commercial_use=allowed and "
                    f"redistribution=allowed")
            if not _nonempty_str(wl):
                errors.append(f"{cid}: APPROVED requires weights_license")
        if status == "BLOCKED":
            if cu == "allowed" and rd == "allowed":
                errors.append(
                    f"{cid}: BLOCKED cannot have allowed use/redistribution")
        if status == "UNVERIFIED":
            if rd == "allowed" and cu == "allowed":
                errors.append(
                    f"{cid}: UNVERIFIED cannot have allowed use/redistribution")
        if status == "RESEARCH_ONLY":
            if rd == "allowed" and cu == "allowed":
                errors.append(
                    f"{cid}: RESEARCH_ONLY cannot have allowed use/redistribution")

    return len(errors) == 0, errors


def _sha256_file(path):
    hh = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hh.update(chunk)
    return hh.hexdigest()


def check_bundle(profile, bundle_dir):
    """Сопоставить bundle с профилем. Вернуть (ok, errors). Fail closed."""
    errors = []
    if not isinstance(profile, dict):
        return False, ["profile must be an object"]
    ok, verrs = validate_profile(profile)
    if not ok:
        return False, ["invalid profile: " + "; ".join(verrs)]
    if not bundle_dir or not os.path.isdir(bundle_dir):
        return False, [f"bundle not found: {bundle_dir!r}"]

    components = profile.get("components", [])

    all_files = []
    for root, _dirs, files in os.walk(bundle_dir):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, bundle_dir).replace(os.sep, "/")
            all_files.append((rel, full))

    # 1. XTTS веса (BLOCKED)
    for rel, full in all_files:
        low = rel.lower()
        if "xtts" in low:
            base = low.rsplit("/", 1)[-1]
            weight_exts = (".pth", ".pt", ".bin", ".safetensors", ".ckpt",
                           ".onnx", ".h5", ".msgpack", ".gguf")
            if ("models--" in low and "xtts" in low) or base.endswith(weight_exts):
                errors.append(f"BLOCKED: XTTS weights found: {rel}")

    # 2. Piper (RESEARCH_ONLY)
    for rel, full in all_files:
        low = rel.lower()
        if "piper" in low:
            base = low.rsplit("/", 1)[-1]
            weight_exts = (".pth", ".pt", ".bin", ".safetensors", ".ckpt",
                           ".onnx", ".h5", ".msgpack", ".gguf")
            if ("models--" in low) or base.endswith(weight_exts):
                errors.append(f"RESEARCH_ONLY: Piper artifact found: {rel}")

    # 3. каталоги моделей (веса не должны входить в bundle)
    for rel, full in all_files:
        low = rel.lower()
        if "models--" in low:
            errors.append(f"model cache in bundle: {rel}")

    # 4. голосовые ресурсы (.wav)
    import fnmatch
    allowed_wav = []
    for c in components:
        if c.get("type") == "voice_resource":
            for pat in (c.get("bundle_paths") or []):
                allowed_wav.append((c, pat))
    for rel, full in all_files:
        if not rel.lower().endswith(".wav"):
            continue
        matched = None
        for c, pat in allowed_wav:
            if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(
                    rel.split("/")[-1], pat):
                matched = c
                break
        if matched is None:
            errors.append(f"unknown voice resource: {rel}")
            continue
        st = matched.get("status")
        if st == "APPROVED":
            pass
        elif st == "CONDITIONAL":
            if not matched.get("conditions_verified"):
                errors.append(
                    f"{matched.get('id')}: CONDITIONAL without verified "
                    f"conditions ({rel})")
        else:
            errors.append(
                f"{matched.get('id')}: status {st} blocks bundle ({rel})")
        sha = matched.get("sha256")
        if sha:
            actual = _sha256_file(full)
            if actual != sha:
                errors.append(
                    f"{matched.get('id')}: sha256 mismatch for {rel}")

    # 5. неизвестные бинарные артефакты
    binary_exts = (".bin", ".safetensors", ".pt", ".pth", ".ckpt", ".onnx",
                   ".gguf", ".h5", ".msgpack")
    for rel, full in all_files:
        if not rel.lower().endswith(binary_exts):
            continue
        covered = False
        for c in components:
            for pat in (c.get("bundle_paths") or []):
                if fnmatch.fnmatch(rel, pat):
                    covered = True
                    break
            if covered:
                break
        if not covered:
            errors.append(f"unknown binary artifact: {rel}")

    # 6. CONDITIONAL компоненты, присутствующие в bundle без верификации
    for c in components:
        if c.get("status") != "CONDITIONAL":
            continue
        if c.get("conditions_verified"):
            continue
        for pat in (c.get("bundle_paths") or []):
            for rel, full in all_files:
                if fnmatch.fnmatch(rel, pat):
                    errors.append(
                        f"{c.get('id')}: CONDITIONAL without verified "
                        f"conditions ({rel})")

    return len(errors) == 0, errors
