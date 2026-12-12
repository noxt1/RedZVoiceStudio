# Лицензионная документация Auraloom

Единая точка входа. Здесь лежит всё, что определяет, можно ли законно
распространять Auraloom как платный продукт (в том числе через Steam), и что
для этого нужно сделать.

**Дата сверки:** 2026-12-08 (аудит 2026-12-02 дополнен).
**Проверяемая сборка:** ветка `fix/compliance-policy-2026-12-08`, коммит кода
`554832f` (HEAD на старте этого юнита); версия приложения `2026.12.10-rc5.13`
(`app/branding.py`).
**Статус готовности к коммерческому выпуску:** не готов. Блокеры: права на
голосовые WAV/MP3/tts_ref (`UNVERIFIED`), неполные notices, лицензия
собственного кода. XTTS-v2 (CPML) запрещён в коммерческой редакции
безусловно, поэтому не является «переключаемым» блокером.

---

## Порядок чтения

1. `LICENSE_DECISIONS.md` — короткий журнал решений: что разрешено, что
   исключено, что открыто. Начинать нужно с него, чтобы не перечитывать всё.
2. `MODEL_LICENSES.md` — модели ASR / TTS / MT: лицензия весов, коммерческое
   использование, распространение, обязательства.
3. `SOFTWARE_DEPENDENCIES.md` — библиотеки (движок + бандл приложения).
4. `AUDIO_DRIVER_LICENSES.md` — VB-CABLE: происхождение, подпись, условия.
5. `DISTRIBUTION_COMPLIANCE.md` — что требуется для Steam и для LGPLv3 (Qt).
6. `THIRD_PARTY_NOTICES.md` — готовый текст уведомлений для поставки.
7. `UI_ASSETS_LICENSES.md` / `UI_SKILLS_LICENSES.md` — ассеты интерфейса
   (иконки, шрифты, звуки, эффекты) и скиллы разработки (Qt AI Skills,
   `auraloom-liquid-glass`); скиллы — dev-only, в ONEDIR не входят.
8. `LICENSE_MATRIX.csv` / `LICENSE_MATRIX.json` — машиночитаемая матрица.
9. `SBOM.spdx.json` — SBOM (SPDX 2.3) для поставки и проверок;
   `SBOM-UI.spdx.json` — дополнительный SBOM UI/tooling-компонентов
   (канонический SBOM включает их после перегенерации).

Полный технический разбор и доказательства — в
`../AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md`; состояние после
доработки, проверенный SHA, результаты сборки и тестов — в
`../AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md`.

## Состояние перегенерации (2026-12-12)

`LICENSE_MATRIX.*` и `SBOM.spdx.json` в этой ветке **не перегенерированы**.
UI/tooling-компоненты добавлены в генератор (`tools/legal_report.py`,
`UI_COMPONENTS`) и появятся в матрице при следующем прогоне:

```
python tools/legal_report.py --engine <движок> --out Documentation/LEGAL
```

Прогон сейчас изменил бы несвязанные строки движка: в локальном dev-движке
(`%LOCALAPPDATA%\Auraloom\engine`) снова стоит `piper_tts` 1.8.0
(GPL-3.0-or-later, `BLOCKED`), которого нет в поставляемом ONEDIR. Сначала
удалить пакет из движка, затем перегенерировать. `SBOM-UI.spdx.json` уже
собран отдельно (UI/tooling-компоненты, SPDX 2.3):
`python tools/legal_report.py --out <temp> --ui-sbom Documentation/LEGAL/SBOM-UI.spdx.json`.

## Как это проверяется автоматически

```
python tools/check_engine_licenses.py --engine <движок>     # пакеты движка (GPL — блокер)
python tools/check_distribution.py --dist <сборка>/Auraloom # фактические файлы комплекта
python tools/legal_report.py --engine <движок> --out Documentation/LEGAL  # матрица + SBOM
```

`check_distribution.py` смотрит GPLv3-only модули Qt, piper, веса XTTS,
атрибуцию VB-CABLE, наличие `LICENSES/` и расхождения между реестром моделей,
`mt_licenses.json` и `LICENSE_MATRIX.json`. Сборка без `LICENSES/` падает на
этапе spec-файла.

---

## Главный вывод

| Область | Статус | Что это значит |
|---|---|---|
| Модели ASR (Whisper CT2) | `VERIFIED` | MIT, коммерческое использование и распространение весов разрешены |
| Модели перевода (OPUS-MT) | `VERIFIED_WITH_OBLIGATIONS` | 49 моделей Apache-2.0, 3 — CC-BY-4.0; нужна атрибуция |
| ZONOS3-Mini (дефолтный TTS) | `VERIFIED` с обязательствами | Веса Apache-2.0, HF-код Apache-2.0 (upstream GitHub MIT); HF-ревизия `e39d30df…` закреплена в коде `1fed1d8`; нужны NOTICE и ревью remote code |
| Qwen3-TTS (0.6B / 1.7B + токенизатор) | `VERIFIED` | Apache-2.0 |
| MOSS-TTS-Realtime + кодек | `VERIFIED` (лицензия) / `EXCLUDED` (решение D-03) | веса и код рантайма — Apache-2.0; владелец исключил из commercial по техническим причинам, не по лицензии |
| XTTS-v2 (CPML) | `BLOCKED` для коммерческой сборки | CPML запрещает коммерческое использование весов; в commercial движок запрещён безусловно (`release_policy`, 1fed1d8), research — только после принятия CPML |
| Silero VAD v6 ONNX (в движке) | `APPROVED` (MIT), оформление `PARTIAL` | ONNX-ассет `faster-whisper 1.2.1` (MIT, SYSTRAN); upstream `snakers4/silero-vad` MIT, веса MIT по заявлению мейнтейнера. SHA-256 `4cbf549b…be17d2`; строка в матрице есть (сгенерирована 2026-12-08), полный MIT-текст — в `THIRD_PARTY_NOTICES.md`; upstream-ревизия не закреплена |
| Qt / PySide6 6.12 | `COMPLIANT AFTER FIXES` | LGPLv3 допустим, но из бандла убраны GPLv3-only модули (сделано в этой ветке) |
| VB-CABLE | `VERIFIED_WITH_OBLIGATIONS` | распространение с коммерческим ПО разрешено при атрибуции и donationware |
| `piper_tts` в движке | `FIXED` | пакет удалён из движка 02.12; гейт движка — 0 блокеров |
| Голосовые подсказки `es_MX-claude-high` | `UNVERIFIED` | лицензия **весов** не подтверждена: MODEL_CARD называет Apache-2.0 только для датасета, отдельного LICENSE нет. 18 WAV `voices/prompts/*.wav` есть в текущем ONEDIR/test-бандле; commercial payload исключает их кодом (`packaging_rules.commercial_excluded`, проверено 2026-12-08), но рантайм загружает их, если они есть |
| `tts_ref`, 132 MP3 `player/mp3`, XTTS-fixture | `UNVERIFIED` / `BLOCKED` | Права на голосовые записи не подтверждены. Commercial payload исключает их кодом (тот же `packaging_rules`); test-бандл содержит; XTTS-fixture — производное CPML. Замена/разрешение — решение владельца |
| `matplotlib` / `cycler` / `kiwisolver` / `torchcodec` | `VERIFIED` | PSF-2.0 / BSD-3-Clause; проверено по файлам `LICENSE` |

**Коммерческие блокеры (2026-12-08):**
1. **Голосовые ресурсы (P0/P1):** 18 WAV, `tts_ref`, 132 MP3 и XTTS-fixture
   имеют статус `UNVERIFIED`/`BLOCKED`. Commercial payload исключает их кодом
   (`packaging_rules.py` → `build_kit.py` app.zip, `build_installer.py`);
   изолированная пробная упаковка вымышленных файлов (2026-12-08) подтвердила
   исключение: commercial app.zip 14 файлов против 40 в test, 26 исключены,
   `materialize_app` — те же 26. Но в текущем ONEDIR/test-бандле они есть, а
   рантайм умеет их загружать, если они есть. Нужно разрешение
   правообладателя, замена или окончательное исключение.
2. **XTTS-v2 (CPML):** в коммерческой редакции запрещён безусловно (код
   `1fed1d8`); веса не поставляются. Правового разрешения на веса нет.
3. **Notices:** полные тексты и обязательные атрибуции (Zonos Apache/NOTICE,
   Unicode/SentencePiece, Joe & Kuo, librosa ISC) не оформлены полностью.
   MIT-текст Silero VAD добавлен 2026-12-08.
4. **Матрица:** `LICENSE_MATRIX.csv/json` и `SBOM.spdx.json` перегенерированы
   2026-12-08 (220 строк; Silero VAD и голосовые ресурсы включены). Остаётся
   upstream-ревизия Silero и provenance весов; правится только генератор,
   не CSV вручную.
5. **Лицензия собственного кода Auraloom** не выбрана — решение владельца
   (`LICENSE_DECISIONS.md` Q-06), не выводится из документов.

Источник деталей: `../REPORTS/COMPLIANCE_AND_RUNTIME_RECONCILIATION.md` §D4,
`../DECISIONS.md` D-11…D-12, `MODEL_LICENSES.md`,
`AURALOOM_VOICE_PROMPTS_DISTRIBUTION_AUDIT_2026-12-02.md`.

---

## Права по слоям (code / model / weights / training data / voice / output)

Одна лицензия не переносится на другой слой. Эти слои учитываются отдельно:

| Слой | Что это в Auraloom | Чей | Статус / что известно |
|---|---|---|---|
| Код Auraloom | `app/`, `tools/`, QML, установщик | авторы/владелец проекта | **Лицензия не выбрана** (`OWNER_POLICY_PENDING`): файла `LICENSE` нет; решение владельца — `LICENSE_DECISIONS.md` Q-06 |
| Сторонний код | Qt/PySide6, PyInstaller bootloader, coqui-tts, пакеты движка | соответствующие правообладатели | По матрице: `VERIFIED` / `VERIFIED_WITH_OBLIGATIONS`; LGPL/MPL-обязательства в notices |
| Модели (upstream-артефакты) | Zonos/Whisper/OPUS-MT/Qwen | Zyphra, OpenAI/SYSTRAN, Helsinki-NLP, Alibaba Qwen | `VERIFIED` по карточкам; распространяются правообладателем, не Auraloom |
| Веса моделей | ни одного файла весов в поставке (D-07) | правообладатели моделей | Не распространяются; пользователь скачивает сам |
| Обучающие данные | Auraloom не распространяет данные обучения | upstream-датасеты (напр. `HirCoir/Piper-TTS-Spanish`) | Auraloom их не поставляет и не лицензирует; условия датасетов не переносятся на веса |
| Voice prompt-reference | `reference.wav`, `tts_ref/*.wav` | пользователь + права на голос/тембр | `UNVERIFIED`: права на голос не подтверждены; commercial payload исключает `tts_ref` |
| Синтезированный вывод | TTS-аудио, 132 MP3, XTTS-fixture | зависит от условий весов и прав на голос | Auraloom не заявляет собственных прав на вывод; MP3 `UNVERIFIED`, XTTS-fixture `BLOCKED` (CPML-производное) |

«Код MIT» модели не делает веса MIT, а лицензия весов не делает обучающие
данные лицензированными. Для каждого слоя нужен свой первоисточник.

---

## Правила обновления

1. Любая новая модель или библиотека попадает в продукт только после записи
   в `LICENSE_MATRIX.csv` и `MODEL_LICENSES.md` / `SOFTWARE_DEPENDENCIES.md`.
2. Ссылка на первоисточник обязательна. «Все так делают», статья в блоге и
   ответ в issue доказательством не являются.
3. Если источники противоречат друг другу — статус `UNVERIFIED`, а не
   «наверное, можно».
4. Лицензия одного компонента не переносится на другой: у каждой модели
   перевода своя лицензия, у весов и кода она тоже может различаться.
5. При обновлении модели фиксируется commit SHA с Hugging Face — лицензия
   может измениться вместе с ревизией.
6. Техническое согласие (переменная окружения, флажок в коде) не является
   юридическим разрешением.
7. `LICENSE_MATRIX.*` и `SBOM.spdx.json` пересобираются скриптом
   `tools/legal_report.py`; вручную их не правят.

---

## Статусы

Единый набор для всех документов:

- `VERIFIED` — подтверждено первоисточником, коммерческое использование и
  распространение разрешены без дополнительных условий;
- `VERIFIED_WITH_OBLIGATIONS` — разрешено при выполнении конкретных условий
  (атрибуция, уведомления, доступность исходников, donationware);
- `BLOCKED` — есть запрет или несовместимое условие; в коммерческой поставке
  использовать нельзя;
- `UNVERIFIED` — доказательств недостаточно; нельзя считать разрешённым;
- `NOT_APPLICABLE` — компонент в распространяемый продукт не входит.
