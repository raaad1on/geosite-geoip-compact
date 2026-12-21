## geosite-geoip-compact

Компактные `geoip.dat` / `geosite.dat` для Xray-core и **`.srs` rule-set** для sing-box, собираемые на GitHub Actions.

### Идея

- **Совместимость конфига** — те же теги:
  - `geoip:ru`, `geoip:private`
  - `geosite:private`, **`geosite:category-ru`**, `geosite:category-ads`, **`geosite:category-ip-check`**
- **`geosite:category-ru`**:
  1. Сохраняется **исходный** `data/category-ru` из [domain-list-community](https://github.com/v2fly/domain-list-community) со всеми **`include:`** — дальше работает штатный **`go run ./`**: **`resolveList`**, фильтры **`@` / `@-`** на включениях, **`polishList`**, **`&`**.
  2. Собирается **эталонный** `dlc.dat`, из него **v2dat unpack** `category-ru` (уже полностью развёрнутый список).
  3. Из [runetfreedom/russia-v2ray-rules-dat](https://github.com/runetfreedom/russia-v2ray-rules-dat) распаковываются **`category-ru`**, **`category-gov-ru`**, **`ru-available-only-inside`**.
  4. В конец **оригинального** `category-ru` дописываются только строки RunetFreedom, **которых нет** в эталонном unpack (нормализованное сравнение), см. **`scripts/append_runet_extras_to_category_ru.py`**.
  5. Снова **`go run ./`** → финальный **`dlc.dat`**.
  6. После нарезки compact `geosite.dat` правила **суммаризируются** (`go run ./cmd/summarize-geosite`): домен или `full:` удаляется, если его уже покрывает более широкое правило того же тега.

**Почему не «плоский flatten» в Python:** скрипт `flatten_category_ru.py` обходил только текст и **не** повторял логику Go (фильтры атрибутов на `include:`, `polishList`). **Почему не подмена всего файла распакованным списком:** повторный `go run` снова прогоняет `polishList` и может **схлопнуть** уже корректный набор правил (число записей падало).

- **`private`**, **`category-ads`** — из финального `dlc.dat` (**geoview**).
- **`category-ip-check`** — сводный список IP/geo-чекеров:
  1. База [v2fly `category-ip-geo-detect`](https://github.com/v2fly/domain-list-community/blob/master/data/category-ip-geo-detect) через `include:`.
  2. Локальные домены: [`sources/ip-check-extras.txt`](sources/ip-check-extras.txt).
  3. Внешние списки (CI): [skullvek/Mihomo-RouteKit](https://github.com/skullvek/Mihomo-RouteKit), [DigneZzZ/routing](https://github.com/DigneZzZ/routing) (без push/gstatic), [chubin/awesome-console-services](https://github.com/chubin/awesome-console-services), [mthcht GeoIP CSV](https://github.com/mthcht/awesome-lists), Elastic IP-lookup hosts.
  4. Сборка: **`scripts/build_category_ip_check.py`** → `data/category-ip-check` → `go run ./` → compact `.dat` / `.srs`.
- **GeoIP** — срез [Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat): **`RU`**, **`PRIVATE`**.

### sing-box SRS (как у [SagerNet/sing-geosite](https://github.com/SagerNet/sing-geosite))

После сборки compact `.dat`:

1. **geoview** конвертирует теги в rule-set JSON (`domain` / `domain_suffix` / `ip_cidr`).
2. Версия rule-set нормализуется до **`1`** (поля домен/IP совместимы с sing-box **1.8+**; сырой geoview может писать version 3).
3. **`sing-box rule-set compile`** → бинарные **`dist/srs/*.srs`**.
4. CI валидирует:
   - `sing-box rule-set match` — `nalog.ru`, `gosuslugi.ru`, `yandex.ru` **матчатся** (через `domain_suffix: ru`); `google.com` — нет;
   - IP из списка RU матчится, `8.8.8.8` — нет;
   - `sing-box check` с local binary `rule_set` на оба файла.

Локально (нужны `geoview` и `sing-box` в `PATH`):

```bash
./scripts/build_and_validate_srs.sh
```

### Сборка (GitHub Actions)

`.github/workflows/build.yml`: клон → `category-ru` → `go run ./` → RunetFreedom extras → geoview compact `.dat` → **SRS + validate** → dist → релиз **`latest`**.

### Почему в `geosite-compact_category-ru.txt` нет `nalog.ru`, `gosuslugi.ru` и многих других `.ru`

Рекурсия **`include:`** и **`category-gov-ru` отрабатывают** — домены попадают в промежуточный набор при сборке [domain-list-community](https://github.com/v2fly/domain-list-community).

Дальше срабатывает **`polishList`** в `go run ./`: если в списке уже есть правило корневого домена **`ru`** (из `include:tld-ru`), то отдельные сайты вида **`*.ru` без атрибутов** считаются избыточными. Правила с атрибутом (`adfox.ru:@ads`) штатный polish **оставляет**, потому что родитель `ru` атрибута `@ads` не имеет. Для целого тега `geosite:category-ru` атрибут не сужает матчинг, поэтому **`cmd/summarize-geosite`** убирает и такие дубли: всё, что уже покрыто `ru`, `yandex.com`, `kaspersky.com` и другими родительскими масками.

Отдельные зоны вроде `kaspersky.de` или `yandex.by` остаются: это другие домены, их не покрывают ни `kaspersky.com`, ни суффикс `yandex`.

Выгрузка `geosite-compact_category-ru.txt` и `.json` совпадает с форматом v2fly: голое имя уже означает суффикс, поэтому `yandex.com` и `kaspersky.com` пишутся без `domain:`. Префикс `domain:` ставится только у доменов первого уровня — **`domain:ru`**, **`domain:yandex`**, — чтобы их не принять за одно имя хоста. `domain:ru` покрывает все `*.ru`. Общие маски стоят в начале списка.

Итого: **отсутствие конкретного хоста в дампе ≠ отсутствие в бинарнике и ≠ «не матчится»**. В Xray / sing-box **`domain_suffix: ru`** матчит и `nalog.ru`, и `gosuslugi.ru`.

### `dist/` и релиз `latest`

Каждый успешный прогон на `main` (push / schedule ежедневно 03:00 UTC / workflow_dispatch):

1. Пересобирает `.dat` + `.srs` + `.txt`
2. Считает **краткий дифф** списков vs предыдущий коммит (`scripts/generate_dist_changelog.py`) и пишет в notes + `dist/CHANGELOG.md`
3. Коммитит `dist/` при изменениях (`[skip ci]`)
4. Всегда обновляет релиз **`latest`** (тег → HEAD, ассеты overwrite)
5. Если базы реально изменились — дополнительно создаёт dated-релиз `YYYY.MM.DD` (история в Releases)

Стабильные URL (всегда актуальные файлы):

```
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geoip-compact.dat
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geosite-compact.dat
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geoip-ru.srs
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geosite-category-ru.srs
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geoip-private.srs
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geosite-private.srs
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geosite-category-ads.srs
https://github.com/raaad1on/geosite-geoip-compact/releases/download/latest/geosite-category-ip-check.srs
```

В репозитории: `dist/geoip-compact.dat`, `dist/geosite-compact.dat`, `dist/srs/*.srs`, `dist/text/*.txt`, `dist/text/*.json` (те же списки доменов/CIDR как JSON-массив).

### Xray

```json
"routing": {
  "geoip": { "path": "/path/to/geoip-compact.dat" },
  "geosite": { "path": "/path/to/geosite-compact.dat" }
}
```

```json
"DirectIp": ["geoip:private", "geoip:ru"],
"DirectSites": ["geosite:private", "geosite:category-ru"],
"BlockSites": ["geosite:category-ads"]
```

IP-чекеры (чтобы показывали реальный/нужный выход — обычно `direct` или отдельный outbound):

```json
"domain": ["geosite:category-ip-check"],
"outboundTag": "direct"
```

### sing-box

```json
{
  "route": {
    "rule_set": [
      {
        "type": "local",
        "tag": "geosite-category-ru",
        "format": "binary",
        "path": "/path/to/geosite-category-ru.srs"
      },
      {
        "type": "local",
        "tag": "geoip-ru",
        "format": "binary",
        "path": "/path/to/geoip-ru.srs"
      }
    ],
    "rules": [
      { "rule_set": "geosite-category-ru", "outbound": "direct" },
      { "rule_set": "geoip-ru", "outbound": "direct" }
    ]
  }
}
```

### Скрипты

- **`scripts/append_runet_extras_to_category_ru.py`** — основной для CI (Xray geosite).
- **`scripts/build_category_ip_check.py`** — merge IP-чекеров → `category-ip-check`.
- **`scripts/build_and_validate_srs.sh`** — compact `.dat` → `.srs` + проверка sing-box.
- **`scripts/export_lists_json.py`** — `dist/text/*.txt` → JSON-массивы (`*.json`).
- **`cmd/summarize-geosite`** — убирает домены, уже покрытые более широкой маской того же тега.
- **`cmd/export-geosite-lists`** — пишет `dist/text/geosite-compact_*.txt` и `.json`; `domain:` только у доменов первого уровня.
- **`scripts/flatten_category_ru.py`** — устарело для прод-сборки; только эксперименты.
- **`scripts/flatten_geosite_includes.py`** — вспомогательно для текстов v2dat.
