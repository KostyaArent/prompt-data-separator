# Changelog

## 0.8.0

- В README добавлена атрибуция зависимости `llm-content-extractor` (MIT).
- Управление зависимостями и сборка переведены на `uv`: dev-зависимости
  перенесены в `[dependency-groups]` (PEP 735), добавлен `uv.lock`;
  `build` удалён из dev-зависимостей (сборка — `uv build`).
- CI переведён на `astral-sh/setup-uv`: `uv sync --locked`, `uv run ...`,
  `uv build`, `uv pip check`.
- README и `EXAMPLES.md` обновлены под команды `uv`.
- Исправлен `RecursionError` на JSON с глубокой вложенностью: вложенность
  проверяется до разбора (лимит 512 уровней). Фенс с глубоким JSON
  отделяется с ошибкой, встроенный глубокий JSON игнорируется без
  повторного перебора вложенных массивов/объектов.

## 0.7.1

Подготовка проекта к стандартной сборке Python-библиотеки.

- Метаданные пакета дополнены: SPDX-лицензия `MIT`, авторы, keywords,
  classifiers, явный тип README, `license-files`.
- Добавлены файл [LICENSE](LICENSE) и `MANIFEST.in`; sdist включает тесты,
  примеры, документацию, changelog и лицензию.
- Добавлена лицензия MIT.
- Сборка переведена на `setuptools>=77` (PEP 639); в dev-зависимости добавлены
  `build` и `twine`.
- В CI добавлен job `build`: `python -m build`, `twine check --strict`,
  установка wheel, smoke test и публикация артефактов.
- README дополнен разделами о сборке, проверке артефактов и лицензии.
- Добавлен тест метаданных дистрибутива (`License-Expression`,
  `Requires-Python`).

## 0.7.0

Компактный формат результата без дублирования текста.

### Breaking changes

- `SeparatedMessage` больше не содержит `original`, `query`,
  `query_without_placeholders`, `text_before` и `text_after`.
- `MessagePart.text` заменён на `text_index` — индекс в `text_segments`.
- `DataBlock.placeholder` удалён.
- `separate()` больше не принимает `placeholder` и `keep_placeholders`.
- `to_dict()` возвращает только `text_segments`, `parts` и `data`.

### Changed

- Текст хранится один раз в `text_segments`, данные — один раз в `data`.
- `parts` задаёт порядок через `text_index` и `data_id` и не дублирует текст.
- Для сообщения из `N` блоков: `text_segments` — `N + 1` элементов,
  `parts` — `2N + 1` частей; пустые текстовые части сохраняются.
- JSON-ответ стал компактным: вход `697 362` символа даёт `744 634` байта
  вместо `3 144 081` байта в 0.6.0.
- Тесты, README и `EXAMPLES.md` переписаны под новый формат.

## 0.6.0

- Добавлены `MessagePart` и `SeparatedMessage.parts`.
- `parts` — единый упорядоченный список текстовых и data-частей с
  глобальными `id`; data-части ссылаются на `data[].id` через `data_id`.
- Для `N` блоков данных список содержит `2N + 1` частей, включая пустые
  текстовые части на краях и между блоками.
- `parts` включён в `to_dict()`; `text_segments` и `data` сохранены для
  совместимости.
- Добавлен публичный экспорт `MessagePart`.

## 0.5.0

- Добавлены `text_before`, `text_after` и `text_segments` в
  `SeparatedMessage`.
- `text_before`/`text_after` содержат текст до первого и после последнего
  блока данных; `text_segments` — все промежутки (длина `len(data) + 1`).
- Inline-code backticks вокруг данных не попадают в текстовые сегменты.
- Новые поля добавлены в `to_dict()`.
- Для сообщения без данных `text_before == original`, `text_after == ""`,
  `text_segments == (original,)`.

## 0.4.0

Закрыты низкоприоритетные ограничения из ревью:

- CSV: auto-определение заголовка только при двух и более строках; одиночная
  строка сохраняется как данные. Добавлен явный параметр `csv_header`.
- XML/HTML: извлекаются top-level self-closing теги (`<data/>`, `<img .../>`);
  вложенные self-closing теги остаются частью родителя.
- Добавлен маркер `py.typed` (PEP 561) и package-data.
- Добавлен GitHub Actions workflow: `pytest` с coverage, `ruff`, `mypy`,
  `pip check` на Python 3.10–3.12.
- В dev-зависимости добавлен `pytest-cov`.
- Добавлены тесты версии и упаковки `py.typed`.

## 0.3.0

Исправления по результатам ревью:

- YAML: корректно снимается отступ самого фенса, сохраняются относительные
  отступы и завершающий перевод строки block scalar.
- Markdown: закрывающий фенс может быть длиннее открывающего, как в CommonMark.
- Query cleanup: inline-code backticks удаляются вместе с payload; убираются
  лишние пробелы вокруг удалённого inline-блока.
- JSON-сканер переведён на один линейный проход; устранено квадратичное
  поведение на большом количестве непарных скобок.
- YAML: `.nan`/`.inf` нормализуются в строки, добавлены лимиты на число узлов
  и глубину нормализации, защита от раздувания алиасов.
- Добавлены настраиваемые лимиты `max_input_chars` и `max_blocks`.
- Добавлены проверки `ruff` и `mypy`, исправлены импорты и типизация.
- Добавлен тест на `to_dict()`.
