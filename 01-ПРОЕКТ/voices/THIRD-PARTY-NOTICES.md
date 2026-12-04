# Third-party notices — Auraloom

Обновлено 2026-11-24. Piper из продукта удалён; его код, веса и espeak-данные
больше не входят ни в приложение, ни в Engine, ни в установщик.

## ZONOS3-Mini (движок по умолчанию)

- Веса: <https://huggingface.co/Zyphra/ZONOS3-Mini-hf> — Apache License 2.0.
- Рантайм: MIT. Веса можно распространять; в установщик они не входят и
  скачиваются из официального репозитория.
- Дефолт стандартной и Steam-сборки: не требует принятия дополнительной
  лицензии.

## XTTS-v2 (опциональный движок, CPML)

- Код: Coqui TTS, Mozilla Public License 2.0 —
  <https://github.com/coqui-ai/TTS>
- Веса: Coqui Public Model License (CPML) —
  <https://coqui.ai/cpml>
- Ограничение: **некоммерческое использование**; веса не распространяются
  вместе с Auraloom, скачиваются пользователем из официального источника
  (`tts-hub/XTTS-v2` на HuggingFace).
- Включение требует отдельного принятия CPML в приложении; без него
  XTTS не выбирается, не скачивается и не загружается.
- Коммерческое использование требует отдельной лицензии у Coqui.

## Qwen3-TTS 0.6B / 1.7B (альтернативные движки)

- Код: <https://github.com/QwenLM/Qwen3-TTS> — Apache License 2.0.
- Веса: <https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base> и
  <https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base> — Apache License 2.0
  (проверено в карточках моделей 2026-11-24).
- Токенизатор: <https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz> —
  Apache License 2.0.
- Apache-2.0 разрешает коммерческое использование и распространение весов
  при сохранении уведомлений и текста лицензии. В бета-установщик веса
  всё равно не включены: 6,7 ГБ и необходимость контролировать версию;
  приложение качает их из официального репозитория с проверкой целостности
  HuggingFace.

Краткий текст Apache-2.0: <https://www.apache.org/licenses/LICENSE-2.0>

## Готовые образцы интонации `voices/prompts/*.wav`

Это **исторические** файлы: они были озвучены заранее голосом
`es_MX-claude-high` (Piper использовался как инструмент синтеза, его
рантайм — MIT, но эта лицензия относится к инструменту, а не к голосу и не
к готовым WAV). Сейчас они используются только как примеры произношения
подсказок и не требуют установленного Piper.

**Статус лицензии: `UNVERIFIED` (пересмотрено 2026-12-02).** MODEL_CARD
голоса называет Apache-2.0 только для датасета `HirCoir/Piper-TTS-Spanish`;
про сами веса там ничего нет, отдельного LICENSE нет ни у голоса, ни у
репозитория `rhasspy/piper-voices`. Поэтому файлы **нельзя** описывать как
распространяемые по Apache-2.0. Веса модели в поставку не входят.
Разбор и источники — `../Documentation/LEGAL/MODEL_LICENSES.md`.

**Распространение:** все 18 файлов входят в коммерческий ONEDIR-комплект
(проверено по факту 2026-12-02), поэтому коммерческое распространение этого
комплекта не подтверждено до получения разрешения правообладателя либо
исключения/замены WAV.

Пересборка больше не поддерживается: `tools/build_prompt_audio.py` удалён
вместе с Piper. Существующие файлы не удалены, чтобы не менять поведение
Voice Studio и не ломать пользовательские профили.

## Whisper (faster-whisper / CTranslate2)

- Код: MIT. Веса `Systran/faster-whisper-large-v3-turbo` — MIT.
- <https://github.com/SYSTRAN/faster-whisper>

## OPUS-MT

- `Helsinki-NLP/opus-mt-*` — CC-BY-4.0 (модели), код Marian — MIT.
- <https://huggingface.co/Helsinki-NLP>

## Прочие библиотеки

PySide6/Qt (LGPL-3.0), PyTorch (BSD-3-Clause), NumPy (BSD-3-Clause),
sounddevice (MIT), huggingface_hub (Apache-2.0). Полный перечень
зависимостей Engine — `pip freeze` в `%LOCALAPPDATA%\Auraloom\engine`.

## MOSS-TTS-Realtime runtime

- Код рантайма: GitHub `OpenMOSS/MOSS-TTS` — Apache License 2.0.
- Рантайм устанавливается отдельно (`AURALOOM_MOSS_TTS_DIR`) и в
  коммерческий комплект не входит; лицензия подтверждена 2026-12-01.
- Кодек: `OpenMOSS-Team/MOSS-Audio-Tokenizer` — Apache License 2.0.

## VB-CABLE (сторонний аудиодрайвер)

- VB-Audio Virtual Cable / Hi-Fi Cable — donationware, распространяется
  установщиком Auraloom только в объектном виде и с атрибуцией
  VB-Audio (см. `Documentation/LEGAL/DISTRIBUTION_COMPLIANCE.md`).
- Не является частью приложения в смысле исходного кода; устанавливается
  только по согласию пользователя.
