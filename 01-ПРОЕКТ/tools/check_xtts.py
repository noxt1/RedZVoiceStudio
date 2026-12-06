"""Проверка: видит ли движок модель XTTS-v2."""

from __future__ import annotations

import glob
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

hf = os.path.expanduser(r"~\.cache\huggingface\hub")
base = os.path.join(hf, "models--tts-hub--XTTS-v2")
# Сначала ревизия refs/main, затем остальные; неполный снапшот (без
# config.json) моделью не считается — именно он валил загрузку.
order = []
try:
    with open(os.path.join(base, "refs", "main"), encoding="utf-8") as fh:
        main = fh.read().strip()
    if main:
        order.append(main)
except OSError:
    pass
snaps = [p for p in glob.glob(os.path.join(base, "snapshots", "*"))
         if os.path.isdir(p)]
order.extend(os.path.basename(p) for p in
             sorted(snaps, key=os.path.getmtime, reverse=True)
             if os.path.basename(p) not in order)
snaps = [os.path.join(base, "snapshots", rev) for rev in order]
print("snapshot-папок:", len(snaps))

ready = [p for p in snaps if os.path.exists(os.path.join(p, "config.json"))]
if not ready:
    print("МОДЕЛЬ НЕ НАЙДЕНА (нет снапшота с config.json)")
    raise SystemExit(1)

snap = ready[0]
print("путь:", snap)
print()

need = ["config.json", "vocab.json", "model.pth", "dvae.pth",
        "mel_stats.pth", "speakers_xtts.pth"]
ok = True
for fn in need:
    p = os.path.join(snap, fn)
    if os.path.exists(p):
        # разрешаем симлинк
        real = os.path.realpath(p)
        size = os.path.getsize(real)
        flag = "OK " if size > 1000 else "ПУСТО"
        print(f"{flag} {fn:<22} {size / 1024 / 1024:>8.1f} МБ")
        if size <= 1000:
            ok = False
    else:
        print(f"НЕТ {fn}")
        ok = False

print()
if ok:
    print("модель на месте, движок должен её увидеть")
    raise SystemExit(0)
print("модель неполная")
raise SystemExit(1)