# installers/ — пакет VB-CABLE для тестовой сборки

Каталог **не хранится в Git**: `*.zip` игнорируется, а бинарный драйвер не
должен попадать в историю репозитория. Перед сборкой тестового комплекта
пакет скачивается с официального сайта VB-Audio и проверяется по SHA-256.

```bash
cd 01-ПРОЕКТ
curl -fsSL --ssl-no-revoke \
  -o installers/VBCABLE_Driver_Pack45.zip \
  https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip
sha256sum installers/VBCABLE_Driver_Pack45.zip
# b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb
```

Значения закреплены в `app/cable.py` (`OFFICIAL_URL`, `PINNED_SHA256`,
`PINNED_SIZE` = 1 318 877 Б) и проверяются
`tools/check_distribution.py` (проверки `pinned-downloads`, `checksums`).

## Зачем

- Тестеру нужен виртуальный кабель, чтобы отдать перевод в игру.
- В тестовую сборку пакет включается только при
  `AURALOOM_INCLUDE_CABLE=1` (см. `app/auraloom_qa.spec`).
- В коммерческой сборке пакета нет: приложение скачивает его само по
  закреплённому URL с проверкой SHA-256 и подписи.

## Условия распространения

VB-CABLE — donationware VB-Audio. Условия разрешают поставку пакета «AS IS
together with your application» при указании `www.vb-cable.com` и без
изменения пакета; цитаты и разбор — `Documentation/LEGAL/AUDIO_DRIVER_LICENSES.md`.
Атрибуция уже входит в `Documentation/LEGAL/THIRD_PARTY_NOTICES.md`, а гейт
дистрибутива проверяет её наличие, если пакет оказался в сборке.
