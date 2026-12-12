# Auraloom TTS Research 2026-12-08

Отдельная папка исследования TTS. Существующие отчёты и материалы Auraloom не
перезаписывались; репозиторий (`C:\Users\cyril\Downloads\123\redz_mx_soundboard`)
не изменялся — ни `main`, ни дефолтный движок.

## Документы

| Файл | Что внутри |
|---|---|
| `TTS_PREVIOUS_RESEARCH_AUDIT.md` | **Этап 1.** Что уже было измерено, где лежит, что не проверено и какие цифры недостоверны |
| `TTS_BENCHMARK_REPORT.md` | **Этапы 3, 4, 6.** Условия, методика, таблицы TTFA/полная фраза/RTF/VRAM/RAM, объективное качество |
| `TTS_LICENSE_AUDIT.md` | **Этап 5.** Лицензии кода, весов и компонентов, статусы PASS/CONDITIONAL/UNVERIFIED |
| `TTS_MODEL_COMPARISON.csv` | Сводная таблица (разделитель `;`, UTF-8 BOM — открывается в Excel) |
| `TTS_RECOMMENDATION.md` | **Этап 6.** Ответы на 8 вопросов и рекомендация с гейтом |

## Данные

```
results/
  zonos3-mini_ref10.json      Zonos, полный протокол (18 фраз × 5 замеров)
  zonos3-mini.json            Zonos на полном 30-секундном референсе (первый прогон)
  qwen3-tts-0.6b.json         Qwen 0.6B, полный протокол
  qwen3-tts-1.7b.json         Qwen 1.7B, 6 фраз × 2 замера
  cosyvoice3.json             CosyVoice 3, полный протокол
  chatterbox.json             Chatterbox Multilingual V3, полный протокол
  quality_*.json              WER/CER + ECAPA по каждому файлу
  mem_*.json                  пики VRAM/RAM
audio/
  ref/ref10.wav, ref10.txt    единый референсный клип 10 с и его транскрипт
  <model>/*.wav               18 файлов на модель (24 кГц mono) — для прослушивания
scripts/                      харнессы (см. «Воспроизведение» в отчёте)
logs/                         логи прогонов, установок и загрузок
models/                       веса (CosyVoice 3, Chatterbox; HF_HOME для новых)
env/                          изолированные venv (cosyvoice, chatterbox, tools)
src/CosyVoice/                официальный репозиторий CosyVoice @ 074ca6dc
```

## Окружения

| venv | Python | torch | Назначение |
|---|---|---|---|
| `env/cosyvoice` | 3.10.22 (uv) | 2.7.0+cu128 | CosyVoice 3 |
| `env/chatterbox` | 3.12 | 2.7.0+cu128 | Chatterbox Multilingual |
| движок Auraloom | 3.12.9 | 2.11.0+cu128 | Zonos, Qwen, оценка качества |

## Что осталось непроверенным

- Прослушивание аудио человеком (субъективное качество, металличность, швы).
- Qwen 25 Гц вариант: весов на машине нет.
- Сквозной путь с микрофоном и игрой на GPU.
- Длинный soak на утечки RSS.
