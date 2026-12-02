# Требования к распространению (Steam и другие каналы)

Аудит: 2026-12-01. Относится к бандлу приложения (Qt/PySide6) и к способу
поставки через Steam.

---

## 1. Steam: что говорит Valve

Первоисточник: <https://partner.steamgames.com/doc/sdk/uploading/distributing_opensource>
(прочитано 2026-12-01).

> «Generally, any license that has a so-called 'copyleft' element will be
> problematic when combining code with the Steamworks SDK. The best-known
> example is GPL.»

> «If your application contains third party open source code that is
> incompatible with the Steamworks SDK, then YOU MUST NOT DISTRIBUTE YOUR
> APPLICATION VIA STEAM.»

Что это значит практически:

1. Valve не даёт «разрешения на LGPL» и не проверяет его. Ответственность за
   совместимость — на разработчике. Предупреждение адресовано именно GPL:
   **GPL-компонент в Steam-сборке — прямой запрет Valve**, а не «риск».
   Поэтому блокеры этого аудита (GPLv3-only модули Qt, `piper_tts`) — это
   ещё и запрет на публикацию в Steam, а не только лицензионная тонкость.
2. Valve не требует публиковать исходники и не имеет механизма «third-party
   notices». Обязательства берутся из лицензии компонента, а не из Steam.
3. Steamworks SDK распространять целиком нельзя: соглашение разрешает
   распространять только содержимое папки `redistributable_bin` вместе с
   игрой в объектном виде.
4. Steam EULA не должна запрещать реверс-инжиниринг LGPL-частей и замену
   библиотек — иначе она конфликтует с LGPLv3.

## 2. Qt под LGPLv3: что требуется

Первоисточники: <https://www.qt.io/licensing/open-source-lgpl-obligations>,
<https://doc.qt.io/qt-6/lgpl.html>.

> «With the LGPL license option, you can use the essential libraries and some
> add-on libraries of Qt. This allows for keeping your application source code
> closed as long as all the requirements of LGPLv3 are met.»

> «Please be advised that some parts of Qt are only provided under GPL for open
> source users, not under LGPL. Using these GPL licensed framework libraries
> requires your application or device to be licensed under GPL, as well.»

> «Complete corresponding source code of the library used with the application
> or the device built using LGPL, including all modifications to the library,
> should be delivered with the application (or alternatively provide a written
> offer with instructions on how to get the source code).»

> «The user is allowed to change and re-link the library used in the
> application or device — including reverse engineering.»

> «The user of an application or device created with LGPL library has to be
> notified of their rights by providing a copy of the LGPL license text to the
> user and displaying a prominent notice about using the LGPL library.»

### Чек-лист для текущей сборки

| # | Требование | Состояние |
|---|---|---|
| 1 | Динамическая линковка Qt (DLL рядом с EXE) | **выполнено**: ONEDIR, 58 `Qt6*.dll` в `_internal/PySide6/` |
| 2 | Возможность заменить Qt-библиотеки | **выполнено**: DLL лежат отдельными файлами, приложение грузит их с диска; проверки целостности DLL нет |
| 3 | Нет GPLv3-only модулей | **выполнено в коде** (`tools/qt_modules.py`), **требуется новый комплект**: в собранном `d9420ed` они ещё есть |
| 4 | Текст LGPLv3 + GPLv3 в поставке | **выполнено 2026-12-02**: каталог `LICENSES/` (LGPLv3, GPLv3, уведомления) кладётся в комплект спекой; сборка без него падает |
| 5 | Заметное уведомление об использовании Qt | **не выполнено**: нужен экран «О программе» / «Third-party notices» |
| 6 | Исходники Qt (или письменное предложение) | **не выполнено**: нужен пункт в уведомлениях со ссылкой на `download.qt.io` для 6.12 и адрес для запроса |
| 7 | EULA не ограничивает права LGPL | **проверить** при подготовке Steam EULA |
| 8 | Совместимость с Steam-поставкой | **выполнимо**: DLL в депо заменяемы; см. п. 1 |

Пункты 4–6 — это работа по упаковке, а не переписывание кода. П. 4 закрыт
02.12.2026: `LICENSES/` копируется в поставку обеими спеками
(`app/auraloom.spec`, `app/auraloom_qa.spec`), при отсутствии каталога сборка
завершается ошибкой. П. 5 (экран «О программе») остаётся открытым: текст
уведомлений готов и уезжает в `LICENSES/THIRD_PARTY_NOTICES.md`, но в
интерфейсе его пока нет.

### Чем это проверяется

```
python tools/check_distribution.py --dist ../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/<сборка>/Auraloom
```

Гейт смотрит фактические файлы комплекта: GPLv3-only модули Qt, piper, веса
XTTS, атрибуцию VB-CABLE, наличие `LICENSES/` и согласованность матрицы
лицензий с реестром моделей. Код возврата 1 — комплект выпускать нельзя.

### Отдельно: статическая линковка

LGPLv3 §4(d)(0) допускает статическую линковку, если предоставить
«Minimal Corresponding Source» и объектный код приложения, позволяющий
пересобрать его с изменённой библиотекой. Для PyInstaller `--onefile` это
означает поставку объектных файлов — неоправданно сложно. `--onedir`
(текущая схема) проще и безопаснее. **Не переходить на `--onefile`** без
отдельного решения.

## 3. Два сценария

### Сценарий A — PySide6 Community Edition + LGPLv3 (рекомендуется)

Что нужно:

- оставить `--onedir` и отдельные DLL (уже так);
- убрать GPLv3-only модули (сделано в `tools/qt_modules.py`);
- положить `LICENSES/` (LGPLv3, GPLv3, уведомления) в установочную папку;
- добавить в приложение экран «О программе → Third-party notices»;
- указать в уведомлениях, откуда взять исходники Qt 6.12 и как их запросить;
- не добавлять в EULA запрет на реверс-инжиниринг LGPL-части;
- при обновлении PySide6 пересобирать комплект и обновлять ссылку на версию.

Ограничения: исходники Qt должны быть доступны (ссылкой или письменным
предложением); нельзя статически линковать без объектного кода; нельзя
использовать GPLv3-only модули.

Стоимость: 0 ₽. Совместимо с текущей упаковкой, обновлениями и Steam.

### Сценарий B — Qt Commercial

Что даёт: право на статическую линковку, отсутствие обязательств LGPL,
доступ к GPLv3-only модулям, поддержка.

Условия по данным qt.io (<https://www.qt.io/development/qt-framework/commercial-qt>,
<https://www.qt.io/faq/qt-commercial-licensing>): подписка на именованного
разработчика (1 или 3 года, автопродление), плюс лицензия на распространение
для устройств. Для приложений отчисления с проданных копий не взимаются, но
право на распространение обусловлено действующей оплаченной подпиской
разработчика.

Нужна ли: **нет**, пока продукт закрытый, но динамически линкует Qt и
укладывается в LGPLv3. Смысл появляется, если понадобится статическая сборка
или GPLv3-only модули.

### Сценарий C — смена UI-фреймворка (не рекомендуется)

| Вариант | Лицензия | Оценка миграции |
|---|---|---|
| wxPython | wxWindows Library Licence (LGPL + исключение для бинарников) | Практически неприменимо: весь интерфейс написан на QML (47 `import QtQuick`, 9 страниц, 38 компонентов). Переписывать всё с нуля |
| Tkinter | PSF | В продукте уже есть старый Tk-интерфейс (`app/ui/`), но он не умеет то, что нужно: анимации, кастомные контролы, эффекты. Откат на него = откат продукта |
| Kivy | MIT | Другая модель рендеринга и свой язык разметки; QML-код не переносится. Переписывание + потеря нативного вида Windows |

Вывод: миграция стоит месяцев и ухудшает продукт, а проблему не решает —
LGPLv3 у PySide6 уже выполнима. **Остаёмся на PySide6.**

## 4. Прочие каналы

- Прямая продажа / свой сайт: те же обязательства LGPLv3, что и в Steam, плюс
  требование VB-Audio о donationware и атрибуции.
- Магазины со своими правилами (Microsoft Store и т. п.): проверить, нет ли
  конфликта с LGPLv3 (Qt прямо предупреждает, что правила некоторых
  магазинов могут быть несовместимы с LGPL). Для Steam таких ограничений не
  обнаружено, кроме предупреждения о копилефте (п. 1).

## 5. Итог

`COMPLIANT AFTER FIXES` — кроме XTTS-v2 (CPML).

Код приведён в соответствие: GPLv3-модули Qt вырезаны, `piper_tts` удалён из
движка (02.12.2026, гейт движка — 0 блокеров), `LICENSES/` с текстами
LGPLv3/GPLv3 и уведомлениями попадает во все сборки, гейт
`check_distribution.py` проверяет фактические файлы комплекта и встроен в
`build_installer.py`. XTTS-v2 остаётся только явной опцией после принятия
CPML и не входит в коммерческую конфигурацию по умолчанию; для продажи
нужно письменное разрешение Coqui либо полное исключение движка. Менять
архитектуру или переписывать UI не нужно.
