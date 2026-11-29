# Auraloom — корень проекта

Здесь четыре папки. Всё, что нужно для работы, лежит в первой; в остальных —
только готовые артефакты, которые не правятся руками.

| Папка | Что внутри | Правится руками? |
|---|---|---|
| `01-ПРОЕКТ/` | Рабочий проект: весь код, тесты, документация, лицензии, ресурсы RedM | **да, здесь вся работа** |
| `02-АРХИВ/` | Устаревшее и неиспользуемое, но сохранённое (старые прототипы, исследования, старые QA-сборки, драйвер VB-Cable) | нет |
| `03-ТЕСТОВЫЙ-EXE/` | `Auraloom.exe`, который запускается для ручных тестов, вместе с папкой `engine/` — готовый рабочий комплект | нет, только запускать |
| `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/` | Готовые установщики и архивы, которые отдаются тестерам | нет |

## 01-ПРОЕКТ — что где

```
01-ПРОЕКТ/
  app/              приложение: PySide6-интерфейс, мастер, движок-клиент, пути
    qtapp/          QML и контроллер UI (live_engine.py — состояние перевода)
    auraloom_steam.spec   сборка Steam-бандла (ONEDIR)
    voice_studio.py       точка входа
  tools/            движок перевода, CLI, упаковка и гейт релиза
    live_translate.py     ASR → перевод → TTS, IPC с интерфейсом
    steam_package.py      кладёт движок рядом с Auraloom.exe и проверяет его
    ci_release_gate.py    лицензионный гейт бандла
  tests/            unittest-тесты (python -m unittest discover -s tests)
  Documentation/    CHANGELOG, AI_HANDOFF, ROADMAP, BETA_INSTALLER, QA_TEST_BUILD
  beta_installer/   установщик для бета-тестеров
  voices/ player/ html/ sounds/  ресурсы RedM-ресурса и озвучки
  lines.json glossary.json client.lua config.lua fxmanifest.lua server.lua keybinds.lua
                    сам RedM-ресурс: без них сборка не соберётся
```

## Как собрать тестовый EXE

```bat
cd 01-ПРОЕКТ
python -m PyInstaller --clean --noconfirm --distpath ..\03-ТЕСТОВЫЙ-EXE app\auraloom_steam.spec
python tools\steam_package.py            :: движок рядом с exe (нужен после каждой сборки)
python tools\steam_package.py --verify   :: проверить: import torch + CUDA
```

PyInstaller при `--noconfirm` удаляет папку `03-ТЕСТОВЫЙ-EXE\Auraloom` целиком,
поэтому упаковку движка повторяют после каждой сборки.

## Как проверить сборку

```bat
cd 01-ПРОЕКТ
python tools\ci_release_gate.py --bundle ..\03-ТЕСТОВЫЙ-EXE\Auraloom
python -m unittest tests.test_release_gate tests.test_tts_backends -v
```

## Что в 02-АРХИВ

`prototypes/` (UI-прототип), `research/` (замеры моделей), `ManualQA` (старая
ручная сборка), `старое/_archive` (диагностика и старые зависимости),
`старое/vb-cable-driver` (скачанный драйвер — приложение качает его само).
Удалять безопасно: на сборку и запуск ничего из этого не влияет.
