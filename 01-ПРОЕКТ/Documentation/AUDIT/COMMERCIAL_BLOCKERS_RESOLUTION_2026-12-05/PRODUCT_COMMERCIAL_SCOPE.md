# PRODUCT COMMERCIAL SCOPE — Auraloom (Sprint 22)

Дата: 2026-12-05. База: ветка `sprint-22-commercial-blockers-resolution-2026-12-05`, commit `b5fef5daa71588e63629b120e85309a8bbeb1d3e`.

## Функциональный состав (текущее состояние реализации)

| Функция | Статус реализации | Статус проверки | Лицензионные ограничения | Возможность включения в коммерческий выпуск | Альтернатива |
|---|---|---|---|---|---|
| Soundboard (звуковая панель) | Реализован (18 WAV-промптов) | Unit-тесты; runtime не проверялся на железе | Голосовые ресурсы UNVERIFIED (D2) | Зависит от D2 | Исключить или заменить реплики на синтез ZONOS/Qwen |
| Live Translation (RU→ES) | Реализован (ZONOS3/Qwen TTS) | Runtime-тесты PASS (AI_HANDOFF) | ZONOS3/Qwen Apache-2.0 (APPROVED) | Да | — |
| Входящий перевод (peer→RU) | Реализован (Whisper translate + en→ru fallback; прямой зависит от весов) | Runtime-тест IT→RU через EN PASS (3/3 фразы) | opus-mt-* (Apache-2.0/Helsinki-NLP) | Да (с автоскачиванием весов) | — |
| Voice Studio (клонирование голоса) | Реализован (XTTS + Qwen3-TTS) | Runtime-тесты PASS | XTTS CPML BLOCKED; Qwen3-TTS Apache-2.0 APPROVED | Qwen3-TTS: да; XTTS: нет (D1) | Клонирование через Qwen3-TTS (уже реализовано) |
| Пользовательские голосовые профили | Реализован (сохранение/загрузка) | Unit-тесты | Зависит от TTS-движка | Да (если движок APPROVED) | — |
| PTT (push-to-talk) | Реализован | Unit-тесты; аппаратно не проверялся | Нет | Да | — |
| Непрерывный перевод | Реализован | Runtime-тесты PASS | Нет | Да | — |
| Аудиомост (VB-CABLE) | Реализован (app/cable.py) | Unit-тесты; аппаратно не проверялся | VB-CABLE attribution (check_distribution PASS) | Да | — |
| VB-CABLE (маршрутизация) | Интегрирован | Unit-тесты | VB-CABLE (Freeware, attribution) | Да (с attribution) | — |
| История фраз | Реализован | Unit-тесты | Нет | Да | — |
| Диагностика и экспорт ZIP | Реализован | Unit-тесты | Нет | Да | — |
| ZONOS3-Mini (TTS) | Реализован (дефолтный движок) | Runtime-тесты PASS | MIT+Apache-2.0 (evidence собран) | Да (при оформлении evidence) | Qwen3-TTS |
| Qwen3-TTS (TTS) | Реализован | Runtime-тесты PASS | Apache-2.0 (APPROVED) | Да | — |
| MOSS-TTS-Realtime | Реализован (экспериментальный, ~11 ГБ VRAM) | Не тестировался в runtime | Apache-2.0 (remote code риск) | Зависит от D6 | Исключить из коммерческой версии |
| MOSS audio tokenizer | Реализован (часть MOSS) | Не тестировался | Apache-2.0 (remote code риск, ONNX альтернатива) | Зависит от D6 | ONNX-веса (без remote code) |
| Silero VAD (обратный канал) | Реализован | Unit-тесты; аппаратно не проверялся | MIT (APPROVED) | Да | WebRTC VAD / energy-based VAD |
| XTTS-v2 (клонирование) | Реализован (скрыт в релизе) | Runtime-тесты PASS | CPML BLOCKED | Нет (без лицензии Coqui) | Qwen3-TTS |

## Минимальный коммерческий состав (MVP)

**Включает:**
- Live Translation (RU→ES, входящий перевод)
- Voice Studio (клонирование через Qwen3-TTS)
- Пользовательские голосовые профили
- PTT, непрерывный перевод
- Аудиомост (VB-CABLE)
- История, диагностика, экспорт ZIP
- ZONOS3-Mini + Qwen3-TTS (TTS-движки)
- Silero VAD (обратный канал)

**Исключает:**
- XTTS-v2 (CPML)
- Soundboard (голосовые ресурсы UNVERIFIED)
- MOSS-TTS-Realtime (экспериментальный, remote code)
- MOSS audio tokenizer (remote code)

**Плюсы:** быстрее к Gate PASS, меньше лицензионных рисков.
**Минусы:** теряет звуковую панель, XTTS, MOSS.

## Полный коммерческий состав

**Включает всё из MVP плюс:**
- Soundboard (после подтверждения прав на голосовые ресурсы — D2)
- XTTS-v2 (после получения лицензии Coqui — D1)
- MOSS-TTS-Realtime (после оформления evidence и review remote code — D6)

**Плюсы:** полная функциональность.
**Минусы:** дольше, больше лицензионных рисков, требуется решение всех блокеров.

## Рекомендация агента

Промежуточный состав (вариант 3 из D3): MVP + Soundboard (если D2 положителен). XTTS и MOSS остаются для разработчиков/тестеров, исключены из коммерческой поставки. Это баланс между функциональностью и скоростью выхода к Gate PASS.

**Решение принимает владелец (D3).**
