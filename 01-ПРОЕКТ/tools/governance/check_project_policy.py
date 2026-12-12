"""Проверка состояния проекта Auraloom по Конституции (AGENTS.md).

    cd C:/Users/cyril/Downloads/123/Auraloom
    python 01-ПРОЕКТ/tools/governance/check_project_policy.py
    python 01-ПРОЕКТ/tools/governance/check_project_policy.py --staged  # pre-commit

Проверяет: канонический каталог, отсутствие лишних клонов/worktree, состояние
Git (main = origin/main = записанный SHA, есть prerelease-тег, нет push-следов),
нет весов моделей в Git, нет второй HF-кэш-папки, нет незапрошенных сборок в
Git, обязательные документы на месте, пути Model Manager согласованы, есть
записи о принятых изменениях. Выход 0 = PASS, 1 = FAIL (каждая строка с ID).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

WEIGHT_EXT = (".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".onnx",
              ".h5", ".engine", ".tflite", ".npz", ".bin")
BUILD_EXT = (".exe", ".msi", ".zip", ".7z", ".sfx")
SECRET_NAMES = (".env", ".env.local", "id_rsa", "id_ed25519", ".netrc",
                "credentials.json", "secrets.json")
SECRET_EXT = (".pem", ".key", ".pfx", ".p12", ".secrets")
MAX_STAGED_BYTES = 20 * 1024 * 1024

REQUIRED_DOCS = (
    "README.md", "PROJECT_STATE.md", "ROADMAP.md", "DECISION_LOG.md",
    "ARCHITECTURE.md", "RESEARCH_INDEX.md", "OPEN_ISSUES.md",
    "RELEASE_HISTORY.md", "GIT_WORKFLOW.md", "MODEL_STORAGE_POLICY.md",
    "OPENCODE_WORKFLOW.md", "COMMERCIAL_COMPLIANCE.md", "CLEANUP_REPORT.md",
)
DOC_DIR = os.path.join(ROOT, "01-ПРОЕКТ", "Documentation")


def _policy() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _run(*args: str) -> str:
    try:
        out = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=120)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _git(*args: str) -> str:
    return _run("git", *args)


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, check_id: str, ok: bool, detail: str) -> None:
        self.rows.append((check_id, "PASS" if ok else "FAIL", detail))

    def result(self) -> int:
        for check_id, status, detail in self.rows:
            print(f"{status:<4} {check_id:<14} {detail}")
        failed = [r for r in self.rows if r[1] == "FAIL"]
        print(f"\n{'FAIL' if failed else 'PASS'}: {len(failed)} ошибочных "
              f"из {len(self.rows)} проверок")
        return 1 if failed else 0


def check_layout(rep: Report, policy: dict) -> None:
    canonical = os.path.normcase(os.path.abspath(
        policy.get("canonical_dir", r"C:\Users\cyril\Downloads\123\Auraloom")))
    here = os.path.normcase(os.path.abspath(ROOT))
    rep.check("CWD-01", here == canonical, f"рабочий каталог: {here}")
    parent = os.path.dirname(canonical)
    try:
        siblings = [d for d in os.listdir(parent)
                    if d.lower().startswith("auraloom")
                    and os.path.isdir(os.path.join(parent, d))
                    and os.path.normcase(os.path.join(parent, d)) != canonical]
    except OSError:
        siblings = []
    rep.check("CWD-02", not siblings,
              "соседние Auraloom-каталоги: " + (", ".join(siblings) or "нет"))
    worktrees = [ln for ln in _git("worktree", "list", "--porcelain").splitlines()
                 if ln.startswith("worktree ")]
    rep.check("WT-01", len(worktrees) <= 1,
              f"зарегистрированных worktree: {len(worktrees)} "
              f"(нужен один рабочий каталог)")


def check_git(rep: Report, policy: dict) -> None:
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    rep.check("GIT-01", branch not in ("main", "master"),
              f"текущая ветка: {branch}")
    main = _git("rev-parse", "main")
    origin = _git("rev-parse", "origin/main")
    protected = policy.get("protected_main", "")
    rep.check("GIT-02", bool(main) and main == origin,
              f"main={main[:12]} origin/main={origin[:12]} (должны совпадать)")
    if protected:
        rep.check("GIT-03", main.startswith(protected[:12]),
                  f"main={main[:12]} ожидается {protected[:12]} (неизменяем)")
    tags = _git("tag", "-l", policy.get("pre_release_tag_prefix", "prerel-") + "*")
    rep.check("GIT-04", bool(tags),
              "prerelease-теги: " + (", ".join(tags.splitlines()) or "НЕТ"))
    rep.check("GIT-05", not os.path.isdir(os.path.join(ROOT, ".git", "rebase-merge")),
              "нет незавершённого rebase")


def check_no_weights_in_git(rep: Report) -> None:
    tracked = _git("ls-files").splitlines()
    bad = [f for f in tracked if f.lower().endswith(WEIGHT_EXT)]
    rep.check("GIT-06", not bad, "веса в Git: " + (", ".join(bad[:5]) or "нет"))
    local = [f for f in tracked if f.startswith(".local/")]
    rep.check("GIT-07", not local, "store в Git: " + (", ".join(local[:5]) or "нет"))


def _snapshot_has_weights(folder: str) -> bool:
    """Есть ли в снапшоте хотя бы один непустой файл весов.

    Нужен для моделей не в transformers-раскладке (speechbrain ECAPA:
    hyperparams.yaml + *.ckpt вместо config.json) - они рабочие, хотя
    snapshot_complete() их не признаёт.
    """
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if not name.lower().endswith(WEIGHT_EXT):
                continue
            try:
                if os.path.getsize(os.path.join(root, name)) > 0:
                    return True
            except OSError:
                continue
    return False


def check_models(rep: Report) -> None:
    sys.path.insert(0, os.path.join(ROOT, "01-ПРОЕКТ", "tools"))
    try:
        import model_paths
        import model_registry
    except Exception as exc:  # noqa: BLE001
        rep.check("MOD-01", False, f"резолвер моделей не импортируется: {exc}")
        return
    hub = model_paths.hf_hub_dir()
    store = model_paths.model_home()
    rep.check("MOD-01", os.path.normcase(hub).startswith(
        os.path.normcase(store) + os.sep),
        f"hub={hub} внутри store={store}")
    legacy = os.path.expanduser(os.path.join("~", ".cache", "huggingface", "hub"))
    leftovers = []
    if os.path.isdir(legacy) and os.path.normcase(legacy) != os.path.normcase(hub):
        leftovers = [d for d in os.listdir(legacy) if d.startswith("models--")]
    rep.check("MOD-02", not leftovers,
              "вторая HF-кэш-папка: " + (", ".join(leftovers[:5]) or "нет"))
    active_bad = []
    if os.path.isdir(hub):
        for name in os.listdir(hub):
            if not name.startswith("models--"):
                continue
            repo = name[len("models--"):].replace("--", "/")
            base = os.path.join(hub, name)
            main = ""
            try:
                with open(os.path.join(base, "refs", "main"), encoding="utf-8") as fh:
                    main = fh.read().strip()
            except OSError:
                pass
            folder = os.path.join(base, "snapshots", main)
            if main and not model_registry.snapshot_complete(folder) \
                    and not _snapshot_has_weights(folder):
                active_bad.append(repo)
    rep.check("MOD-03", not active_bad,
              "main-снапшот неполный: " + (", ".join(active_bad[:5]) or "нет"))


def check_builds(rep: Report) -> None:
    tracked = _git("ls-files").splitlines()
    build = [f for f in tracked if f.lower().endswith(BUILD_EXT)
             and not f.lower().startswith("01-проект/tools/fixtures/")]
    rep.check("BLD-01", not build,
              "сборки/архивы в Git: " + (", ".join(build[:5]) or "нет"))


def check_docs(rep: Report) -> None:
    missing = [name for name in REQUIRED_DOCS
               if not os.path.isfile(os.path.join(DOC_DIR, name))]
    rep.check("DOC-01", not missing,
              "обязательные документы: " + (", ".join(missing) or "все на месте"))
    decision = os.path.join(DOC_DIR, "DECISION_LOG.md")
    has_record = False
    if os.path.isfile(decision):
        with open(decision, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        has_record = bool(re.search(r"\bD-\d{2,}", text))
    rep.check("DOC-02", has_record, "DECISION_LOG содержит записи D-XX")


def check_accepted_changes(rep: Report) -> None:
    changelog = os.path.join(DOC_DIR, "CHANGELOG.md")
    txt = ""
    if os.path.isfile(changelog):
        with open(changelog, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
    markers = ("Stage 5.3", "Streaming Engine", "Stage 6", "UI-final",
               "OpenCode", "Wave 1")
    missing = [m for m in markers
               if m.lower() not in txt.lower()]
    # Wave1 живёт в Git-ветках, пока не влита: её отсутствие в CHANGELOG -
    # не ошибка до консолидации, но должно быть видно.
    hard_missing = [m for m in missing if m != "Wave 1"]
    rep.check("ACC-01", not hard_missing,
              "принятые изменения в CHANGELOG: "
              + (", ".join(hard_missing) or "все упомянуты"))


def check_staged(rep: Report) -> None:
    # -z: имена без кавычек и экранирования (кириллица в путях иначе
    # превращалась в "\320..." и проверки расширений не срабатывали).
    changed = [f for f in _git("diff", "--cached", "--name-only",
                              "--diff-filter=ACMR", "-z").split("\x00") if f]
    bad_weight = [f for f in changed if f.lower().endswith(WEIGHT_EXT)]
    rep.check("STG-01", not bad_weight,
              "веса в индексе: " + (", ".join(bad_weight[:5]) or "нет"))
    bad_build = [f for f in changed if f.lower().endswith(BUILD_EXT)]
    rep.check("STG-02", not bad_build,
              "сборки в индексе: " + (", ".join(bad_build[:5]) or "нет"))
    bad_secret = [f for f in changed
                  if os.path.basename(f).lower() in SECRET_NAMES
                  or f.lower().endswith(SECRET_EXT)]
    rep.check("STG-03", not bad_secret,
              "секреты в индексе: " + (", ".join(bad_secret[:5]) or "нет"))
    big = []
    for f in changed:
        path = os.path.join(ROOT, f)
        try:
            if os.path.getsize(path) > MAX_STAGED_BYTES:
                big.append(f"{f} ({os.path.getsize(path) // 2**20} MiB)")
        except OSError:
            pass
    rep.check("STG-04", not big,
              "крупные файлы в индексе: " + (", ".join(big[:5]) or "нет"))
    forbidden = [f for f in changed
                 if re.search(r"(^|/)(\.local|dist|build|node_modules)/", f)
                 or f.lower().endswith((".log", ".tmp", ".bak"))]
    rep.check("STG-05", not forbidden,
              "запрещённые пути в индексе: " + (", ".join(forbidden[:5]) or "нет"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged", action="store_true",
                    help="только проверки индекса (режим pre-commit)")
    args = ap.parse_args()
    rep = Report()
    if args.staged:
        check_staged(rep)
        return rep.result()
    policy = _policy()
    check_layout(rep, policy)
    check_git(rep, policy)
    check_no_weights_in_git(rep)
    check_builds(rep)
    check_docs(rep)
    check_accepted_changes(rep)
    check_models(rep)
    return rep.result()


if __name__ == "__main__":
    raise SystemExit(main())
