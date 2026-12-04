# Sprint 4 — аудит GitHub и безопасная публикация

Дата: 2026-12-04  
Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`  
HEAD: `a380e3d`  
Remote: `origin https://github.com/noxt1/RedZVoiceStudio.git`

## 1. Текущее состояние Git

- Текущая ветка: `fix/rc54-mt-download-root-cause-2026-12-04`.
- HEAD: `a380e3d` (Sprint 3).
- `origin/main`: `9fc19e4`.
- Текущая ветка опережает `origin/main` на 152 коммита и не отстаёт.
- Рабочее дерево содержит только незакоммиченный каталог
  `Documentation/AUDIT/DEEP_AUDIT_2026-12-04/`; он не включается в коммиты
  Sprint 3/4.
- Локальные коммиты Sprint 1–3 подтверждены:
  - `5bca9a6` Sprint 1;
  - `a3ef2f0` Sprint 2;
  - `a380e3d` Sprint 3.
- Тегов нет.

## 2. Локальные и удалённые ветки

Локальных веток: 18. Удалённых веток: 17 (без `origin/HEAD`).

Актуальная линия разработки — цепочка `fix/rc54-*`, которая содержит все
изменения RC5.x, Sprint 1–3 и отчёты. Остальные ветки в основном
исторические/документационные/релизные:

- `main` / `origin/main` — последняя опубликованная точка `9fc19e4`.
- `feat/diagnostic-bundle-rc5-2026-12-04` — диагностический пакет RC5.2.
- `fix/rc5-ptt-export-diagnostics-2026-12-04` — RC5.3.
- `fix/rc53-diagnostics-retention-hardening-2026-12-04` — hardening диагностик.
- `fix/rc54-export-mt-live-update-2026-12-04` — RC5.4.
- `fix/rc54-mt-download-root-cause-2026-12-04` — текущая, включает Sprint 1–3.
- `fix/rc4-installer-progress-single-zip-2026-12-03` — RC4.1.
- `chore/*`, `docs/*`, `work/*` — исторические ветки с уникальными
  документами/аудитами.

## 3. Расхождение с `origin/main`

- `origin/main` = `9fc19e4`.
- Текущая ветка = `a380e3d`.
- Опережение: 152 коммита.
- Отставание: 0 коммитов.
- Merge-base: `9fc19e4`.

То есть публикация текущей ветки не потребует разрешения конфликтов с
`origin/main`, но добавит большой набор изменений.

## 4. Состав уникальных коммитов

Классификация:

1. Функциональные изменения live-перевода, TTS, аудио, моделей, путей.
2. Исправления установщика и сборки.
3. Диагностика, allow-list, redaction, временные файлы.
4. Лицензионные и legal-документы.
5. Тесты и CI.
6. Документация, аудиты, отчёты Sprint 1–3.

Все коммиты имеют тесты или документацию, но часть изменений относится к
RC-сборкам и документам, поэтому перед публикацией нужен отдельный review.

## 5. Проверка безопасности истории

Проверено:

- tracked-файлы не содержат реальных токенов/ключей/сертификатов;
- поиск по `ghp_`, `github_pat_`, `AKIA`, `BEGIN ... PRIVATE KEY` в истории
  нашёл только определения regex в `diagnostics_core.py`;
- tracked-файлы не содержат диагностических ZIP, моделей, весов, баз данных,
  логов или пользовательских данных;
- единственный tracked-архив —
  `02-АРХИВ/prototypes/Auraloom_UI_Prototype.zip` (прототип UI, не модель);
- единственный tracked WAV — `tools/fixtures/outgoing_ru.wav` (тестовый фикстур);
- крупных tracked-файлов (>5 МБ) нет;
- `.gitignore` закрывает `*.env`, `*.pem`, `*.key`, `*.zip`, `*.wav`,
  `workspace/`, логи, модели и временные файлы.

Риск: `02-АРХИВ/prototypes/Auraloom_UI_Prototype.zip` публикует старый
прототип UI; он не содержит секретов, но может быть лишним для публичного
репозитория.

## 6. Состояние CI

Последний красный CI:

- run `47322726218`, ветка `fix/rc53-diagnostics-retention-hardening-2026-12-04`;
- job `core + ui tests`;
- ошибка:
  `ValueError: Paths don't have the same drive` в
  `tools/build_kit.py::validate_ephemeral`;
- причина: прямой вызов `os.path.commonpath` для путей на разных дисках
  Windows.

Статус ошибки:

- исправлена в Sprint 1 (`5bca9a6`) через `_path_contains()`;
- текущий код использует безопасную проверку;
- локально `python -m unittest discover -s tests` проходит (647 OK, 1 skip).

Оставшиеся замечания:

- GitHub Actions использует `actions/checkout@v4` и `actions/setup-python@v5`
  на Node.js 20; это предупреждение, а не ошибка;
- model-backed тесты пропускаются в CI из-за отсутствия torch/весов;
- workflow не запускался на `main` и на текущем HEAD, потому что изменения
  не опубликованы.

## 7. Обнаруженные риски публикации

1. Большой объём изменений: 152 коммита за один PR.
2. Незакоммиченный каталог глубокого аудита остаётся локальным.
3. Открытый PR #1 от 2026-11-16 может конфликтовать по документации.
4. Нет тегов и GitHub Release.
5. XTTS-v2 и 18 WAV остаются `BLOCKED` / `UNVERIFIED`.
6. `trust_remote_code` для ZONOS3 не закреплён по ревизии.
7. Полный installer/update end-to-end не проверялся на втором ПК.

## 8. Рекомендуемая стратегия публикации

Рекомендуется не пушить сразу в `main`.

Вариант:

1. Создать отдельную ветку публикации из текущего HEAD, например
   `release/auraloom-rc5.7-sprint4`.
2. Запушить только эту ветку после явного разрешения владельца.
3. Открыть PR в `main`.
4. Дождаться зелёного CI на PR.
5. Провести ручной review diff, особенно installer, model download, diagnostics.
6. После одобрения выполнить merge через GitHub PR, без force push.

## 9. Точные команды для последующего выполнения

Только после явного разрешения владельца:

```bash
git checkout -b release/auraloom-rc5.7-sprint4
git push -u origin release/auraloom-rc5.7-sprint4
gh pr create --base main --head release/auraloom-rc5.7-sprint4 \
  --title "Auraloom RC5.7: sprints 1-4" \
  --body "Includes RC5.x fixes, diagnostics hardening, license audit, temp cleanup and Sprint 1-4 reports."
```

После зелёного CI и review:

```bash
gh pr merge --squash --delete-branch
```

Команды не выполнялись в рамках Sprint 4.

## 10. Что требует отдельного решения владельца

1. Разрешать ли публикацию 152 коммитов одним PR.
2. Нужно ли исключить `02-АРХИВ/prototypes/Auraloom_UI_Prototype.zip`.
3. Закрывать ли старый открытый PR #1.
4. Нужно ли создавать GitHub Release и тег.
5. Подтверждать ли публикацию, несмотря на непроверенный installer/update
   end-to-end.

## Итог

История Git инвентаризирована, уникальные коммиты классифицированы, риски
публикации проверены, состояние CI объяснено. Публикация не выполнялась.