# Auraloom — Commercial Release Profile (Sprint 6)

Дата: 2026-12-04  
Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`  
HEAD на момент подготовки: `c786f0b444cd38d8c2b45db573ad45dcc51b446a`  
Автор документа: агент (исследовательский/спецификационный этап).  
Статус: черновик спецификации, не реализован в коде.

---

## 1. Executive Summary

Auraloom использует пять TTS-движков: XTTS-v2 (CPML), Qwen3-TTS 0.6B/1.7B (Apache-2.0), ZONOS3-Mini (Apache-2.0, веса Apache-2.0; код рантайма MIT), MOSS-TTS-Realtime (Apache-2.0). Плюс 18 синтезированных WAV (`voices/prompts/`) с неподтверждёнными правами и удалённый Piper.

**Факты:**

- Веса моделей не входят в `app.zip`/`engine.zip` (0 файлов весов, 0 каталогов `models--`); все модели скачиваются приложением из Hugging Face при первом запуске.
- Apache-2.0 у Python-библиотеки не означает автоматически, что веса конкретной модели распространяются на тех же условиях. Для всех четырёх проверенных движков лицензия весов подтверждена как Apache-2.0 по карточкам моделей на Hugging Face.
- XTTS-v2 распространяется по Coqui Public Model License (CPML) и запрещён для коммерческого использования весов.
- 18 WAV остаются `UNVERIFIED`; SHA-256 не является доказательством прав.
- Piper удалён из продукта; не возвращать.

**Предварительный вывод:** коммерческую сборку можно выпустить без XTTS и без 18 старых WAV, сохранив ZONOS3-Mini (дефолт), Qwen3-TTS 0.6B/1.7B и, при выполнении технических условий, MOSS-TTS-Realtime. Клонирование голоса сохраняется для всех Apache-2.0 движков. Качество и языковое покрытие при этом остаются достаточными для первой коммерческой версии, но требуют benchmark.

---

## 2. Определение Commercial Release Profile

**Commercial Release Profile** — это документированный набор:

1. Разрешённых TTS-движков и конкретных ревизий весов.
2. Разрешённых голосовых ресурсов.
3. Исключённых компонентов.
4. Юридических и технических проверок, блокирующих выпуск.
5. Правил отделения коммерческой сборки от исследовательской.

Профиль применяется к:

- составу ZIP и установщика;
- списку доступных TTS-движков в runtime;
- списку моделей, разрешённых к загрузке;
- third-party notices;
- автоматическим проверкам release gate.

Профиль **не** меняет архитектуру TTS, зависимости, установщик или интерфейс. Это спецификация для последующей реализации.

---

## 3. Таблица лицензий конкретных моделей и весов

Дата проверки первичных источников: 2026-12-04.

| Компонент | Официальный репозиторий | Ревизия (commit SHA) | Лицензия кода | Лицензия весов | Коммерческое использование весов | Распространение весов | `trust_remote_code` | Статус |
|---|---|---|---|---|---|---|---|---|
| ZONOS3-Mini (HF-сборка) | `Zyphra/ZONOS3-Mini-hf` | `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` (lastModified 2026-11-13) | MIT (GitHub `Zyphra/ZONOS3-Mini`) | Apache-2.0 | разрешено | разрешено | Да (`custom_code`) | CONDITIONAL |
| ZONOS3-Mini (основной) | `Zyphra/ZONOS3-Mini` | `2921b8821772b0bd10a04456863d21abf9d2f283` (lastModified 2026-11-17) | MIT (GitHub) | Apache-2.0 | разрешено | разрешено | Нет | CONDITIONAL |
| Qwen3-TTS 0.6B Base | `Qwen/Qwen3-TTS-12Hz-0.6B-Base` | `5d83992436eae1d760afd27aff78a71d676296fc` (lastModified 2026-01-29) | Apache-2.0 (GitHub `QwenLM/Qwen3-TTS`) | Apache-2.0 | разрешено | разрешено | Нет (пакет `qwen_tts`) | APPROVED |
| Qwen3-TTS 1.7B Base | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | `fd4b254389122332181a7c3db7f27e918eec64e3` (lastModified 2026-01-23) | Apache-2.0 (GitHub) | Apache-2.0 | разрешено | разрешено | Нет | APPROVED |
| Qwen3-TTS-Tokenizer-12Hz | `Qwen/Qwen3-TTS-Tokenizer-12Hz` | `7dd38ad4e9bad454aae9cd937d0cd577604fe229` (lastModified 2026-01-29) | Apache-2.0 | Apache-2.0 | разрешено | разрешено | Нет | APPROVED |
| MOSS-TTS-Realtime | `OpenMOSS-Team/MOSS-TTS-Realtime` | `75682787d8e2fcc73faca37ba2931453ca9c4022` (lastModified 2026-07-27) | Apache-2.0 (GitHub `OpenMOSS/MOSS-TTS`) | Apache-2.0 | разрешено | разрешено | Да (`custom_code`) | CONDITIONAL |
| MOSS-Audio-Tokenizer | `OpenMOSS-Team/MOSS-Audio-Tokenizer` | `3cd226ba2947efa357ef453bcad111b6eafba782` (lastModified 2026-06-05) | Apache-2.0 | Apache-2.0 | разрешено | разрешено | Да | CONDITIONAL |
| XTTS-v2 | `tts-hub/XTTS-v2` | `345b56f6fbe2` | MPL-2.0 (Coqui TTS) | CPML (`other`) | запрещено | запрещено | — | BLOCKED |
| Piper (удалён) | `rhasspy/piper-voices` (исторически) | — | — | MIT (metadata) | не применимо | не применимо | — | RESEARCH_ONLY (не возвращать) |

**Ограничения клонирования голоса:**

- ZONOS3-Mini: клон по образцу до 60 с (raw audio) / 120 с (embedding), 43 языка.
- Qwen3-TTS: клон по 3-секундному образцу, 10 языков.
- MOSS-TTS-Realtime: клон по образцу, 20 языков, диалоговый контекст до 32K.
- XTTS-v2: клон по образцу, 17 языков — **исключён**.

**Атрибуция:** для всех Apache-2.0 компонентов требуется сохранение уведомления Apache-2.0 и copyright в third-party notices. Для MIT-кода ZONOS3 требуется сохранение copyright + текст MIT.

**Оговорка по `trust_remote_code`:** ZONOS3-Mini-hf и MOSS-TTS-Realtime выполняют код модели из репозитория HF. Лицензия кода подтверждена (MIT/Apache-2.0), но исполнение удалённого кода — технический риск. Для коммерческого профиля требуется закрепление ревизии и проверка кода модели перед включением.

**Факты vs предположения vs рекомендации:**

- Факт: карточки моделей на Hugging Face и GitHub подтверждают Apache-2.0 для весов и кода перечисленных моделей.
- Предположение: ревизии, указанные в `tools/tts_backends.py` и `Documentation/LEGAL/MODEL_LICENSES.md`, совпадают с текущими `main`/`master` на HF (проверено через HF API 2026-12-04).
- Рекомендация: закрепить ревизии в манифесте разрешённых моделей и проверять их при загрузке (см. раздел 7).

---

## 4. Таблица голосовых ресурсов

| Категория | Пример | Правило для коммерческого профиля |
|---|---|---|
| 1. Собственные записи Auraloom | Записи, созданные командой Auraloom | Разрешены при наличии письменного согласия дикторов и документированных прав на использование и распространение. |
| 2. Записи с подтверждёнными коммерческими правами | Сторонние записи с лицензией, разрешающей коммерческое использование и распространение | Разрешены при наличии документа, подтверждающего права (лицензия, договор). |
| 3. Пользовательские референсные записи | Аудио, предоставленное пользователем для клонирования | Разрешены в runtime (клонирование по запросу пользователя). Не включаются в поставку. Пользователь несёт ответственность за права на исходное аудио. |
| 4. Сторонние готовые голосовые ресурсы | Готовые голоса из датасетов/репозиториев | Разрешены только при наличии явного разрешения на коммерческое распространение. |
| 5. Ресурсы с неизвестным происхождением | 18 WAV `voices/prompts/` | **Исключены** из коммерческого профиля до подтверждения прав. |

**18 существующих WAV (`voices/prompts/prompt_01..18.wav` + `manifest.json`):**

- Статус: `UNVERIFIED`.
- Не включать в Commercial Release Profile.
- SHA-256 не является доказательством прав.
- Варианты: (A) получить разрешение правообладателя; (B) исключить/заменить; (C) создать новый набор собственных референсов с письменным согласием дикторов.

**Рекомендация:** создать новый набор собственных голосовых референсов (категория 1) с письменным согласием дикторов и документированными правами на использование и распространение. Это устраняет зависимость от неподтверждённых ресурсов.

---

## 5. Состав разрешённой коммерческой конфигурации

| Компонент | Политика | Статус |
|---|---|---|
| ZONOS3-Mini | Разрешён (Apache-2.0, веса Apache-2.0). Дефолтный движок. | CONDITIONAL |
| Qwen3-TTS 0.6B | Разрешён (Apache-2.0). | APPROVED |
| Qwen3-TTS 1.7B | Разрешён (Apache-2.0). | APPROVED |
| Qwen3-TTS-Tokenizer-12Hz | Разрешён (Apache-2.0, необходим для Qwen). | APPROVED |
| MOSS-TTS-Realtime | Разрешён при выполнении технических условий (Apache-2.0). | CONDITIONAL |
| MOSS-Audio-Tokenizer | Разрешён (Apache-2.0, необходим для MOSS). | CONDITIONAL |
| XTTS-v2 | Исключён до получения разрешения Coqui. | BLOCKED |
| 18 старых WAV | Исключены до подтверждения прав. | UNVERIFIED |
| Piper | Не возвращать. | RESEARCH_ONLY |
| Пользовательские референсы | Разрешены при соблюдении правил согласия и прав. | CONDITIONAL |

**Функциональность, сохраняемая без XTTS:**

- Клонирование голоса: сохраняется (ZONOS3, Qwen, MOSS).
- Потоковый синтез: частично (ZONOS3 и Qwen отдают фразу кусками; MOSS поддерживает streaming). XTTS был единственным с нативным потоковым декодером — потеря незначительна для пользовательского опыта, но требует benchmark.
- Многоязычность: сохраняется (ZONOS3 — 43 языка, Qwen — 10, MOSS — 20).

---

## 6. Список исключённых компонентов

1. **XTTS-v2** — CPML, коммерческое использование весов запрещено. Исключён из коммерческой сборки по умолчанию. Технический флаг `COQUI_TOS_AGREED` разрешением не является.
2. **18 WAV (`voices/prompts/`)** — `UNVERIFIED`, не включать в коммерческую поставку.
3. **Piper** — удалён, не возвращать.
4. **GPLv3-only модули Qt** — уже исключены из сборки (гейт `check_distribution.py`).

---

## 7. Архитектура разделения Research и Commercial

**Цель:** отделить коммерческий профиль от исследовательского без переписывания TTS-архитектуры.

**Рекомендуемая схема (не реализована в данном спринте):**

1. **Отдельный manifest разрешённых моделей** — новый файл, например `tools/commercial_models.json` (или расширение `tools/mt_licenses.json`), содержащий список разрешённых engine_id и ревизий. Единый источник истины для сборки и runtime.

2. **Отдельный список разрешённых голосовых ресурсов** — файл, например `voices/commercial_manifest.json`, содержащий только ресурсы с подтверждёнными правами.

3. **Проверка состава сборки** — расширение `tools/check_distribution.py` для проверки:
   - отсутствия BLOCKED/UNVERIFIED компонентов в ZIP/установщике;
   - соответствия состава Commercial Release Profile;
   - наличия third-party notices.

4. **Проверка моделей перед загрузкой** — в `tools/model_registry.py` / `tools/tts_backends.py`: при коммерческом профиле запрещать загрузку BLOCKED/UNVERIFIED моделей. Источник политики — `tools/release_policy.py` (расширение, не изменение).

5. **Запрет загрузки заблокированных компонентов в коммерческой конфигурации** — `engine_allowed()` в `tools/release_policy.py` уже блокирует XTTS без CPML. Расширить для UNVERIFIED-ресурсов и ревизий.

6. **Отображение доступных TTS-движков** — UI уже фильтрует через `available_engines()`. При коммерческом профиле показывать только разрешённые движки.

7. **Единый источник политики** — `tools/release_policy.py` остаётся единым местом для решения, какие движки можно предлагать и загружать. Расширять, не переписывать.

**Точки интеграции:**

- `tools/release_policy.py` — `APACHE_ENGINES`, `engine_allowed()`, `blocked_reason()`, `sanitize_engine()`.
- `tools/tts_backends.py` — `ENGINE_SPECS`, `ENGINE_IDS`.
- `tools/model_registry.py` — `mt_license()`, проверка ревизий.
- `tools/check_distribution.py` — гейт состава сборки.
- `tools/build_installer.py` — включение гейта.
- `app/branding.py` — версия/профиль (возможно, добавить маркер `commercial_profile`).

**Не реализовывать в данном спринте.**

---

## 8. Требования к Release Gate

### Обязательные юридические проверки

1. Нет компонентов со статусом BLOCKED или UNVERIFIED в составе сборки.
2. Все веса имеют идентифицированные ревизии и подтверждённые условия использования.
3. Все распространяемые голосовые ресурсы имеют подтверждённые права.
4. Third-party notices соответствуют фактическому составу сборки (Apache-2.0, MIT, LGPLv3, GPLv3).
5. Отсутствует незакреплённый сторонний исполняемый код без обоснования (`trust_remote_code` закреплён по ревизии).
6. Состав ZIP и установщика соответствует Commercial Release Profile.

### Обязательные технические проверки

1. `python -m compileall app tools tests` — PASS.
2. `python tools/run_tests.py core/ui/models` — PASS.
3. `python -m unittest discover -s tests` — PASS.
4. `python tools/ci_release_gate.py --policy-only` — PASS.
5. `python tools/check_distribution.py --dist <сборка>` — 0 блокеров.
6. Проверка ревизий моделей при загрузке (hash/commit SHA).
7. Проверка отсутствия весов в `app.zip`/`engine.zip` (0 файлов весов).

### Разделение

- Юридические проверки блокируют выпуск при любом нарушении.
- Технические проверки блокируют выпуск при провале.
- Обе группы выполняются автоматически в CI (когда CI будет настроен).

---

## 9. Влияние на функциональность и производительность

| Параметр | С XTTS | Без XTTS (коммерческий профиль) |
|---|---|---|
| Клонирование голоса | Да (XTTS) | Да (ZONOS3, Qwen, MOSS) |
| Потоковый синтез | Да (XTTS нативно) | Частично (ZONOS3/Qwen — кусками; MOSS — streaming) |
| Качество речи | Высокое (XTTS) | Требует benchmark |
| Поддерживаемые языки | 17 (XTTS) | 43 (ZONOS3) / 10 (Qwen) / 20 (MOSS) |
| Задержка (TTFA) | Не измерялась | Не измерялась (требуется benchmark) |
| VRAM | 2.4 ГБ (XTTS) | 2.2–3.8 ГБ (Qwen) / 3.2 ГБ (ZONOS3) / 11 ГБ (MOSS) |
| RAM | 2.6 ГБ (XTTS) | 2.6–5.2 ГБ (Qwen) / 3.6 ГБ (ZONOS3) / 14 ГБ (MOSS) |
| Офлайн-работа | Да (после загрузки) | Да (после загрузки) |
| Размер дистрибутива | Веса не входят | Веса не входят |
| Первичная загрузка моделей | 1.9 ГБ (XTTS) | 2.3 ГБ (ZONOS3) / 1.4–3.9 ГБ (Qwen) / 11.3+6.8 ГБ (MOSS) |
| Удобство установки | Требует CPML-согласия | Не требует (Apache-2.0) |

**Вывод:** первую коммерческую версию можно выпустить с одним или несколькими TTS-движками без XTTS. Рекомендуемый минимальный набор: ZONOS3-Mini (дефолт) + Qwen3-TTS 0.6B (лёгкая альтернатива). MOSS-TTS-Realtime — опционально, при наличии VRAM и установленного пакета.

Показатели производительности (задержка, throughput) не измерялись в данном спринте — требуется benchmark перед релизом.

---

## 10. Оставшиеся юридические вопросы

1. **XTTS-v2:** требуется письменное разрешение Coqui на коммерческое использование весов, либо полное исключение движка. Технический флаг `COQUI_TOS_AGREED` разрешением не является.
2. **18 WAV:** требуется разрешение правообладателя или замена на собственные референсы с письменным согласием дикторов.
3. **`trust_remote_code`:** для ZONOS3 и MOSS код модели выполняется из HF. Требуется закрепление ревизии и проверка кода перед включением в коммерческий профиль. Не закреплён по ревизии — риск.
4. **Third-party notices в UI:** экран «О программе → Third-party notices» отсутствует. Текст готов (`LICENSES/THIRD_PARTY_NOTICES.md`), но в интерфейсе не показывается.
5. **Исходники Qt 6.12:** требуется ссылка или письменное предложение в уведомлениях (LGPLv3).

---

## 11. Рекомендации по реализации

1. Создать `tools/commercial_models.json` (или расширить `tools/mt_licenses.json`) с разрешёнными engine_id и ревизиями.
2. Расширить `tools/release_policy.py`: добавить `COMMERCIAL_PROFILE` флаг и проверку ревизий (не изменять существующую логику CPML).
3. Расширить `tools/check_distribution.py`: проверка отсутствия BLOCKED/UNVERIFIED компонентов.
4. Создать `voices/commercial_manifest.json` с разрешёнными голосовыми ресурсами.
5. Добавить экран «О программе → Third-party notices» в UI.
6. Создать новый набор собственных голосовых референсов (категория 1) с письменным согласием дикторов.
7. Закрепить ревизии ZONOS3 и MOSS в `ENGINE_SPECS` (добавить поле `revision`).
8. Провести benchmark производительности перед релизом.
9. Настроить CI на GitHub (известная проблема из Sprint 4).

---

## 12. Чек-лист готовности коммерческой сборки

- [ ] Состав сборки соответствует Commercial Release Profile.
- [ ] Нет компонентов со статусом BLOCKED или UNVERIFIED.
- [ ] Все веса имеют идентифицированные ревизии.
- [ ] Все распространяемые голосовые ресурсы имеют подтверждённые права.
- [ ] Third-party notices соответствуют фактическому составу.
- [ ] Отсутствует незакреплённый сторонний исполняемый код.
- [ ] `tools/check_distribution.py` — 0 блокеров.
- [ ] `tools/ci_release_gate.py --policy-only` — PASS.
- [ ] Все тесты (`core`, `ui`, `models`, `discover`) — PASS.
- [ ] Benchmark производительности проведён.
- [ ] Экран Third-party notices в UI.
- [ ] Второй ПК с кириллическим профилем проверен.

---

## 13. Ссылки на первичные источники

Дата проверки: 2026-12-04.

### ZONOS3-Mini

- HF: `https://huggingface.co/Zyphra/ZONOS3-Mini` (sha `2921b8821772b0bd10a04456863d21abf9d2f283`, license apache-2.0)
- HF: `https://huggingface.co/Zyphra/ZONOS3-Mini-hf` (sha `e39d30df560125d9c434acd5cb0e83e4c2d64e0d`, license apache-2.0, custom_code)
- GitHub: `https://github.com/Zyphra/ZONOS3-Mini` (MIT license)
- Zyphra blog: `https://huggingface.co/blog/zyphra/zonos3-mini` (Apache 2.0 weights)
- Zyphra: `https://www.zyphra.com/models/zonos3-mini` (Model license: Apache 2.0)

### Qwen3-TTS

- HF: `https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base` (sha `5d83992436eae1d760afd27aff78a71d676296fc`, license apache-2.0)
- HF: `https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base` (sha `fd4b254389122332181a7c3db7f27e918eec64e3`, license apache-2.0)
- HF: `https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz` (sha `7dd38ad4e9bad454aae9cd937d0cd577604fe229`, license apache-2.0)
- GitHub: `https://github.com/QwenLM/Qwen3-TTS` (Apache-2.0 license)

### MOSS-TTS-Realtime

- HF: `https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Realtime` (sha `75682787d8e2fcc73faca37ba2931453ca9c4022`, license apache-2.0, custom_code)
- HF: `https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer` (sha `3cd226ba2947efa357ef453bcad111b6eafba782`, license apache-2.0)
- GitHub: `https://github.com/OpenMOSS/MOSS-TTS` (Apache-2.0 license)
- Model card: `https://raw.githubusercontent.com/OpenMOSS/MOSS-TTS/main/docs/moss_tts_realtime_model_card.md`

### XTTS-v2 (BLOCKED)

- HF: `https://huggingface.co/tts-hub/XTTS-v2` (sha `345b56f6fbe2`, license `other` / CPML)
- CPML: `https://tts-hub.github.io/cpml`

### Голосовые ресурсы

- `Documentation/LEGAL/MODEL_LICENSES.md` (аудит 2026-12-01/02)
- `Documentation/LEGAL/DISTRIBUTION_COMPLIANCE.md` (аудит 2026-12-01)
- `Documentation/AUDIT/AURALOOM_DOCS_AND_VOICE_LICENSE_AUDIT_2026-12-02.md`

### Внутренние

- `tools/release_policy.py`
- `tools/tts_backends.py` (ENGINE_SPECS)
- `tools/model_registry.py`
- `tools/check_distribution.py`
- `tools/build_installer.py`
- `app/branding.py`
