# -*- mode: python ; coding: utf-8 -*-
# Steam-сборка Auraloom: тот же ONEDIR, но с маркером release-профиля.
#
#   pyinstaller --clean --noconfirm --distpath ../03-ТЕСТОВЫЙ-EXE \
#       app/auraloom_steam.spec
# затем: python tools/steam_package.py (движок рядом с exe)
#
# Маркер `steam_release.flag` включает политику: Apache-2.0 TTS по умолчанию,
# XTTS только после отдельного принятия CPML. Веса моделей в бандл не входят.

import os

os.environ["AURALOOM_RELEASE"] = "steam"

_spec = os.path.join(SPECPATH, "auraloom_qa.spec")
with open(_spec, encoding="utf-8") as _fh:
    exec(compile(_fh.read(), _spec, "exec"), globals())
