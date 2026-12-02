# Лицензии программных зависимостей

Аудит: 2026-12-01. Источник данных — метаданные самих пакетов
(`*.dist-info/METADATA`), а не сторонние списки. Машиночитаемая версия —
`LICENSE_MATRIX.csv` / `SBOM.spdx.json`; там же точные версии.

В Auraloom две разные среды, и путать их нельзя:

| Среда | Что это | Куда попадает |
|---|---|---|
| **Бандл приложения** | `app.zip` / ONEDIR рядом с `Auraloom.exe` (~307 МБ) | распространяется как есть |
| **Движок** | `engine/` — Python 3.12 + 142 пакета, `engine.zip` (5,47 ГБ) | распространяется вместе с продуктом, ставится один раз |

Обе среды уезжают к пользователю, поэтому лицензия любого пакета в любой из
них — это лицензия поставки.

---

## Бандл приложения

| Пакет | Версия | Лицензия | Статус | Обязательства |
|---|---|---|---|---|
| Python | 3.14 | PSF-2.0 | `VERIFIED` | уведомление PSF |
| PySide6 / PySide6-Essentials / PySide6-Addons | 6.12.0 | `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` | `COMPLIANT AFTER FIXES` | см. `DISTRIBUTION_COMPLIANCE.md`: LGPLv3, заменяемость библиотек, исходники Qt, уведомления |
| shiboken6 | 6.12.0 | то же (LGPLv3/GPL) | `VERIFIED_WITH_OBLIGATIONS` | входит в комплект Qt |
| PyInstaller (bootloader) | 6.22.3 | GPLv2-or-later **со специальным исключением** для сборки проприетарных приложений | `VERIFIED_WITH_OBLIGATIONS` | исключение распространяется на bootloader в составе EXE; текст исключения приложить к уведомлениям |
| PyAudioWPatch | 0.2.12.9 | Apache-2.0 | `VERIFIED` | уведомление + copyright |
| numpy | 2.5.x | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | `VERIFIED` | уведомления всех частей |
| soundfile | 0.14.0 | BSD-3-Clause | `VERIFIED` | уведомление; внутри — libsndfile (**LGPL-2.1+**) |
| sounddevice | 0.5.6 | MIT | `VERIFIED` | уведомление; PortAudio (MIT) внутри |
| Pillow | 12.3.0 | MIT-CMU | `VERIFIED` | уведомление (используется в `tools/gen_icons.py`) |
| Tcl/Tk (`tkinter`) | из Python | Tcl/Tk license (BSD-подобная) | `VERIFIED` | уведомление; Tk-интерфейс остаётся запасным |

Отдельно про Qt: пакет PySide6 в метаданных заявляет LGPLv3/GPL, но **у
каждого модуля Qt своя лицензия**. GPLv3-only модули (Charts,
DataVisualization, Graphs, VirtualKeyboard, Quick 3D, Quick Timeline) в
поставку не входят — их вырезает `tools/qt_modules.py`. Это не косметика:
их наличие означало бы, что Auraloom обязан выйти под GPLv3.

---

## Движок (142 пакета)

Полный список с версиями — `LICENSE_MATRIX.csv`. Здесь — то, что требует
решения.

### Блокер

| Пакет | Версия | Лицензия | Почему блокер |
|---|---|---|---|
| `piper_tts` | 1.8.0 | **GPL-3.0-or-later** | PyPI-пакет `piper-tts` теперь ставит `piper1-gpl` (подтверждено: GitHub `OHF-Voice/piper1-gpl` → `GPL-3.0`). Пакет лежал внутри `engine.zip`, то есть распространялся с платным продуктом. Приложение его не импортирует. |

Исправление: `tools/setup_env.ps1` больше не ставит `piper-tts`;
`tools/check_engine_licenses.py --engine <движок>` валит проверку, если
сильный копилефт появится снова. Из уже собранного движка пакет нужно
удалить перед следующей упаковкой:

```
<engine>\python.exe -m pip uninstall -y piper-tts
```

### Обязательства (допустимо, но требует уведомлений)

| Пакет | Лицензия | Что требуется |
|---|---|---|
| `coqui_tts` 0.28.0 | MPL-2.0 | уведомление; исходники самого пакета (в т.ч. изменённых файлов) должны быть доступны |
| `lameenc` 1.9.0 | LGPL-3.0-or-later | уведомление, возможность замены библиотеки |
| `soxr` 1.1.0 | LGPL-2.1-or-later | то же |
| `num2words` 0.5.14 | LGPL | то же |
| `certifi`, `orjson`, `tqdm` | MPL-2.0 (у orjson и tqdm — в комбинации) | уведомление |

Для Python-пакетов под LGPL требование «возможность замены» выполняется
естественно: пакет лежит отдельными файлами в `site-packages` и может быть
заменён пользователем.

### Проверить (нельзя считать разрешённым)

| Пакет | Метаданные | Проверено по файлу лицензии |
|---|---|---|
| `matplotlib` 3.11.2 | текст «License agreement for matplotlib versions 1.3.0 and later» | **PSF-2.0** (лицензия matplotlib) — `VERIFIED` |
| `cycler` 0.12.1 | в поле License — строка copyright | **BSD-3-Clause** — `VERIFIED` |
| `kiwisolver` 1.5.1 | в поле License — разделитель `====` | **BSD-3-Clause** — `VERIFIED` |
| `torchcodec` 0.17.0 | `License-File: LICENSE`, текст не в поле License | **BSD-3-Clause** (Copyright 2024 Meta) — `VERIFIED` |

Все четыре — транзитивные зависимости (matplotlib/cycler/kiwisolver тянутся
`librosa`/`speechbrain`, torchcodec — `torchaudio`). Лицензии подтверждены
2026-12-02 по файлам `LICENSE` внутри пакетов и добавлены в уведомления;
отдельного разрешения они не требуют. `tools/legal_report.py` содержит
`LICENSE_OVERRIDES`, потому что в METADATA вместо SPDX-идентификатора лежит
проза.

### Ключевые разрешительные лицензии (без условий, кроме уведомлений)

`torch` 2.11.0+cu128 (BSD-3-Clause), `torchaudio` (BSD), `transformers` 4.57.3
(Apache-2.0), `huggingface_hub` 0.36.2 (Apache-2.0), `tokenizers`
(Apache-2.0), `safetensors` (Apache-2.0), `faster_whisper` 1.2.1 (MIT),
`ctranslate2` 4.8.5 (MIT), `qwen_tts` 0.1.1 (Apache-2.0), `speechbrain` 1.1.2
(Apache-2.0), `librosa` (ISC), `scipy` (BSD-3-Clause), `numba`/`llvmlite`
(BSD), `onnxruntime` 1.31.1 (MIT), `pandas` (BSD-3-Clause),
`zyphra_textnorm` (MIT AND Apache-2.0 AND Unicode-3.0).

**CUDA runtime.** Пакеты `torch+cu128` несут CUDA-библиотеки NVIDIA. Они
распространяются по NVIDIA CUDA Toolkit EULA / cuDNN SLA: бесплатны для
использования и распространения в составе приложения, но требуют
соблюдения условий NVIDIA (в частности, запрета на реверс-инжиниринг
библиотек и упоминания товарных знаков). Текст лицензии нужно включить в
уведомления, а атрибуцию — в «О программе».

---

## Что это значит для поставки

1. Один пакет (`piper_tts`) делает текущий движок нераспространяемым —
   это блокер P0.
2. После его удаления сильного копилефта в движке нет: остаются LGPL/MPL,
   которые укладываются в уведомления.
3. Четыре пакета с нечитаемой лицензией нужно либо подтвердить, либо
   выкинуть; выкинуть дешевле.
4. Бандл приложения проходит по LGPLv3 при выполнении требований из
   `DISTRIBUTION_COMPLIANCE.md`.
