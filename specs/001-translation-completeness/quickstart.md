# Quickstart: проверить полноту перевода

Всё без микрофона и без сети, модели уже скачаны.

```bat
cd 01-ПРОЕКТ

:: пакеты движка лежат отдельно от интерпретатора
set PYTHONPATH=..\03-ТЕСТОВЫЙ-EXE\Auraloom\engine\Lib\site-packages
set ENGINE=..\03-ТЕСТОВЫЙ-EXE\Auraloom\engine\python\python.exe

:: 1. Нарезка, склейка, флаг частичности и контрольный набор (10 записей)
%ENGINE% -m unittest tests.test_translation_completeness -v
:: тест набора грузит настоящие модели; без torch/весов он пропускается

:: 2. Сквозной прогон движка из бандла на фикстуре из трёх предложений
set AURALOOM_LOG_DIR=%TEMP%
%ENGINE% -u tools\live_translate.py --reference=voices\prompts\prompt_03.wav
:: затем в stdin:
:: {"cmd":"load"}
:: {"cmd":"lang","code":"es"}
:: {"cmd":"translate","pcm":"<base64 16k PCM16 из tools\fixtures\outgoing_ru.wav>","sr":16000}
```

**До правки** (28.11): `ES: ¡Estoy bien!` — 1 предложение из 3, MT 88 мс.
**После правки** (тот же прогон): `¡Qué bien! ¡Está bien! ¡Estoy bien aquí!` — 3 из 3,
MT 119 мс, `partial=False`. Бюджет SC-003 — 238 мс.

```bat
:: 3. Полный прогон тестов, QML и гейт
%ENGINE% -m unittest discover -s tests
:: QML требует PySide6 — запускать тем Python, где он есть:
python app\qtapp\test_launch.py
python tools\ci_release_gate.py
```
