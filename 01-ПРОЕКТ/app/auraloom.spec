# -*- mode: python ; coding: utf-8 -*-
# Стандартная ONEDIR-сборка Auraloom.
#
#   pyinstaller --clean --noconfirm app/auraloom.spec
#
# Раньше это был отдельный spec с собственным списком datas/hiddenimports:
# он не собирался (`ModuleNotFoundError: takes_model`, не хватало pathex
# app/qtapp), не включал release_policy/pyaudiowpatch и расходился с
# auraloom_qa.spec по составу поставки. Два источника правды о сборке —
# это гарантированное расхождение, поэтому спецификация одна: этот файл
# выполняет auraloom_qa.spec. Профиль Steam по-прежнему задаётся
# auraloom_steam.spec (маркер steam_release.flag).
#
# Формат остаётся ONEDIR: LGPLv3 у Qt требует заменяемых DLL, --onefile
# запрещён (AGENTS.md, раздел «Границы»).

import os

_spec = os.path.join(SPECPATH, "auraloom_qa.spec")
with open(_spec, encoding="utf-8") as _fh:
    exec(compile(_fh.read(), _spec, "exec"), globals())
