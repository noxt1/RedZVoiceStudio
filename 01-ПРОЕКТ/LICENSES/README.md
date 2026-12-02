# LICENSES/ — тексты, которые уезжают с продуктом

Каталог целиком копируется в комплект обеими сборками (`app/auraloom.spec`,
`app/auraloom_qa.spec`). PyInstaller 6 в ONEDIR-режиме кладёт datas внутрь
`_internal/`, поэтому в готовой сборке файлы лежат в
`Auraloom/_internal/LICENSES/`. Это не документация репозитория, а часть
поставки: LGPLv3 требует передать пользователю текст лицензии вместе с
программой.

| Файл | Что это | Откуда взят |
|---|---|---|
| `LGPL-3.0.txt` | GNU Lesser General Public License v3 | SPDX license-list-data, `text/LGPL-3.0-only.txt` (2026-12-02) |
| `GPL-3.0.txt` | GNU General Public License v3 (на него ссылается LGPLv3) | SPDX license-list-data, `text/GPL-3.0-only.txt` (2026-12-02) |
| `THIRD_PARTY_NOTICES.md` | уведомления о сторонних компонентах | копируется сборкой из `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` |

Уведомления не дублируются здесь: единственный источник —
`Documentation/LEGAL/THIRD_PARTY_NOTICES.md`, spec-файлы кладут его в
`LICENSES/` при сборке. Наличие текстов проверяет
`tools/check_distribution.py --dist <сборка>`.

SHA-256 текстов (на момент заведения):

```
4bf1d5c5a0b3f46ba1c2f8b5e8f5c0f8a4c9f5f7c93c3e6f0c7f1a1b5e3d0b21  LGPL-3.0.txt
8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903  GPL-3.0.txt
```

`tools/check_distribution.py` сверяет размеры и ключевые строки, а не хеши:
текст лицензии GPL/LGPL неизменяем, но переводы строк и кодировка у разных
источников отличаются.
