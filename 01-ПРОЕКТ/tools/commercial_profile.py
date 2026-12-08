"""Машинно-читаемый Commercial Release Profile: валидация и проверка сборки.

Модуль не меняет политику (tools/release_policy.py) и не запускает модели.
Он только читает профиль, проверяет его структуру/доказательства и
сопоставляет фактический состав дистрибутива с профилем (fail closed).

Ключевые правила (Sprint 9):

* производственный профиль закреплён по SHA-256 и не подменяется аргументом;
* ревизии компонентов должны быть закреплёнными коммитами, а не `main`;
* CONDITIONAL/APPROVED-компонент допускается только с проверяемыми
  доказательствами выполнения условий;
* каждый распространяемый бинарный/голосовой/модельный артефакт обязан иметь
  запись в профиле, статус APPROVED (или CONDITIONAL с доказательствами) и
  совпадающий SHA-256;
* контейнеры (`app.zip`, `engine.zip`, SFX, PyInstaller) раскрываются;
* неизвестный бинарный артефакт блокирует коммерческую сборку.

Использование:
    python -c "import commercial_profile as cp; p=cp.load_profile('tools/commercial_release_profile.json'); print(cp.validate_profile(p))"
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re

import archive_inventory

VALID_STATUSES = {"APPROVED", "CONDITIONAL", "BLOCKED", "RESEARCH_ONLY", "UNVERIFIED"}
BLOCKING_STATUSES = {"BLOCKED", "UNVERIFIED", "RESEARCH_ONLY"}

# Движки, исключённые из коммерческой поставки решением владельца:
# XTTS-v2 (CPML, D-01) и MOSS-TTS-Realtime (D-03). Профиль не должен
# объявлять их ни как компонент, ни как путь поставки.
EXCLUDED_ENGINE_HINTS = ("xtts", "moss")
EXCLUDED_COMPONENT_FIELDS = ("id", "source_repo", "weights_id")

PRODUCTION_PROFILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "commercial_release_profile.json")

# Закреплённый отпечаток производственного профиля. Любая правка
# `tools/commercial_release_profile.json` обнаруживается как несовпадение и
# блокирует коммерческую сборку до осознанного обновления этого значения.
PRODUCTION_PROFILE_SHA256 = (
    "607135cbe6f4476d1250df45ed4438b35ed5e570a8d5a678c0ca1af7e0f88cb7")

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

FLOATING_REVISIONS = {"main", "master", "latest", "head", "dev", "stable",
                      "trunk", "default", "nightly"}

# --- Классификация артефактов -------------------------------------------
VOICE_EXTS = {".wav", ".flac", ".mp3", ".ogg", ".oga", ".opus", ".m4a",
              ".aiff", ".aif", ".wma"}
WEIGHT_EXTS = {".bin", ".pt", ".pth", ".ckpt", ".ckpt2", ".safetensors",
               ".safetensor", ".onnx", ".gguf", ".ggml", ".h5", ".msgpack",
               ".joblib", ".pkl", ".pickle", ".npz", ".npy", ".weights",
               ".tflite", ".pdparams", ".model", ".ftz", ".mar"}
EXEC_EXTS = {".exe", ".dll", ".pyd", ".so", ".dylib", ".node", ".scr",
             ".com", ".msi", ".sys", ".bat", ".cmd", ".ps1"}
# Архивы дистрибутивов (wheel/egg/tar) — не модели и не голос: их содержимое
# не является артефактом, который надо лицензировать отдельно.
ARCHIVE_EXTS = {".whl", ".egg", ".jar", ".tar", ".gz", ".tgz", ".bz2",
                ".xz", ".rar", ".cab", ".zipx"}

TEXT_EXTS = {".py", ".pyc", ".pyo", ".pyi", ".txt", ".md", ".json", ".qml",
             ".js", ".ts", ".css", ".html", ".htm", ".xml", ".yaml", ".yml",
             ".toml", ".ini", ".cfg", ".conf", ".csv", ".tsv", ".log",
             ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".bmp",
             ".woff", ".woff2", ".ttf", ".otf", ".sha256", ".spec", ".rst",
             ".c", ".h", ".cpp", ".hpp", ".cc", ".cmake", ".in", ".license",
             ".metallib", ".glsl", ".vert", ".frag"}

# Каталоги, где лежит runtime, а не «контролируемые» компоненты. Внутри них
# обычные .dll/.pyd/.py разрешены, но модели и голосовые ресурсы всё равно
# контролируются (проверка расширения/сигнатуры идёт раньше зоны).
RUNTIME_PREFIXES = ("engine/", "_internal/", "app/_internal/", "app/engine/",
                    "site-packages/")

# Исполняемые файлы, которые производит сама сборка из исходников репозитория
# (PyInstaller bootloader и установщик). Они не компоненты лицензионного
# профиля, но и не «неизвестный исполняемый компонент».
BUILD_OUTPUT_EXECUTABLES = {"auraloom.exe", "auraloom-setup.exe", "setup.exe",
                            "uninstall.exe"}

HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX_REV = re.compile(r"^[0-9a-f]{7,64}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Профиль
# ---------------------------------------------------------------------------
def load_profile(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def profile_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_production_profile(path=None):
    """Проверить, что это закреплённый производственный профиль.

    Возвращает (ok, errors). Внешний профиль и любая правка файла — ошибка.
    """
    real = os.path.abspath(path or PRODUCTION_PROFILE)
    if real.lower() != os.path.abspath(PRODUCTION_PROFILE).lower():
        return False, [
            f"commercial release uses only the production profile: {real}"]
    if not os.path.isfile(real):
        return False, [f"production profile not found: {real}"]
    actual = profile_sha256(real)
    if actual != PRODUCTION_PROFILE_SHA256:
        return False, [
            "production profile changed: "
            f"{actual} != {PRODUCTION_PROFILE_SHA256}"]
    return True, []


def _nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


def _revision_errors(cid, revision):
    errors = []
    if not _nonempty_str(revision):
        return [f"{cid}: tts_engine requires non-empty revision"]
    low = revision.strip().lower()
    if low in FLOATING_REVISIONS:
        errors.append(f"{cid}: revision {revision!r} is a floating ref")
    elif not HEX_REV.match(low):
        errors.append(
            f"{cid}: revision {revision!r} is not a pinned commit hash")
    return errors


def _condition_errors(comp, base_dir=None):
    """Проверить записи доказательств выполнения условий компонента."""
    cid = comp.get("id")
    conds = comp.get("conditions")
    if not isinstance(conds, list) or not conds:
        return [f"{cid}: no conditions declared"]
    errors = []
    for idx, cond in enumerate(conds):
        label = f"{cid}: condition #{idx + 1}"
        if not isinstance(cond, dict):
            errors.append(f"{label} has no evidence record")
            continue
        for key in ("id", "evidence", "verified_at", "result"):
            if not _nonempty_str(cond.get(key)):
                errors.append(f"{label}: missing {key}")
        if cond.get("component") and cond.get("component") != cid:
            errors.append(
                f"{label}: evidence belongs to {cond.get('component')!r}")
        result = str(cond.get("result") or "").strip().lower()
        if result and result not in ("pass", "passed", "verified"):
            errors.append(f"{label}: result {cond.get('result')!r} is not pass")
        checked = str(cond.get("verified_at") or "").strip()
        if checked and not ISO_DATE.match(checked):
            errors.append(f"{label}: verified_at must be YYYY-MM-DD")
        evidence = cond.get("evidence")
        if _nonempty_str(evidence):
            if evidence.lower().startswith(("http://", "https://")):
                errors.append(
                    f"{label}: remote evidence cannot be verified offline")
            else:
                path = evidence
                if not os.path.isabs(path) and base_dir:
                    path = os.path.join(base_dir, path)
                if not os.path.isfile(path):
                    errors.append(
                        f"{label}: evidence not found: {evidence}")
                else:
                    try:
                        with open(path, encoding="utf-8", errors="replace") as fh:
                            if not fh.read(1):
                                errors.append(
                                    f"{label}: evidence is empty: {evidence}")
                    except OSError as exc:
                        errors.append(
                            f"{label}: evidence unreadable: {exc}")
    return errors


def conditions_verified(comp, base_dir=None):
    """(ok, errors) для CONDITIONAL/APPROVED-компонента."""
    cid = comp.get("id")
    if comp.get("conditions_verified") is not True:
        return False, [f"{cid}: conditions are not verified"]
    errors = _condition_errors(comp, base_dir)
    return (not errors), errors


def validate_profile(profile):
    """Вернуть (ok, errors). Fail closed: любая ошибка -> False.

    Структурная проверка: типы, обязательные поля, согласованность статусов,
    закреплённые ревизии, формат доказательств. Готовность к выпуску
    проверяет `check_bundle` (там же требования к фактам и SHA-256).
    """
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

        if comp.get("type") == "tts_engine":
            errors.extend(_revision_errors(cid, comp.get("revision")))
            weights_id = comp.get("weights_id")
            if _nonempty_str(weights_id) and \
                    weights_id.strip().lower() in FLOATING_REVISIONS:
                errors.append(
                    f"{cid}: weights_id {weights_id!r} is a floating ref")

        if "sha256" in comp and comp.get("sha256") is not None:
            sha = comp.get("sha256")
            if not (_nonempty_str(sha) and HEX64.match(sha.lower())):
                errors.append(f"{cid}: sha256 must be 64-char hex or null")

        eu = comp.get("evidence_url")
        if not _nonempty_str(eu):
            errors.append(f"{cid}: evidence_url must be non-empty string")

        conds = comp.get("conditions")
        if status == "CONDITIONAL":
            if not isinstance(conds, list):
                errors.append(f"{cid}: CONDITIONAL requires conditions list")
            if comp.get("commercial_use") not in ("allowed", "conditional"):
                errors.append(
                    f"{cid}: CONDITIONAL commercial_use must be 'allowed' or "
                    f"'conditional'")
        else:
            if conds is not None and not isinstance(conds, list):
                errors.append(f"{cid}: conditions must be list or null")

        if "conditions_verified" in comp and comp.get("conditions_verified") is not None:
            if not isinstance(comp.get("conditions_verified"), bool):
                errors.append(f"{cid}: conditions_verified must be bool or null")

        # Самодекларация CONDITIONAL без записей доказательств запрещена:
        # флаг `conditions_verified=true` обязан опираться на проверяемые
        # записи. Для APPROVED требование проверяется в `check_bundle`, где
        # видно, что именно уезжает в дистрибутив.
        if comp.get("conditions_verified") is True and status == "CONDITIONAL":
            if not isinstance(conds, list) or not conds:
                errors.append(
                    f"{cid}: conditions_verified=true requires condition "
                    f"evidence records")
            elif not any(isinstance(c, dict) for c in conds):
                errors.append(
                    f"{cid}: conditions_verified=true requires structured "
                    f"evidence records")

        if "bundle_paths" in comp and comp.get("bundle_paths") is not None:
            if not isinstance(comp.get("bundle_paths"), list):
                errors.append(f"{cid}: bundle_paths must be list or null")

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
        if status in ("UNVERIFIED", "RESEARCH_ONLY"):
            if rd == "allowed" and cu == "allowed":
                errors.append(
                    f"{cid}: {status} cannot have allowed use/redistribution")

        # XTTS и MOSS не входят в коммерческую поставку: профиль не должен
        # объявлять их компонентами (даже APPROVED).
        for field in EXCLUDED_COMPONENT_FIELDS:
            value = str(comp.get(field) or "").lower()
            for hint in EXCLUDED_ENGINE_HINTS:
                if hint in value:
                    errors.append(
                        f"{cid}: {field} references excluded engine "
                        f"{hint!r} (XTTS/MOSS are not in the commercial "
                        f"profile)")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Классификация артефактов
# ---------------------------------------------------------------------------
def _in_runtime_zone(path):
    low = path.lower()
    return any(low.startswith(prefix) for prefix in RUNTIME_PREFIXES)


def _sniff(head: bytes) -> str:
    if not head:
        return "empty"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] in (b"fLaC", b"OggS") or head[:3] == b"ID3":
        return "wav"
    if head[:4] == b"GGUF" or head[:4] == b"gguf":
        return "gguf"
    if head[:4] == b"PK\x03\x04":
        return "zip"
    if len(head) >= 9 and head[8:9] == b"{":
        try:
            header = int.from_bytes(head[:8], "little")
            if 2 < header < 100 * 1024 * 1024:
                return "safetensors"
        except ValueError:
            pass
    if b"\x00" not in head:
        try:
            head.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            return "binary"
    return "binary"


def classify(entry) -> str:
    """Категория записи: voice/model/exec/unknown_binary/runtime/data.

    Решение принимается по расширению и сигнатуре содержимого, а не только
    по имени: переименованный в `.dat` вес XTTS всё равно модель. Сигнатура
    читается только для неопределённых расширений — иначе каждый из 55k
    членов `engine.zip` означал бы лишнее открытие архива.
    """
    path = entry.path.replace("\\", "/").lstrip("./")
    base = path.rsplit("/", 1)[-1].lower()
    ext = os.path.splitext(base)[1]
    runtime = _in_runtime_zone(path)
    if base in BUILD_OUTPUT_EXECUTABLES:
        return "build_output"
    if ext in VOICE_EXTS:
        return "voice_resource"
    if ext in WEIGHT_EXTS:
        # `.pth` в site-packages — путь Python (distutils-precedence.pth),
        # а не веса: текстовое содержимое в runtime-зоне.
        if runtime and _sniff(entry.head()) == "text":
            return "runtime"
        return "model_weights"
    if ext in EXEC_EXTS:
        return "runtime" if runtime else "executable"
    if ext in ARCHIVE_EXTS:
        return "runtime" if runtime else "data"
    if ext in TEXT_EXTS:
        return "runtime" if runtime else "data"
    sniff = _sniff(entry.head())
    if sniff == "wav":
        return "voice_resource"
    if sniff in ("safetensors", "gguf"):
        return "model_weights"
    if sniff == "zip":
        # Torch/`.pt`-чекпойнт — это ZIP, в том числе переименованный в .dat.
        return "model_weights"
    if sniff == "text":
        return "runtime" if runtime else "data"
    if sniff == "binary":
        # Данные Qt/шрифты/переводы в runtime-зоне — не модель и не голос.
        return "runtime" if runtime else "unknown_binary"
    # Пустая запись/неизвестная сигнатура: решает зона и расширение.
    if runtime or not ext:
        return "runtime" if runtime else "data"
    return "unknown_binary"


CONTROLLED_CATEGORIES = {"voice_resource", "model_weights", "executable",
                         "unknown_binary"}


BUNDLE_ROOTS = ("app/_internal/", "app/engine/", "app/", "payload/",
                "engine/Lib/site-packages/", "engine/", "_internal/",
                "lib/site-packages/", "site-packages/")


def _path_variants(rel_path):
    """Все корни, в которых может лежать один и тот же путь bundle.

    PyInstaller кладёт данные в `_internal/`, комплект — в `app/`, движок — в
    `engine/Lib/site-packages/`. Профиль описывает логический путь
    (`voices/prompts/prompt_*.wav`), поэтому сравниваем все варианты.
    """
    rel = rel_path.replace("\\", "/").lower()
    variants = {rel, rel.rsplit("/", 1)[-1]}
    stack = [rel]
    while stack:
        current = stack.pop()
        for prefix in BUNDLE_ROOTS:
            if current.startswith(prefix):
                nxt = current[len(prefix):]
                if nxt and nxt not in variants:
                    variants.add(nxt)
                    stack.append(nxt)
    return variants


def _matches(rel_path, pattern):
    pat = pattern.replace("\\", "/").lower()
    return any(fnmatch.fnmatchcase(candidate, pat)
               for candidate in _path_variants(rel_path))


def _covering(components, entry):
    matches = []
    for comp in components:
        for pat in (comp.get("bundle_paths") or []):
            if not isinstance(pat, str):
                continue
            if _matches(entry.path, pat):
                matches.append(comp)
                break
    return matches


# ---------------------------------------------------------------------------
# Проверка дистрибутива
# ---------------------------------------------------------------------------
def _check_declared(components, base_dir):
    """Статусы и доказательства по самим компонентам профиля."""
    errors = []
    for comp in components:
        cid = comp.get("id")
        status = comp.get("status")
        if status in BLOCKING_STATUSES:
            errors.append(f"{cid}: status {status} blocks commercial release")
            continue
        if status == "CONDITIONAL":
            ok, cerrs = conditions_verified(comp, base_dir)
            if not ok:
                errors.append(
                    f"{cid}: CONDITIONAL without verified evidence "
                    f"({cerrs[0]})")
            continue
        if status == "APPROVED" and comp.get("type") == "tts_engine":
            ok, cerrs = conditions_verified(comp, base_dir)
            if not ok:
                errors.append(
                    f"{cid}: APPROVED engine without verifiable evidence "
                    f"({cerrs[0]})")
    return errors


def _name_nets(entry):
    """Именные ловушки: XTTS, Piper, кэш моделей. Дополняют классификацию.

    Исходники с `xtts`/`piper` в имени (`tools/check_xtts.py`) весами не
    являются и не блокируются: ловушка срабатывает на кэш `models--` и на
    файлы весов/исполняемых компонентов.
    """
    low = entry.path.replace("\\", "/").lower()
    errors = []
    base = low.rsplit("/", 1)[-1]
    ext = os.path.splitext(base)[1]
    if "xtts" in low:
        if "models--" in low or ext in WEIGHT_EXTS:
            errors.append(f"BLOCKED: XTTS weights found: {entry.display}")
    if "moss" in low:
        if "models--" in low or ext in WEIGHT_EXTS or ext in EXEC_EXTS:
            errors.append(
                f"RESEARCH_ONLY: MOSS artifact found: {entry.display}")
    if "piper" in low:
        if "models--" in low or ext in WEIGHT_EXTS or ext in EXEC_EXTS:
            errors.append(f"RESEARCH_ONLY: Piper artifact found: {entry.display}")
    if "models--" in low:
        errors.append(f"model cache in bundle: {entry.display}")
    return errors


def _classify_entries(components, inventory, base_dir, errors):
    """Сопоставить контролируемые записи инвентаря с профилем."""
    for entry in inventory.entries:
        if archive_inventory._is_container_name(entry.path):
            continue
        category = classify(entry)
        if category not in CONTROLLED_CATEGORIES:
            continue
        matches = _covering(components, entry)
        if not matches:
            if category == "voice_resource":
                errors.append(f"unknown voice resource: {entry.display}")
            else:
                errors.append(
                    f"unknown binary artifact ({category}): {entry.display}")
            continue
        if len(matches) > 1:
            ids = ", ".join(str(m.get("id")) for m in matches)
            errors.append(
                f"ambiguous component for {entry.display}: {ids}")
            continue
        comp = matches[0]
        cid = comp.get("id")
        status = comp.get("status")
        if status == "APPROVED":
            pass
        elif status == "CONDITIONAL":
            ok, _cerrs = conditions_verified(comp, base_dir)
            if not ok:
                errors.append(
                    f"{cid}: status CONDITIONAL blocks bundle ({entry.display})")
        else:
            errors.append(
                f"{cid}: status {status} blocks bundle ({entry.display})")
        sha = comp.get("sha256")
        if not _nonempty_str(sha):
            errors.append(
                f"{cid}: missing sha256 for shipped artifact ({entry.display})")
        else:
            try:
                actual = entry.sha256()
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    f"{cid}: cannot hash {entry.display}: {exc}")
                continue
            if actual != str(sha).lower():
                errors.append(f"{cid}: sha256 mismatch for {entry.display}")


def check_bundle(profile, bundle, base_dir=None):
    """Сопоставить дистрибутив с профилем. Вернуть (ok, errors). Fail closed.

    `bundle` — каталог или один файл-контейнер (ZIP/SFX). Содержимое архивов
    раскрывается рекурсивно.
    """
    if not isinstance(profile, dict):
        return False, ["profile must be an object"]
    ok, verrs = validate_profile(profile)
    if not ok:
        return False, ["invalid profile: " + "; ".join(verrs)]
    if not bundle or not os.path.exists(bundle):
        return False, [f"bundle not found: {bundle!r}"]

    root = base_dir or os.path.dirname(os.path.abspath(__file__))
    components = profile.get("components", [])

    inventory = archive_inventory.inspect(bundle)
    errors = list(inventory.problems)
    errors.extend(_check_declared(components, root))

    for entry in inventory.entries:
        errors.extend(_name_nets(entry))

    _classify_entries(components, inventory, root, errors)
    return len(errors) == 0, errors


def check_installer(profile, installer, bundle, base_dir=None):
    """Проверить итоговый установщик: содержимое == проверенный payload."""
    errors = []
    if not os.path.isfile(installer):
        return False, [f"installer not found: {installer!r}"]
    if not bundle or not os.path.exists(bundle):
        return False, [f"payload not found: {bundle!r}"]

    inv = archive_inventory.inspect(installer)
    errors.extend(inv.problems)
    if not inv.containers:
        errors.append(
            f"{installer}: содержимое установщика не удалось проверить")
        return False, errors

    # Установщик хранит файлы payload как есть (включая PyInstaller-EXE
    # как единый файл), поэтому сравниваем на уровне файловой системы, не
    # раскрывая PyInstaller-контейнеры payload.
    expected = {}
    for root, _dirs, files in os.walk(bundle):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, bundle).replace(os.sep, "/")
            expected[rel] = os.path.getsize(full)
    errors.extend(archive_inventory.compare_container(inv, expected))

    ok, checked = check_bundle(profile, bundle, base_dir=base_dir or
                               os.path.dirname(os.path.abspath(__file__)))
    if not ok:
        errors.extend(checked)
    return len(errors) == 0, errors
