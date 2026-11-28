# Quickstart: проверить полноту перевода

Всё без микрофона и без сети, модели уже скачаны.

```bat
cd 01-ПРОЕКТ

:: 1. Нарезка и юнит-тесты фичи
python -m unittest tests.test_translation_completeness -v

:: 2. Сквозной прогон движка из бандла на фикстуре из трёх предложений
set AURALOOM_LOG_DIR=%TEMP%
..\03-ТЕСТОВЫЙ-EXE\Auraloom\engine\python\python.exe -u tools\live_translate.py ^
    --reference=voices\prompts\prompt_03.wav
:: затем в stdin:
:: {"cmd":"load"}
:: {"cmd":"translate","pcm":"<base64 16k PCM16 из tools\fixtures\outgoing_ru.wav>","sr":16000}
```

**Ожидание до правки**: `ES: ¡Estoy bien!` (1 предложение), MT ~66 мс.
**Ожидание после**: три переведённых предложения, MT не более ~216 мс.

```bat
:: 3. Полный прогон тестов и гейт
python -m unittest discover -s tests
python tools\ci_release_gate.py
```
