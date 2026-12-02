# Лицензии аудиодрайверов: VB-CABLE

Аудит: 2026-12-01. Проверено на реальном файле, а не по описаниям.

## Зачем драйвер в продукте

Чтобы «живой перевод» и реплики слышали другие, приложение играет в
устройство, которое игра видит микрофоном. Встроенного такого устройства в
Windows нет. Схема:

```
Auraloom -> «CABLE Input» (воспроизведение) -> «CABLE Output» (запись) -> микрофон в игре
```

Код: `app/cable.py`. Продукт **не включает** установщик в поставку — он
скачивается по требованию пользователя (в `auraloom_qa.spec` строка
`installers` закомментирована).

## Условия VB-Audio (первоисточник)

Страница условий: <https://vb-audio.com/Services/licensing.htm> (прочитано
2026-12-01). Ключевые формулировки:

> «We allow the distribution of the VB-CABLE package AS IS together with your
> application (freeware or commercial software).»

> «VB-CABLE may also be embedded in your installer and deployed through a
> silent installation process, provided that our donationware model remains
> applicable.»

> «The donationware model is considered applicable when the End User can
> clearly identify VB-CABLE as a VB-Audio application and has the opportunity
> to support the project by making a donation or purchasing a license if they
> find it useful.»

> «To comply with this requirement, your documentation, installer, website, or
> application should clearly mention at least:
> - The origin of VB-CABLE : www.vb-cable.com.
> - VB-CABLE is a donationware, all participations are welcome.»

> «If VB-CABLE is distributed in a professional environment (companies,
> institutions, organizations, public administrations, etc.) where end users
> or employees are not in a position to identify VB-CABLE independently or
> contribute to its funding, the distributor must purchase the appropriate
> number of VB-CABLE licenses directly from our webshop.»

> «Other VB-CABLEs like VB-CABLE A+B or C+D cannot be distributed or bundled
> with other product.»

Вывод: **распространение стандартного VB-CABLE вместе с коммерческим
приложением разрешено**, включая встраивание в установщик и тихую установку,
при трёх условиях: продукт остаётся donationware, пользователь может опознать
VB-CABLE и поддержать проект, а профессиональное/организационное
развёртывание оплачивается лицензиями VB-Audio.

## Факт о файле (проверено 2026-12-01)

| Параметр | Значение |
|---|---|
| Официальная ссылка | `https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip` |
| Страница продукта | <https://vb-audio.com/Cable/index.htm> |
| Размер | 1 318 877 байт |
| SHA-256 | `b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb` |
| Содержимое | 34 записи, `testzip()` = None (архив целый) |
| Подпись `VBCABLE_Setup_x64.exe` | `Get-AuthenticodeSignature` → **Valid** |
| Издатель подписи | `CN=BUREL VINCENT Entrepreneur individuel, O=BUREL VINCENT Entrepreneur individuel, ..., C=FR, SERIALNUMBER=423 734 177` |
| Дата подписи установщика | 2024-09-30 |
| `readme.txt` в пакете | содержит EULA VB-CABLE и ссылку на licensing.htm |

## Что было не так в коде

До этого аудита `app/cable.py` брал пакет с двух зеркал на GitHub:

```
https://raw.githubusercontent.com/spdore/wanxiang-bgm/HEAD/vendor/vb-cable/VBCABLE_Driver_Pack45.zip
https://raw.githubusercontent.com/AlekseyMartynov/action-vbcable-win/HEAD/VBCABLE_Driver_Pack45.zip
```

Проблемы:

1. **Не официальный источник.** Сторонний репозиторий может быть изменён,
   переименован или удалён; содержимое по `HEAD` меняется без предупреждения.
   Драйвер ядра — не тот файл, который можно брать с чужого GitHub.
2. **Нет проверки целостности.** Проверялся только размер (`> 50 000` байт).
   Подменённый архив прошёл бы проверку.
3. **Нет проверки подписи**, хотя официальный установщик подписан.
4. **Нет атрибуции.** Условие VB-Audio о «www.vb-cable.com» и donationware
   не выполнялось ни в UI, ни в документации.

## Что сделано

`app/cable.py` переписан:

- единственный источник — официальная ссылка VB-Audio (никаких зеркал и
  никаких `HEAD`);
- обязательная сверка SHA-256 с закреплённым значением;
- если VB-Audio выпустит новую сборку по той же ссылке (SHA не совпадёт),
  пакет принимается **только** при валидной подписи Authenticode от
  VB-Audio; иначе отказ с понятным сообщением и указанием, куда положить
  файл вручную;
- установка остаётся интерактивной (`ShellExecuteW` + `runas`, пользователь
  нажимает «Install Driver») — тихая установка разрешена лицензией, но
  ставить драйвер в обход пользователя незачем;
- в сообщениях и уведомлениях появилась атрибуция
  «VB-CABLE — www.vb-cable.com, donationware от VB-Audio».

## Что осталось сделать владельцу

1. Добавить текст атрибуции в «О программе» и в `README` релиза
   (в коде строка уже есть — `cable.ATTRIBUTION`).
2. Проверить, не попадает ли `VBCABLE_Driver_Pack45.zip` в поставку: сейчас
   нет, и так и должно остаться (скачивание по действию пользователя).
3. Если Auraloom будет продаваться организациям (Steam-ключи для компаний,
   корпоративные лицензии) — уточнить у VB-Audio необходимость лицензий на
   количество таких установок.
4. Не использовать VB-CABLE A+B / C+D: их распространение запрещено.

## Статус

`VERIFIED_WITH_OBLIGATIONS` — распространение разрешено, требования
атрибуции и donationware выполняются кодом и документацией. Открытый вопрос:
оплата лицензий при профессиональном/организационном развёртывании —
обязанность распространителя.

Не проверено: юридическая сила donationware-условий в конкретной стране
продажи (это вопрос к юристу, а не к аудиту).
