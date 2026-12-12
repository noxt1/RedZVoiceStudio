# Auraloom Deep Audit — Licenses and Commercial Distribution

## Итог

Коммерческое распространение текущей сборки **не подтверждено** из-за двух блокеров: XTTS-v2 (CPML) и непроверенные голосовые подсказки. Apache-стек допустим с уведомлениями.

## Матрица рисков

| Компонент | Версия | Лицензия | Коммерческое использование | Распространение в Auraloom | Статус |
|---|---|---|---|---|---|
| Whisper CT2 | MIT | разрешено | разрешено | PASS |
| OPUS-MT 49 моделей | Apache-2.0 | разрешено | разрешено с уведомлениями | PASS |
| OPUS-MT 3 модели | CC-BY-4.0 | разрешено | разрешено с атрибуцией | CONDITIONAL |
| ZONOS3-Mini | Apache-2.0 | разрешено | разрешено | PASS |
| Qwen3-TTS | Apache-2.0 | разрешено | разрешено | PASS |
| MOSS-TTS | Apache-2.0 | разрешено | разрешено | PASS |
| XTTS-v2 | CPML | запрещено | запрещено | BLOCKER |
| PySide6/Qt | LGPLv3/GPL | разрешено при условиях | разрешено при условиях | CONDITIONAL |
| VB-CABLE | donationware | разрешено с атрибуцией | разрешено с атрибуцией | CONDITIONAL |
| `voices/prompts/*.wav` | UNVERIFIED | не установлено | не установлено | BLOCKER/UNVERIFIED |
| `piper_tts` | GPL-3.0 | не применимо | удалён | FIXED |
| Engine deps MPL/LGPL | MPL/LGPL | разрешено с уведомлениями | разрешено | CONDITIONAL |

## Источники

- `Documentation/LEGAL/MODEL_LICENSES.md`
- `Documentation/LEGAL/SOFTWARE_DEPENDENCIES.md`
- `Documentation/LEGAL/DISTRIBUTION_COMPLIANCE.md`
- `Documentation/LEGAL/LICENSE_MATRIX.csv`
- `tools/mt_licenses.json`
- Hugging Face model cards и официальные страницы лицензий.
- Qt licensing pages.
- Steam distributing open source documentation.

## Ответы на ключевые вопросы

1. Можно ли распространять текущую сборку коммерчески? Нет, пока не закрыты XTTS и голосовые подсказки.
2. Блокеры: XTTS-v2, `voices/prompts/*.wav`.
3. Допустимо при условиях: Qt/LGPL, VB-CABLE, CC-BY OPUS-MT, MPL/LGPL зависимости.
4. Заменить: XTTS в коммерческой сборке; при необходимости заменить WAV.
5. Уведомления: LGPLv3, GPLv3, Apache-2.0, MIT, BSD, MPL, CUDA EULA, VB-CABLE.
6. Модели не входят в установщик; скачиваются из Hugging Face.
7. Подходящие TTS для офлайн-коммерческого продукта: ZONOS3-Mini, Qwen3-TTS, MOSS-TTS. XTTS только после разрешения.
8. Нужно: исключить/разрешить XTTS, закрыть WAV, добавить UI-уведомления, синхронизировать docs.
