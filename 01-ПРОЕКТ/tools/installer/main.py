"""Auraloom Setup — точка входа.

Без аргументов открывается графический мастер. С `--silent` (и другими
флагами) работает тихий режим для тестов и автоматизации.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import cli  # noqa: E402
import payload  # noqa: E402


def gui(args) -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    import theme
    from wizard import Wizard

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Auraloom Setup")
    app.setWindowIcon(app.style().standardIcon(
        app.style().StandardPixmap.SP_ComputerIcon))
    theme.apply(app)
    try:
        folder = cli.package_dir(args)
    except payload.PayloadError as exc:
        QMessageBox.critical(None, "Комплект неполный", str(exc))
        return 2
    try:
        wizard = Wizard(folder)
    except payload.PayloadError as exc:
        QMessageBox.critical(None, "Пакет повреждён", str(exc))
        return 2
    wizard.show()
    # запуск после установки — по явному выбору на странице «Готово»
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = cli.build_parser()
    args = parser.parse_args(argv)
    if args.silent or args.uninstall or args.check:
        return cli.run(args)
    return gui(args)


if __name__ == "__main__":
    raise SystemExit(main())
