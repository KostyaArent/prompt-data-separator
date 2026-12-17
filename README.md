# prompt-data-separator

Python-библиотека, которая **разделяет пользовательский промпт на текстовые
сегменты и структурированные данные** (JSON, YAML, CSV, XML, HTML, код) с
сохранением порядка. Построена на
[`llm-content-extractor`](https://github.com/aihes/llm-content-extractor).

Например, из сообщения

````text
Проанализируй заказ и скажи, что с ним не так:
```json
{"order_id": 42, "items": [{"sku": "A-1", "qty": 2}], "total": 199.9}
```
Ответь кратко.
````

получаются:

- `text_segments` — текстовые промежутки вокруг данных;
- `parts` — единый упорядоченный список ссылок на текст и данные;
- `data` — разобранные блоки (JSON, YAML, CSV, XML, HTML, код) с метаданными.

Формат компактный: текст хранится один раз в `text_segments`, данные — один раз
в `data`, а `parts` задаёт порядок и не дублирует содержимое.

Подробные длинные примеры со смешанными форматами — в
[EXAMPLES.md](EXAMPLES.md).

## Возможности

- Markdown-фенсы с тремя обратными кавычками или тильдами; языки `json`,
  `xml`, `html`, `yaml`, `yml`, `csv` и код.
- Фенсы без языка: JSON/XML/HTML классифицируются автоматически, остальное
  сохраняется как код.
- JSON-объекты и массивы прямо в тексте, в том числе с висячими запятыми:
  библиотека исправляет их при разборе.
- XML/HTML-фрагменты прямо в тексте, включая XML-декларацию, `DOCTYPE` и
  self-closing теги.
- YAML через `yaml.safe_load_all`: несколько документов, вложенные структуры
  и приведение дат/бинарных значений к JSON-совместимому виду.
- CSV с автоопределением разделителя (запятая, `;`, tab, `|`) и заголовка;
  строки возвращаются списком объектов.
- Несколько блоков данных в одном сообщении с сохранением порядка.
- Текст до, между и после блоков в `text_segments`.
- Единый упорядоченный список `parts` с глобальными `id` и ссылками
  `text_index`/`data_id`.
- Компактный `to_dict()` без `original`, `query` и дублирования текста.
- Inline-code обрамление (`backticks`) удаляется вместе с найденным блоком.
- Настраиваемые лимиты на длину ввода и число блоков.
- Типизация PEP 561: пакет содержит маркер `py.typed`.
- Результат сериализуется в JSON через `to_dict()`.

YAML/CSV извлекаются из фенсов с явным языком (`yaml`/`yml`/`csv`). В обычном
тексте они намеренно не угадываются: без маркера слишком легко принять прозу
за YAML или таблицу.

## Установка

Из PyPI:

```bash
pip install prompt-data-separator
# или
uv add prompt-data-separator
```

Для разработки:

```bash
uv sync
```

Для разработки требуется [uv](https://docs.astral.sh/uv/). Команда `uv sync` создаёт `.venv`,
устанавливает проект в editable-режиме вместе с основными и dev-зависимостями
из `[dependency-groups]`; точные версии зафиксированы в `uv.lock`.

Зависимости: `llm-content-extractor==1.0.2` — версия, соответствующая текущему
`main` репозитория библиотеки (проверено на коммите `38435b9`; код PyPI-пакета
совпадает с ним), и `PyYAML>=6.0` для YAML.

## Сборка

Пакет собирается через `pyproject.toml` (PEP 517/621) бэкендом `setuptools`,
управление зависимостями и сборка выполняются через `uv`. В dev-зависимости
входят `pytest`, `pytest-cov`, `ruff`, `mypy` и `twine`.

```bash
uv sync
uv build
uv run twine check --strict dist/*
```

Команда `uv build` создаёт в `dist/`:

- wheel `prompt_data_separator-<version>-py3-none-any.whl`;
- source distribution `prompt_data_separator-<version>.tar.gz`.

Wheel содержит только пакет `prompt_data_separator` и маркер
`py.typed`. В sdist входят исходники, тесты, примеры, README, `EXAMPLES.md`,
`CHANGELOG.md` и `LICENSE`.

Установка собранного wheel:

```bash
uv pip install dist/*.whl
```

Публикация в PyPI выполняется через `uv run twine upload dist/*` после настройки
учётных данных репозитория.

## Использование

````python
from prompt_data_separator import separate

message = """Сравни XML и код:
```xml
<root><item id="1">A</item></root>
```
```python
def f(x):
    return x + 1
```
Что общего?"""

result = separate(message)

print(result.text_segments)
# ('Сравни XML и код:', '', 'Что общего?')

blocks = {block.id: block for block in result.data}

for part in result.parts:
    if part.type == "text":
        print("TEXT:", result.text_segments[part.text_index])
    else:
        print("DATA:", blocks[part.data_id].format)

payload = result.to_dict()
````

`text_index` — индекс в `text_segments` (с нуля). `data_id` — значение
`data[].id` (с единицы). Поэтому для сборки удобно один раз построить словарь
`blocks` по `data[].id`.

`separate()` принимает параметры:

```python
result = separate(
    message,
    max_input_chars=1_000_000,
    max_blocks=1_000,
    csv_header=None,
)
```

## Формат результата

```json
{
  "text_segments": [
    "Проанализируй заказ и скажи, что с ним не так:",
    "Ответь кратко."
  ],
  "parts": [
    {
      "id": 1,
      "type": "text",
      "text_index": 0
    },
    {
      "id": 2,
      "type": "data",
      "data_id": 1
    },
    {
      "id": 3,
      "type": "text",
      "text_index": 1
    }
  ],
  "data": [
    {
      "id": 1,
      "format": "json",
      "language": null,
      "value": {
        "order_id": 42,
        "items": [{"sku": "A-1", "qty": 2}],
        "total": 199.9
      },
      "raw": "{\"order_id\": 42, \"items\": [{\"sku\": \"A-1\", \"qty\": 2}], \"total\": 199.9}",
      "source": "fenced",
      "start": 47,
      "end": 128,
      "error": null
    }
  ]
}
```

### Поля блока данных

| Поле | Значение |
| --- | --- |
| `id` | Порядковый номер блока в сообщении, начиная с 1 |
| `format` | `json`, `xml`, `html`, `yaml`, `csv` или `code` |
| `language` | Язык для `code` (например, `python`), иначе `null` |
| `value` | Разобранное значение JSON/YAML, список объектов CSV или строка XML/HTML/кода |
| `raw` | Исходное содержимое блока без внешних фенсов/пробелов |
| `source` | `fenced` или `embedded` |
| `start`, `end` | Границы блока в исходной строке (Python-срезы) |
| `error` | Ошибка разбора, если блок отделён, но не распознан |

Форма `value` зависит от формата:

- `json` — `dict`/`list`;
- `yaml` — `dict`/`list`/скаляр (YAML допускает и скалярные документы),
  несколько документов дают список;
- `csv` — `list[dict[str, str]]`, все значения строками;
- `xml`/`html`/`code` — строка.

### Текстовые сегменты

`text_segments` — все промежутки вокруг блоков данных. Длина всегда
`len(data) + 1`: первый элемент — текст до первого блока, последний — после
последнего, средние — между блоками. Каждый элемент обрезан по краям; пустые
элементы сохраняются.

- Для сообщения без данных: `text_segments == (message,)`.
- Текст до первого блока: `text_segments[0]`.
- Текст после последнего блока: `text_segments[-1]`.
- Исходная строка и её точное форматирование в результат не возвращаются;
  если нужен исходник, его должен сохранить вызывающий код.

### Единый порядок частей

`parts` — единый упорядоченный список ссылок:

- `id` — глобальный номер части, `1..M`;
- `type = "text"` содержит `text_index` — индекс в `text_segments`;
- `type = "data"` содержит `data_id` — ссылку на `data[].id`.

Для `N` блоков данных длина `parts` равна `2N + 1`: пустые текстовые части
сохраняются, чтобы позиции не смещались. `parts[].id` — глобальный номер части,
а `data[].id` — номер блока данных; это разные пространства id.

Именно `parts` задаёт исходный порядок. Сборка выполняется так:

```python
blocks = {block.id: block for block in result.data}

for part in result.parts:
    if part.type == "text":
        use_text(result.text_segments[part.text_index])
    else:
        use_data(blocks[part.data_id])
```

Текст в `parts` не дублируется, поэтому JSON-ответ не содержит нескольких копий
исходного текста.

## API

```python
def separate(
    text: str,
    *,
    max_input_chars: int | None = 1_000_000,
    max_blocks: int | None = 1_000,
    csv_header: bool | None = None,
) -> SeparatedMessage:
    ...
```

- `text` — исходное сообщение пользователя.
- `max_input_chars` — предел длины входа в символах (по умолчанию
  `1_000_000`); `None` отключает проверку.
- `max_blocks` — предел числа найденных блоков (по умолчанию `1_000`);
  `None` отключает проверку.
- `csv_header` — только для CSV: `None` — автоопределение, `True` — первая
  строка является заголовком, `False` — все строки являются данными.

При превышении лимитов поднимается `ValueError`.

Возвращается `SeparatedMessage`:

- `text_segments` — все текстовые промежутки вокруг блоков;
- `parts` — единый упорядоченный список `MessagePart` с глобальными `id`,
  `type` и ссылками `text_index`/`data_id`;
- `data` — кортеж `DataBlock`;
- `to_dict()` — JSON-совместимое представление только с этими тремя полями.

## Правила определения

1. Сначала находятся Markdown-фенсы. Содержимое фенса имеет приоритет:
   JSON внутри HTML-обёртки не будет извлечён повторно.
2. Для фенсов с языком `json` / `xml` / `html` используется соответствующий
   экстрактор библиотеки. Фенсы `yaml`/`yml`/`csv` разбираются адаптерами
   проекта; неизвестный язык сохраняется как `code`.
3. Фенс без языка классифицируется по содержимому: JSON → XML/HTML → код.
   YAML/CSV без языковой метки не угадываются.
4. Затем в оставшемся тексте ищутся:
   - сбалансированные JSON-объекты/массивы, которые библиотека смогла
     разобрать;
   - парные и self-closing XML/HTML-элементы верхнего уровня; вложенные
     self-closing теги остаются частью родительского элемента.
5. Пересекающиеся кандидаты разрешаются в пользу внешнего блока. Например,
   в `{"html": "<div>x</div>"}` будет один JSON-блок, а не JSON + HTML.
6. Код без фенса намеренно не угадывается: слишком высок риск принять
   обычный текст за код. Код извлекается только из фенсов.

JSON-скаляры (`"text"`, `42`, `true`) библиотека не считает структурированным
результатом, поэтому поддерживаются только объекты и массивы.

Вложенность JSON ограничена 512 уровнями и проверяется до вызова парсера.
Фенс с более глубоким JSON отделяется с `value=None` и ошибкой в `error`,
а встроенный в текст глубокий кандидат игнорируется и остаётся обычным
текстом. Это исключает `RecursionError` и повторный перебор вложенных
скобок.

## YAML и CSV

### YAML

Фенс `yaml`/`yml` разбирается через `yaml.safe_load_all`:

```yaml
server:
  host: localhost
  port: 8080
enabled: true
```

даёт:

```python
{"server": {"host": "localhost", "port": 8080}, "enabled": True}
```

- Несколько документов через `---` возвращаются списком.
- Отступ самого фенса снимается; относительные отступы содержимого и
  завершающий перевод строки block scalar сохраняются.
- Даты/время приводятся к ISO-строкам, `bytes` — к base64, нестроковые ключи
  словаря — к строкам, рекурсивные ссылки — к строке `"<recursive>"`.
- `.nan`, `.inf` и `-.inf` нормализуются в строки `"NaN"`, `"Infinity"` и
  `"-Infinity"`, чтобы результат оставался строгим JSON.
- Нормализация ограничена 50 000 узлов и 200 уровнями вложенности; при
  превышении блок отделяется с ошибкой, а не раздувает память.
- Ошибка YAML не теряет блок: он отделяется, а текст ошибки попадает в `error`.

### CSV

Фенс `csv` разбирается стандартным модулем `csv`:

```csv
id,name,active
1,Alice,true
2,Bob,false
```

даёт:

```python
[
    {"id": "1", "name": "Alice", "active": "true"},
    {"id": "2", "name": "Bob", "active": "false"},
]
```

- Разделитель определяется автоматически (запятая, `;`, tab, `|`).
- В auto-режиме заголовок определяется через `csv.Sniffer` только при двух и
  более строках; одна строка считается данными. Режим можно зафиксировать
  параметром `csv_header=True/False`.
- Без заголовка создаются `column_1`, `column_2`, ...
- Все значения возвращаются строками: типы CSV не задаёт.
- Дубли заголовков разводятся суффиксами `_2`, `_3`, ...; пустые заголовки
  получают `column_N`.
- Некорректные кавычки приводят к `error` у отделённого блока.

## Замечания по проверке библиотеки

В ходе реализации обнаружены особенности, которые учтены в проекте:

- `llm_content_extractor.__version__` сообщает `0.1.0`, хотя установленный
  дистрибутив — `1.0.2`. На работу это не влияет.
- `extract(..., ContentType.JSON)` возвращает только первый JSON-блок.
  Поэтому проект сам перечисляет блоки, а библиотеку использует для разбора
  и проверки каждого кандидата.
- HTML-экстрактор на вложенных одинаковых тегах может обрезать фрагмент:
  `<div><div>inner</div></div>` → `<div><div>inner</div>`. Проект пробует
  `HTMLExtractor(clean=True)` и при необходимости сохраняет исходный
  фрагмент целиком. Это закреплено тестом.
- XML-экстрактор может успешно разбирать и HTML-подобную разметку. Поэтому
  формат определяется по языку фенса или по корневому тегу.
- YAML/CSV библиотека не поддерживает. Для них добавлены отдельные адаптеры:
  PyYAML `safe_load_all` и стандартный `csv`; остальные неизвестные языки
  остаются `code`.

Эти проверки находятся в `tests/test_library_contract.py`.

## Тесты

```bash
.venv/bin/pytest
```

Покрыты:

- JSON в фенсах и в тексте, массивы, вложенные структуры, висячие запятые;
- YAML в фенсах, `yml`-алиас, multi-document, даты, алиасы, non-finite float,
  ошибки разбора;
- CSV: разделители, auto/forced-заголовки, quoted-поля, отсутствие заголовка,
  ошибки;
- XML, XML-декларация, HTML/DOCTYPE, вложенный HTML, self-closing теги;
- несколько блоков, порядок, пересечения и приоритет фенсов;
- ложные срабатывания (`{name}`, `array[0]`, `foo["bar"]`);
- ошибки разбора, пустой ввод, лимиты;
- компактный `to_dict()` без дублирования текста, отсутствие legacy-полей;
- `text_segments`, `parts` с `text_index`/`data_id`, `py.typed`;
- метаданные дистрибутива: версия, `Requires-Python`, license expression;
- длинные смешанные сценарии: [examples/stress_real_prompts.py](examples/stress_real_prompts.py),
  описание — в [EXAMPLES.md](EXAMPLES.md);
- контракт используемых возможностей `llm-content-extractor`.

GitHub Actions workflow (`.github/workflows/ci.yml`) содержит два job:

- `test` — `uv sync --locked`, `ruff`, `mypy`, `pytest` с coverage, `uv pip check`
  и длинные сценарии из `examples/` на Python 3.10–3.12;
- `build` — `uv build`, `twine check --strict`, установка wheel, smoke test
  импорта и загрузка wheel/sdist как артефактов.

## Лицензия

MIT. См. [LICENSE](LICENSE).

Автор: Трепалин Константин Алексеевич.

Проект использует [`llm-content-extractor`](https://github.com/aihes/llm-content-extractor)
как зависимость; он распространяется под MIT, Copyright (c) 2025 LLM Content
Extractor Contributors.

## Структура

```text
.
├── .github/workflows/ci.yml
├── examples/
│   └── stress_real_prompts.py
├── src/prompt_data_separator/
│   ├── __init__.py
│   ├── models.py
│   ├── py.typed
│   └── separator.py
├── tests/
│   ├── test_library_contract.py
│   ├── test_package.py
│   └── test_separator.py
├── CHANGELOG.md
├── EXAMPLES.md
├── LICENSE
├── MANIFEST.in
├── pyproject.toml
├── README.md
└── uv.lock
```
