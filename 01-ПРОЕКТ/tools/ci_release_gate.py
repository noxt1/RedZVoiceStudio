#!/usr/bin/env python3
"""CI-гейт релизной схемы Auraloom.

Проверяет то, что нельзя проверить линтером и что легко сломать случайно:

1. Apache-дефолт: `DEFAULT_ENGINE` входит в Apache-список, у всех Apache-
   движков лицензия Apache-2.0 и веса разрешено распространять.
2. XTTS заблокирован без `cpml_acceptance.json`: политика не пускает движок,
   `sanitize_engine` откатывает на дефолт, `tts_backends.create("xtts")`
   бросает PermissionError; после принятия CPML в research-редакции —
   разрешает, после отзыва — снова блокирует. В коммерческой/Steam-редакции
   принятие CPML НЕ открывает XTTS.
3. Steam-маркер: в бандле есть `steam_release.flag` (в корне или в
   `_internal/`, куда его кладёт PyInstaller) с содержимым `steam`, и
   `AURALOOM_RELEASE=steam` даёт профиль `steam`.
4. В Steam-бандле нет XTTS-весов: ни кэша `models--tts-hub--XTTS-v2`, ни
   файлов весов с `xtts` в пути. Исходники (`tools/*xtts*.py`) допустимы.
5. Единый allowlist движков по редакциям (`release_policy`): commercial без
   XTTS/MOSS, research — MOSS доступен, XTTS только после CPML.

Запуск:
    python tools/ci_release_gate.py                       # бандл по умолчанию
    python tools/ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom
    python tools/ci_release_gate.py --policy-only         # без сборки
    python tools/ci_release_gate.py --json

Commercial Release Gate (Sprint 9):

    python tools/ci_release_gate.py --commercial --policy-only
    python tools/ci_release_gate.py --commercial --bundle <payload>
    python tools/ci_release_gate.py --commercial --bundle <payload> \\
        --installer <Setup.exe>

`--bundle` можно указывать несколько раз (app/engine/итоговый установщик).
`--profile` в коммерческом режиме запрещён: используется только закреплённый
производственный профиль `tools/commercial_release_profile.json`; внешний
профиль доступен только с `--unsafe-test-profile` в изолированных тестах.

Код возврата: 0 — все проверки прошли, 1 — есть провал, 2 — ошибка запуска.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUNDLE = os.path.normpath(os.path.join(
    ROOT, "..", "03-ТЕСТОВЫЙ-EXE", "Auraloom"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_policy as policy  # noqa: E402
import tts_backends as tts  # noqa: E402
try:
    import commercial_profile as cprof  # noqa: E402
except Exception:  # noqa: BLE001
    cprof = None

WEIGHT_EXTENSIONS = (".pth", ".pt", ".bin", ".safetensors", ".ckpt",
                     ".onnx", ".h5", ".msgpack", ".gguf")
# Исходники и документация про XTTS не являются весами и остаются в бандле.
ALLOWED_XTTS_SUFFIXES = (".py", ".pyc", ".pyo", ".md", ".txt", ".json",
                         ".qml", ".png", ".svg", ".ico", ".html", ".spec")
XTTS_CACHE_DIR = "models--tts-hub--xtts-v2"


class Check:
    def __init__(self, cid: str, title: str) -> None:
        self.id = cid
        self.title = title
        self.ok = False
        self.detail = ""

    def pass_(self, detail: str) -> "Check":
        self.ok = True
        self.detail = detail
        return self

    def fail(self, detail: str) -> "Check":
        self.ok = False
        self.detail = detail
        return self

    def as_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "ok": self.ok,
                "detail": self.detail}


def check_apache_default() -> Check:
    """Дефолт релиза — Apache-2.0, а не CPML-движок."""
    chk = Check("apache-default", "Apache-2.0 — дефолт релиза")
    problems: list[str] = []
    if policy.DEFAULT_ENGINE not in policy.APACHE_ENGINES:
        problems.append(
            f"DEFAULT_ENGINE={policy.DEFAULT_ENGINE!r} не входит в APACHE_ENGINES")
    if policy.DEFAULT_ENGINE == policy.CPML_ENGINE:
        problems.append("дефолтом выбран CPML-движок XTTS")
    for engine_id in policy.APACHE_ENGINES:
        try:
            spec = tts.engine_spec(engine_id)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{engine_id}: нет спецификации ({exc})")
            continue
        license_name = str(spec.get("license") or "")
        if "apache" not in license_name.lower():
            problems.append(f"{engine_id}: лицензия {license_name!r}, не Apache-2.0")
        if not spec.get("weights_redistributable"):
            problems.append(f"{engine_id}: weights_redistributable=False")
    if problems:
        return chk.fail("; ".join(problems))
    spec = tts.engine_spec(policy.DEFAULT_ENGINE)
    return chk.pass_(
        f"{policy.DEFAULT_ENGINE} ({spec['license']}), "
        f"Apache-движков: {len(policy.APACHE_ENGINES)}")


def check_xtts_gate() -> Check:
    """XTTS включается только файлом принятия CPML."""
    chk = Check("xtts-gate", "XTTS заблокирован без cpml_acceptance.json")
    old = os.environ.get("AURALOOM_WORKSPACE")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AURALOOM_WORKSPACE"] = tmp
        try:
            problems: list[str] = []
            if policy.cpml_accepted(tmp):
                problems.append("свежий workspace считается принявшим CPML")
            if policy.engine_allowed(policy.CPML_ENGINE, tmp):
                problems.append("engine_allowed('xtts') без принятия = True")
            sanitized = policy.sanitize_engine(policy.CPML_ENGINE, tmp)
            if sanitized != policy.DEFAULT_ENGINE:
                problems.append(
                    f"sanitize_engine('xtts') -> {sanitized!r}, "
                    f"ожидался {policy.DEFAULT_ENGINE!r}")
            try:
                tts.create(policy.CPML_ENGINE)
            except PermissionError:
                pass
            except Exception as exc:  # noqa: BLE001
                problems.append(
                    f"create('xtts') дал {type(exc).__name__}, ожидался PermissionError")
            else:
                problems.append("create('xtts') создал бэкенд без принятия CPML")
            if not policy.blocked_reason(policy.CPML_ENGINE, tmp):
                problems.append("blocked_reason('xtts') пуст без принятия CPML")
            if problems:
                return chk.fail("; ".join(problems))

            # Обратная сторона в research-редакции: принятие открывает XTTS,
            # а отзыв снова закрывает. Редакция задаётся явно, чтобы проверка
            # не зависела от окружения сборки (commercial выставляет
            # AURALOOM_EDITION=commercial).
            old_edition = os.environ.get(policy.EDITION_ENV)
            try:
                os.environ[policy.EDITION_ENV] = "research"
                policy.accept_cpml(tmp, method="ci-gate")
                try:
                    if not policy.cpml_accepted(tmp):
                        return chk.fail("accept_cpml() не создал валидный файл")
                    backend = tts.create(policy.CPML_ENGINE)
                    if type(backend).__name__ != "XttsBackend":
                        return chk.fail(
                            f"после принятия создан {type(backend).__name__}")
                finally:
                    policy.revoke_cpml(tmp)
                if policy.cpml_accepted(tmp):
                    return chk.fail("revoke_cpml() не убрал принятие")

                # Коммерческая редакция: принятие CPML не является ключом.
                os.environ[policy.EDITION_ENV] = "commercial"
                policy.accept_cpml(tmp, method="ci-gate")
                try:
                    if policy.engine_allowed(policy.CPML_ENGINE, tmp):
                        problems.append(
                            "commercial: engine_allowed('xtts') после "
                            "принятия CPML = True")
                    if policy.sanitize_engine(
                            policy.CPML_ENGINE, tmp) != policy.DEFAULT_ENGINE:
                        problems.append(
                            "commercial: sanitize_engine('xtts') не откатился")
                    try:
                        tts.create(policy.CPML_ENGINE)
                    except PermissionError:
                        pass
                    else:
                        problems.append(
                            "commercial: create('xtts') создал бэкенд после "
                            "принятия CPML")
                    reason = policy.blocked_reason(policy.CPML_ENGINE, tmp)
                    if not reason or "коммерческ" not in reason.lower():
                        problems.append(
                            "commercial: blocked_reason не объясняет запрет "
                            "редакции")
                finally:
                    policy.revoke_cpml(tmp)
            finally:
                if old_edition is None:
                    os.environ.pop(policy.EDITION_ENV, None)
                else:
                    os.environ[policy.EDITION_ENV] = old_edition
            if problems:
                return chk.fail("; ".join(problems))
        finally:
            if old is None:
                os.environ.pop("AURALOOM_WORKSPACE", None)
            else:
                os.environ["AURALOOM_WORKSPACE"] = old
    return chk.pass_("без файла — PermissionError; с файлом — XttsBackend; "
                     "после отзыва — снова блок; commercial не открывается")


def check_engine_editions() -> Check:
    """Единый allowlist движков по редакциям (research_policy)."""
    chk = Check("engine-editions", "Allowlist движков по редакциям")
    problems: list[str] = []
    old_edition = os.environ.get(policy.EDITION_ENV)
    old_ws = os.environ.get("AURALOOM_WORKSPACE")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AURALOOM_WORKSPACE"] = tmp
        try:
            os.environ[policy.EDITION_ENV] = "commercial"
            for engine_id in policy.COMMERCIAL_ENGINES:
                if not policy.engine_allowed(engine_id, tmp):
                    problems.append(f"commercial: {engine_id} запрещён")
            for engine_id in policy.RESEARCH_ONLY_ENGINES:
                if policy.engine_allowed(engine_id, tmp):
                    problems.append(f"commercial: {engine_id} разрешён")
            if policy.sanitize_engine(
                    policy.MOSS_ENGINE, tmp) != policy.DEFAULT_ENGINE:
                problems.append("commercial: sanitize_engine(MOSS) не откатился")
            if policy.MOSS_ENGINE in tts.engine_ids():
                problems.append("commercial: MOSS остался в каталоге движков")
            try:
                tts.create(policy.MOSS_ENGINE)
            except PermissionError:
                pass
            else:
                problems.append("commercial: create(MOSS) создал бэкенд")

            os.environ[policy.EDITION_ENV] = "research"
            for engine_id in policy.COMMERCIAL_ENGINES + (policy.MOSS_ENGINE,):
                if not policy.engine_allowed(engine_id, tmp):
                    problems.append(f"research: {engine_id} запрещён")
            if policy.MOSS_ENGINE not in tts.engine_ids():
                problems.append("research: MOSS отсутствует в каталоге движков")
            if policy.engine_allowed(policy.CPML_ENGINE, tmp):
                problems.append("research: XTTS разрешён без принятия CPML")
        finally:
            if old_edition is None:
                os.environ.pop(policy.EDITION_ENV, None)
            else:
                os.environ[policy.EDITION_ENV] = old_edition
            if old_ws is None:
                os.environ.pop("AURALOOM_WORKSPACE", None)
            else:
                os.environ["AURALOOM_WORKSPACE"] = old_ws
    if problems:
        return chk.fail("; ".join(problems))
    return chk.pass_("commercial: XTTS/MOSS запрещены; research: MOSS доступен, "
                     "XTTS только по CPML")


def find_steam_marker(bundle: str) -> str:
    for rel in (policy.STEAM_MARKER,
                os.path.join("_internal", policy.STEAM_MARKER)):
        path = os.path.join(bundle, rel)
        if os.path.isfile(path):
            return path
    return ""


def check_steam_marker(bundle: str) -> Check:
    """Steam-бандл обязан нести маркер профиля."""
    chk = Check("steam-marker", "steam_release.flag в бандле")
    if not bundle:
        return chk.fail("не задан путь к бандлу")
    marker = find_steam_marker(bundle)
    if not marker:
        return chk.fail(
            f"{policy.STEAM_MARKER} не найден ни в корне, ни в _internal/ "
            f"({bundle})")
    try:
        with open(marker, encoding="utf-8") as fh:
            content = fh.read().strip()
    except OSError as exc:
        return chk.fail(f"маркер не читается: {exc}")
    if content != "steam":
        return chk.fail(f"маркер содержит {content!r}, ожидалось 'steam'")

    old = os.environ.get("AURALOOM_RELEASE")
    os.environ["AURALOOM_RELEASE"] = "steam"
    try:
        label = policy.release_label()
    finally:
        if old is None:
            os.environ.pop("AURALOOM_RELEASE", None)
        else:
            os.environ["AURALOOM_RELEASE"] = old
    if label != "steam":
        return chk.fail(f"AURALOOM_RELEASE=steam дал профиль {label!r}")
    return chk.pass_(os.path.relpath(marker, bundle).replace(os.sep, "/"))


def looks_like_xtts_weights(rel_path: str) -> bool:
    """Файл — это веса XTTS, а не код/демо с XTTS в имени.

    Пакет Coqui TTS везёт примеры вроде demos/xtts_ft_demo/*.ipynb и
    исходники с xtts в пути: это не веса, и бандл из-за них не блокируется.
    """
    low = rel_path.replace("\\", "/").lower()
    base = low.rsplit("/", 1)[-1]
    if "xtts" not in low:
        return False
    if XTTS_CACHE_DIR in low:
        return True
    if any(seg.startswith("models--") and "xtts" in seg
           for seg in low.split("/")):
        return True
    return base.endswith(WEIGHT_EXTENSIONS)


def scan_bundle_for_xtts(bundle: str) -> tuple[list[str], int]:
    hits: list[str] = []
    scanned = 0
    for root, _dirs, files in os.walk(bundle):
        for name in files:
            scanned += 1
            rel = os.path.relpath(os.path.join(root, name), bundle)
            if looks_like_xtts_weights(rel):
                hits.append(rel.replace(os.sep, "/"))
    return hits, scanned


def check_no_xtts_weights(bundle: str) -> Check:
    """В Steam-бандле не должно быть весов XTTS."""
    chk = Check("no-xtts-weights", "в бандле нет XTTS-весов")
    if not bundle or not os.path.isdir(bundle):
        return chk.fail(f"бандл не найден: {bundle!r}")
    hits, scanned = scan_bundle_for_xtts(bundle)
    if hits:
        shown = ", ".join(hits[:5])
        more = f" (+{len(hits) - 5})" if len(hits) > 5 else ""
        return chk.fail(f"найдено {len(hits)} XTTS-файлов: {shown}{more}")
    return chk.pass_(f"проверено файлов: {scanned}; XTTS-весов нет")


DEFAULT_PROFILE = cprof.PRODUCTION_PROFILE if cprof else os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "commercial_release_profile.json")


def _profile_path(profile_path: str | None, unsafe_test_profile: bool) -> str:
    """Путь к профилю. Внешний профиль — только с явным тестовым флагом."""
    if profile_path:
        if not unsafe_test_profile:
            raise PermissionError(
                "--profile запрещён: коммерческий гейт использует только "
                "производственный профиль (для изолированных тестов есть "
                "--unsafe-test-profile)")
        return os.path.abspath(profile_path)
    return DEFAULT_PROFILE


def _load_profile(path: str, unsafe_test_profile: bool):
    if not unsafe_test_profile:
        ok, errors = cprof.verify_production_profile(path)
        if not ok:
            raise PermissionError(errors[0])
    return cprof.load_profile(path)


def check_commercial_profile(profile_path: str | None = None,
                             unsafe_test_profile: bool = False) -> Check:
    """Валидация и целостность машинно-читаемого профиля."""
    chk = Check("commercial-profile", "Commercial Release Profile valid")
    if cprof is None:
        return chk.fail("модуль commercial_profile недоступен")
    try:
        path = _profile_path(profile_path, unsafe_test_profile)
        profile = _load_profile(path, unsafe_test_profile)
    except Exception as exc:  # noqa: BLE001
        return chk.fail(f"cannot load profile: {exc}")
    ok, errors = cprof.validate_profile(profile)
    if not ok:
        shown = "; ".join(errors[:5])
        more = f" (+{len(errors) - 5})" if len(errors) > 5 else ""
        return chk.fail(f"{len(errors)} issue(s): {shown}{more}")
    return chk.pass_(
        f"{len(profile.get('components', []))} components, "
        f"profile={profile.get('profile')}, "
        f"sha256={cprof.profile_sha256(path)[:12]}")


def check_commercial_bundle(bundle: str,
                            profile_path: str | None = None,
                            unsafe_test_profile: bool = False) -> Check:
    """Фактический состав дистрибутива соответствует профилю."""
    chk = Check("commercial-bundle",
                "bundle matches Commercial Release Profile")
    if cprof is None:
        return chk.fail("модуль commercial_profile недоступен")
    try:
        path = _profile_path(profile_path, unsafe_test_profile)
        profile = _load_profile(path, unsafe_test_profile)
    except Exception as exc:  # noqa: BLE001
        return chk.fail(f"cannot load profile: {exc}")
    ok, errors = cprof.check_bundle(profile, bundle)
    if not ok:
        shown = "; ".join(errors[:5])
        more = f" (+{len(errors) - 5})" if len(errors) > 5 else ""
        return chk.fail(f"{len(errors)} issue(s): {shown}{more}")
    return chk.pass_(f"{bundle}: bundle matches profile")


def check_commercial_installer(installer: str, payload: str,
                               profile_path: str | None = None,
                               unsafe_test_profile: bool = False) -> Check:
    """Итоговый установщик: содержимое совпадает с проверенным payload."""
    chk = Check("commercial-installer",
                "installer content matches checked payload")
    if cprof is None:
        return chk.fail("модуль commercial_profile недоступен")
    try:
        path = _profile_path(profile_path, unsafe_test_profile)
        profile = _load_profile(path, unsafe_test_profile)
    except Exception as exc:  # noqa: BLE001
        return chk.fail(f"cannot load profile: {exc}")
    ok, errors = cprof.check_installer(profile, installer, payload)
    if not ok:
        shown = "; ".join(errors[:5])
        more = f" (+{len(errors) - 5})" if len(errors) > 5 else ""
        return chk.fail(f"{len(errors)} issue(s): {shown}{more}")
    return chk.pass_(f"{os.path.basename(installer)}: content verified")


def run(bundle: str, policy_only: bool, commercial: bool = False,
        profile_path: str | None = None,
        unsafe_test_profile: bool = False,
        extra_bundles: tuple[str, ...] = (),
        installers: tuple[str, ...] = ()) -> list[Check]:
    checks = [check_apache_default(), check_xtts_gate(),
              check_engine_editions()]
    if commercial:
        checks.append(check_commercial_profile(profile_path,
                                               unsafe_test_profile))
        if not policy_only:
            targets = [bundle, *extra_bundles]
            for target in targets:
                checks.append(check_commercial_bundle(
                    target, profile_path, unsafe_test_profile))
            for installer in installers:
                checks.append(check_commercial_installer(
                    installer, bundle, profile_path, unsafe_test_profile))
    else:
        if not policy_only:
            checks.append(check_steam_marker(bundle))
            checks.append(check_no_xtts_weights(bundle))
    return checks


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    parser = argparse.ArgumentParser(
        description="CI-гейт релизной схемы Auraloom (Steam)")
    parser.add_argument(
        "--policy-only", action="store_true",
        help="только лицензионные проверки, без осмотра бандла")
    parser.add_argument(
        "--commercial", action="store_true",
        help="проверять Commercial Release Profile вместо обычного профиля")
    parser.add_argument(
        "--bundle", action="append", dest="bundles", default=None,
        metavar="PATH",
        help="каталог или архив дистрибутива (по умолчанию "
             "../03-ТЕСТОВЫЙ-EXE/Auraloom); можно указывать несколько раз")
    parser.add_argument(
        "--installer", action="append", dest="installers", default=[],
        metavar="PATH",
        help="итоговый установщик: содержимое обязано совпасть с --bundle")
    parser.add_argument(
        "--profile", default=None,
        help="тестовый профиль (только вместе с --unsafe-test-profile)")
    parser.add_argument(
        "--unsafe-test-profile", action="store_true",
        help="изолированные тесты: разрешить внешний профиль вместо "
             "производственного (в сборке не используется)")
    parser.add_argument("--json", action="store_true",
                        help="вывести результат JSON-ом (для CI)")
    args = parser.parse_args(argv)

    if args.profile and not args.unsafe_test_profile:
        # Подмена производственного профиля — ошибка запуска, а не FAIL
        # проверки: гейт не должен даже пытаться читать чужой профиль.
        print("GATE ERROR: --profile запрещён: коммерческий гейт использует "
              "только производственный профиль", file=sys.stderr)
        return 2

    if args.bundles:
        bundle = os.path.abspath(args.bundles[0])
        extra = tuple(os.path.abspath(p) for p in args.bundles[1:])
    else:
        bundle = os.path.abspath(DEFAULT_BUNDLE)
        extra = ()
    installers = tuple(os.path.abspath(p) for p in args.installers)

    try:
        checks = run(bundle, args.policy_only,
                     commercial=args.commercial,
                     profile_path=args.profile,
                     unsafe_test_profile=args.unsafe_test_profile,
                     extra_bundles=extra,
                     installers=installers)
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"ok": False,
                              "error": f"{type(exc).__name__}: {exc}"},
                             ensure_ascii=False))
        else:
            print(f"GATE ERROR: {type(exc).__name__}: {exc}")
        return 2

    ok = all(chk.ok for chk in checks)
    if args.json:
        print(json.dumps({"ok": ok, "bundle": None if args.policy_only
                          else bundle,
                          "checks": [chk.as_dict() for chk in checks]},
                         ensure_ascii=False, indent=2))
    else:
        for chk in checks:
            mark = "PASS" if chk.ok else "FAIL"
            print(f"[{mark}] {chk.id}: {chk.title} — {chk.detail}")
        passed = sum(1 for chk in checks if chk.ok)
        print(f"GATE: {'PASS' if ok else 'FAIL'} ({passed}/{len(checks)})")
    return 0 if ok else 1


def _force_utf8_stdout() -> None:
    """Печатать в UTF-8 даже в Windows-консоли с cp1252.

    Первый запуск GitHub Actions упал на UnicodeEncodeError в этом файле:
    кириллица в заголовках проверок не кодируется в cp1252, и гейт падал
    до вердикта. `PYTHONIOENCODING` здесь не работает — его выставляет
    только `tools/run_tests.py` для дочерних тестов, а не для отдельного
    запуска гейта. Ошибки кодировки заменяются, а не скрываются.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    raise SystemExit(main())
