"""Auraloom Blind Listening Player - standalone research GUI.

Runs without Auraloom, without GPU, without internet and without touching the
listening pack. It imports nothing from the Auraloom product code.

Usage:
  python blind_player.py                  # open the player (default pack on B:)
  python blind_player.py --check          # validate pack, manifest and key only
  python blind_player.py --pack <dir> --results-dir <dir>

Requires Python 3.10+ and PySide6 (QtMultimedia) for the GUI; --check needs no
third-party packages.
"""

from __future__ import annotations

import argparse
import os
import sys

from blindplayer.pack import (
    DEFAULT_PACK_DIR,
    EXPECTED_MANIFEST_SHA256,
    PackError,
    load_pack,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="blind_player",
        description=(
            "Слепой плеер для A/B-прослушивания пар записей TTS "
            "(любой пакет pairs.csv + key.csv)."
        ),
    )
    parser.add_argument("--pack", help="папка пакета записей (по умолчанию B:\\...\\listening_pack)")
    parser.add_argument("--manifest", help="файл SHA-256 манифеста пакета")
    parser.add_argument("--key", help="файл ключа (читается только для проверки и в конце теста)")
    parser.add_argument("--results-dir", help="папка для результатов (по умолчанию рядом с пакетом)")
    parser.add_argument(
        "--expected-manifest-sha256",
        default=None,
        help="ожидаемая SHA-256 манифеста (по умолчанию - для текущего пакета Stage 3.1)",
    )
    parser.add_argument(
        "--check", action="store_true", help="только проверить пакет и ключ, без окна"
    )
    parser.add_argument("--seed", type=int, default=None, help="фиксированное зерно (только для тестов)")
    return parser


def _paths(args: argparse.Namespace) -> dict:
    pack_dir = args.pack or os.environ.get("AURALOOM_BLIND_PACK") or DEFAULT_PACK_DIR
    base = os.path.dirname(os.path.abspath(pack_dir))
    expected = args.expected_manifest_sha256
    if expected is None and os.path.abspath(pack_dir) == os.path.abspath(DEFAULT_PACK_DIR):
        expected = EXPECTED_MANIFEST_SHA256
    return {
        "pack_dir": pack_dir,
        "manifest": args.manifest
        or os.environ.get("AURALOOM_BLIND_MANIFEST")
        or os.path.join(base, "listening_pack_sha256.txt"),
        "key": args.key
        or os.environ.get("AURALOOM_BLIND_KEY")
        or os.path.join(base, "listening_key.csv"),
        "results_dir": args.results_dir
        or os.environ.get("AURALOOM_BLIND_RESULTS")
        or os.path.join(base, "listening_results"),
        "expected": expected,
    }


def run_check(paths: dict) -> int:
    try:
        pack = load_pack(
            paths["pack_dir"], paths["manifest"], paths["key"], paths["expected"]
        )
    except PackError as exc:
        print(f"ОШИБКА: {exc.user_message}")
        if exc.detail:
            print(f"  детали: {exc.detail}")
        return 1
    print(f"Пакет: {pack.pack_dir}")
    print(f"Пар: {len(pack.pairs)}, WAV: {len(pack.wav_paths)}")
    print(f"Манифест: OK, SHA-256 {pack.manifest_sha256}")
    print("Ключ: найден и проверен (содержимое не выводится)")
    print(f"Идентификатор пакета: {pack.pack_id}")
    try:
        import PySide6  # noqa: F401

        print(f"Интерфейс: PySide6 доступен ({__import__('PySide6').__version__})")
    except ImportError:
        print("Интерфейс: PySide6 НЕ установлен (нужен для окна: pip install PySide6)")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = _paths(args)
    if args.check:
        return run_check(paths)

    try:
        import PySide6  # noqa: F401
    except ImportError:
        print("Для окна нужен PySide6. Установите его командой: pip install PySide6")
        return 2

    from blindplayer.ui import MainWindow, PlayerOptions, create_application

    app = create_application(sys.argv[:1])
    options = PlayerOptions(
        pack_dir=paths["pack_dir"],
        manifest=paths["manifest"],
        key=paths["key"],
        results_dir=paths["results_dir"],
        expected_manifest_sha256=paths["expected"],
        seed=args.seed,
    )
    window = MainWindow(options)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
