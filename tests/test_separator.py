from __future__ import annotations

import json

import pytest

from prompt_data_separator import DataBlock, MessagePart, separate


def _only_block(message: str) -> DataBlock:
    result = separate(message)
    assert len(result.data) == 1
    return result.data[0]


def _layout(result) -> list[tuple[str, object]]:
    layout: list[tuple[str, object]] = []
    for part in result.parts:
        if part.type == "text":
            assert part.text_index is not None
            layout.append(("text", result.text_segments[part.text_index]))
        else:
            assert part.data_id is not None
            layout.append(("data", part.data_id))
    return layout


def test_plain_text_is_unchanged() -> None:
    message = "Проанализируй текст и верни три пункта. Без данных."

    result = separate(message)

    assert result.text_segments == (message,)
    assert result.parts == (MessagePart(id=1, type="text", text_index=0),)
    assert result.data == ()
    assert result.to_dict() == {
        "text_segments": [message],
        "parts": [{"id": 1, "type": "text", "text_index": 0}],
        "data": [],
    }


def test_fenced_json_is_parsed_and_replaced() -> None:
    message = (
        "Проанализируй заказ и скажи, что с ним не так:\n"
        "```json\n"
        '{"order_id": 42, "items": [{"sku": "A-1", "qty": 2}], "total": 199.9}\n'
        "```\n"
        "Ответь кратко."
    )

    result = separate(message)
    block = _only_block(message)

    assert result.text_segments == (
        "Проанализируй заказ и скажи, что с ним не так:",
        "Ответь кратко.",
    )
    assert _layout(result) == [
        ("text", result.text_segments[0]),
        ("data", 1),
        ("text", result.text_segments[1]),
    ]
    assert [part.id for part in result.parts] == [1, 2, 3]
    assert block.id == 1
    assert block.format == "json"
    assert block.source == "fenced"
    assert block.value == {
        "order_id": 42,
        "items": [{"sku": "A-1", "qty": 2}],
        "total": 199.9,
    }
    assert block.raw == '{"order_id": 42, "items": [{"sku": "A-1", "qty": 2}], "total": 199.9}'
    assert block.error is None
    assert message[block.start : block.end].startswith("```json\n")
    assert message[block.start : block.end].endswith("\n```")


def test_json_trailing_comma_is_repaired_by_library() -> None:
    message = 'Данные:\n```json\n{"items": [1, 2, 3,],}\n```\nПосчитай сумму.'

    block = _only_block(message)

    assert block.format == "json"
    assert block.value == {"items": [1, 2, 3]}
    assert block.error is None


def test_embedded_json_blocks_are_found_and_ordered() -> None:
    message = 'Сравни первый объект {"a": 1} со вторым [2, 3, 4] и скажи разницу.'

    result = separate(message)

    assert result.text_segments == (
        "Сравни первый объект",
        "со вторым",
        "и скажи разницу.",
    )
    assert _layout(result) == [
        ("text", "Сравни первый объект"),
        ("data", 1),
        ("text", "со вторым"),
        ("data", 2),
        ("text", "и скажи разницу."),
    ]
    assert [block.value for block in result.data] == [{"a": 1}, [2, 3, 4]]
    assert [block.source for block in result.data] == ["embedded", "embedded"]


def test_inline_code_json_is_extracted_without_backticks() -> None:
    message = 'JSON: `{"a": 1}` конец'

    result = separate(message)

    assert result.text_segments == ("JSON:", "конец")
    assert _layout(result) == [
        ("text", "JSON:"),
        ("data", 1),
        ("text", "конец"),
    ]
    assert result.data[0].value == {"a": 1}
    assert result.data[0].source == "embedded"


def test_inline_code_xml_is_extracted_without_backticks() -> None:
    message = "XML: `<root><x>1</x></root>`"

    result = separate(message)

    assert result.text_segments == ("XML:", "")
    assert result.data[0].value == "<root><x>1</x></root>"


def test_inline_block_removal_collapses_double_spaces() -> None:
    message = 'A  {"a": 1}  B'

    result = separate(message)

    assert result.text_segments == ("A", "B")


def test_false_positive_json_like_text_is_preserved() -> None:
    message = 'Оставь {name} и array[0] и foo["bar"] как есть, но JSON {"ok": true} забери.'

    result = separate(message)

    assert result.text_segments == (
        'Оставь {name} и array[0] и foo["bar"] как есть, но JSON',
        "забери.",
    )
    assert len(result.data) == 1
    assert result.data[0].value == {"ok": True}


def test_invalid_outer_json_does_not_hide_inner_payload() -> None:
    message = 'bad {not json {"a": 1}} tail'

    result = separate(message)

    assert result.text_segments == ("bad {not json", "} tail")
    assert len(result.data) == 1
    assert result.data[0].value == {"a": 1}


def test_many_unmatched_braces_are_ignored() -> None:
    message = "{" * 20_000

    result = separate(message)

    assert result.text_segments == (message,)
    assert result.data == ()


def test_deeply_nested_json_fence_returns_error() -> None:
    depth = 100_000
    message = "```json\n" + "[" * depth + "]" * depth + "\n```"

    block = _only_block(message)

    assert block.format == "json"
    assert block.value is None
    assert block.error is not None
    assert "nesting exceeds" in block.error


def test_deeply_nested_json_object_fence_returns_error() -> None:
    depth = 100_000
    message = "```json\n" + '{"a":' * depth + "1" + "}" * depth + "\n```"

    block = _only_block(message)

    assert block.format == "json"
    assert block.value is None
    assert block.error is not None


def test_deeply_nested_embedded_json_is_ignored() -> None:
    depth = 100_000
    message = "[" * depth + "]" * depth

    result = separate(message)

    assert result.data == ()
    assert result.text_segments == (message,)


def test_deeply_nested_invalid_embedded_json_is_ignored() -> None:
    depth = 100_000
    message = "[" * depth + "]" * (depth - 1) + "!"

    result = separate(message)

    assert result.data == ()
    assert result.text_segments == (message,)


def test_deeply_nested_embedded_json_object_is_ignored() -> None:
    depth = 100_000
    message = '{"a":' * depth + "1" + "}" * depth

    result = separate(message)

    assert result.data == ()
    assert result.text_segments == (message,)


def test_moderately_nested_json_still_parses() -> None:
    depth = 100
    raw = "[" * depth + "]" * depth

    block = _only_block("```json\n" + raw + "\n```")

    assert block.value == json.loads(raw)


def test_brackets_inside_json_strings_do_not_count_as_nesting() -> None:
    raw = '["' + "[" * 1_000 + '"]'

    block = _only_block("```json\n" + raw + "\n```")

    assert block.value == json.loads(raw)


def test_moderately_nested_embedded_json_still_parses() -> None:
    depth = 100
    raw = "[" * depth + "]" * depth

    result = separate("Начало " + raw + " конец")

    assert len(result.data) == 1
    assert result.data[0].value == json.loads(raw)


def test_embedded_xml_is_extracted() -> None:
    message = 'Разбери XML <order id="7"><item>book</item></order> и ответь.'

    result = separate(message)
    block = _only_block(message)

    assert result.text_segments == ("Разбери XML", "и ответь.")
    assert block.format == "xml"
    assert block.value == '<order id="7"><item>book</item></order>'
    assert block.source == "embedded"


def test_self_closing_xml_in_text_is_extracted() -> None:
    message = "Значение <data/> здесь"

    result = separate(message)
    block = _only_block(message)

    assert block.format == "xml"
    assert block.value == "<data/>"
    assert result.text_segments == ("Значение", "здесь")


def test_self_closing_html_tag_in_text_is_extracted() -> None:
    message = 'Картинка <img src="x"/> здесь'

    result = separate(message)
    block = _only_block(message)

    assert block.value == '<img src="x"/>'
    assert result.text_segments == ("Картинка", "здесь")


def test_nested_self_closing_tag_is_not_extracted_separately() -> None:
    message = "<root><item/></root>"

    result = separate(message)

    assert len(result.data) == 1
    assert result.data[0].value == message


def test_xml_declaration_is_kept_with_payload() -> None:
    message = 'Вот XML:\n<?xml version="1.0"?>\n<root><x>1</x></root>\nГотово.'

    result = separate(message)
    block = _only_block(message)

    assert block.format == "xml"
    assert block.value == '<?xml version="1.0"?>\n<root><x>1</x></root>'
    assert result.text_segments == ("Вот XML:", "Готово.")


def test_html_doctype_document_is_detected() -> None:
    message = "HTML:\n<!DOCTYPE html>\n<html><body><p>Hi</p></body></html>\nКонец."

    block = _only_block(message)

    assert block.format == "html"
    assert block.value == "<!DOCTYPE html>\n<html><body><p>Hi</p></body></html>"


def test_nested_identical_html_tags_are_not_truncated() -> None:
    message = "Вставь этот фрагмент:\n```html\n<div><div>inner</div></div>\n```\nГотово."

    result = separate(message)
    block = _only_block(message)

    assert block.format == "html"
    assert block.value == "<div><div>inner</div></div>"
    assert block.error is None
    assert result.text_segments == ("Вставь этот фрагмент:", "Готово.")


def test_fenced_xml_and_code_are_separated_in_order() -> None:
    message = (
        "Сравни XML и код:\n"
        "```xml\n"
        '<root><item id="1">A</item></root>\n'
        "```\n"
        "```python\n"
        "def f(x):\n"
        "    return x + 1\n"
        "```\n"
        "Что общего?"
    )

    result = separate(message)

    assert result.text_segments == ("Сравни XML и код:", "", "Что общего?")
    assert _layout(result) == [
        ("text", "Сравни XML и код:"),
        ("data", 1),
        ("text", ""),
        ("data", 2),
        ("text", "Что общего?"),
    ]
    assert [block.format for block in result.data] == ["xml", "code"]
    assert result.data[0].value == '<root><item id="1">A</item></root>'
    assert result.data[1].language == "python"
    assert result.data[1].value == "def f(x):\n    return x + 1"


def test_generic_fence_with_json_is_detected_as_json() -> None:
    message = 'Результат:\n```\n{"x": 1}\n```\nВсё.'

    result = separate(message)
    block = _only_block(message)

    assert block.format == "json"
    assert block.value == {"x": 1}
    assert result.text_segments == ("Результат:", "Всё.")


def test_tilde_fence_is_supported() -> None:
    message = 'Данные:\n~~~json\n{"a": 1}\n~~~\nВсё.'

    result = separate(message)
    block = _only_block(message)

    assert block.format == "json"
    assert block.value == {"a": 1}
    assert result.text_segments == ("Данные:", "Всё.")


def test_closing_fence_can_be_longer_than_opening() -> None:
    message = 'Данные:\n```json\n{"a": 1}\n````\nВсё.'

    result = separate(message)
    block = _only_block(message)

    assert block.format == "json"
    assert block.value == {"a": 1}
    assert result.text_segments == ("Данные:", "Всё.")
    assert message[block.start : block.end].endswith("\n````")


def test_tilde_closing_fence_can_be_longer_than_opening() -> None:
    message = "Данные:\n~~~yaml\na: 1\n~~~~\nВсё."

    result = separate(message)
    block = _only_block(message)

    assert block.format == "yaml"
    assert block.value == {"a": 1}
    assert result.text_segments == ("Данные:", "Всё.")


def test_malformed_json_fence_is_separated_with_error() -> None:
    message = 'Исправь JSON:\n```json\n{"a": }\n```\nПожалуйста.'

    result = separate(message)
    block = result.data[0]

    assert result.text_segments == ("Исправь JSON:", "Пожалуйста.")
    assert block.format == "json"
    assert block.value is None
    assert block.error is not None
    assert "Could not extract valid JSON" in block.error


def test_yaml_fence_is_parsed() -> None:
    message = (
        "Конфиг:\n```yaml\nserver:\n  host: localhost\n  port: 8080\nenabled: true\n```\nПроверь."
    )

    result = separate(message)
    block = _only_block(message)

    assert result.text_segments == ("Конфиг:", "Проверь.")
    assert block.format == "yaml"
    assert block.language is None
    assert block.value == {
        "server": {"host": "localhost", "port": 8080},
        "enabled": True,
    }
    assert block.error is None


def test_indented_fenced_yaml_is_parsed() -> None:
    message = "Данные:\n  ```yaml\n  a: 1\n  b: 2\n  ```\nВсё."

    result = separate(message)
    block = _only_block(message)

    assert result.text_segments == ("Данные:", "Всё.")
    assert block.value == {"a": 1, "b": 2}
    assert block.error is None


def test_yaml_literal_block_scalar_keeps_trailing_newline() -> None:
    message = "```yaml\ntext: |\n  line1\n  line2\n```"

    block = _only_block(message)

    assert block.value == {"text": "line1\nline2\n"}


def test_indented_yaml_block_scalar_is_parsed() -> None:
    message = "  ```yaml\n  text: |\n    line1\n    line2\n  ```"

    block = _only_block(message)

    assert block.value == {"text": "line1\nline2\n"}


def test_yml_alias_and_multi_document_yaml() -> None:
    message = "```yml\n---\nname: first\n---\nname: second\n```"

    block = _only_block(message)

    assert block.format == "yaml"
    assert block.value == [{"name": "first"}, {"name": "second"}]


def test_yaml_timestamp_is_normalised_for_json() -> None:
    message = "```yaml\ndate: 2026-12-15\n```"

    block = _only_block(message)

    assert block.value == {"date": "2026-12-15"}


def test_yaml_non_finite_floats_are_normalised_for_json() -> None:
    message = "```yaml\nx: .nan\ny: .inf\nz: -.inf\n```"

    result = separate(message)
    block = _only_block(message)

    assert block.value == {
        "x": "NaN",
        "y": "Infinity",
        "z": "-Infinity",
    }
    json.dumps(result.to_dict(), allow_nan=False)


def test_yaml_recursive_alias_is_safe() -> None:
    message = "```yaml\na: &x [*x]\n```"

    block = _only_block(message)

    assert block.value == {"a": ["<recursive>"]}


def test_yaml_alias_expansion_is_bounded() -> None:
    raw = (
        "a: &a [1,2,3,4,5,6,7,8,9,10]\n"
        "b: &b [*a,*a,*a,*a,*a,*a,*a,*a,*a,*a]\n"
        "c: &c [*b,*b,*b,*b,*b,*b,*b,*b,*b,*b]\n"
        "d: &d [*c,*c,*c,*c,*c,*c,*c,*c,*c,*c]\n"
        "e: [*d,*d,*d,*d,*d,*d,*d,*d,*d,*d]"
    )
    message = f"```yaml\n{raw}\n```"

    block = _only_block(message)

    assert block.value is None
    assert block.error is not None
    assert "YAML normalisation failed" in block.error
    assert "exceeds" in block.error


def test_malformed_yaml_is_separated_with_error() -> None:
    message = "Проверь:\n```yaml\na: [1, 2\n```\nГотово."

    result = separate(message)
    block = result.data[0]

    assert result.text_segments == ("Проверь:", "Готово.")
    assert block.format == "yaml"
    assert block.value is None
    assert block.error is not None
    assert "YAML parsing failed" in block.error


def test_untagged_yaml_fence_is_still_code() -> None:
    message = "```\na: 1\nb: 2\n```"

    block = _only_block(message)

    assert block.format == "code"
    assert block.language is None
    assert block.value == "a: 1\nb: 2"


def test_csv_fence_is_parsed() -> None:
    message = "Таблица:\n```csv\nid,name,active\n1,Alice,true\n2,Bob,false\n```\nСуммируй."

    result = separate(message)
    block = _only_block(message)

    assert result.text_segments == ("Таблица:", "Суммируй.")
    assert block.format == "csv"
    assert block.value == [
        {"id": "1", "name": "Alice", "active": "true"},
        {"id": "2", "name": "Bob", "active": "false"},
    ]
    assert block.error is None


def test_indented_csv_fence_is_parsed() -> None:
    message = "  ```csv\n  id,name\n  1,Alice\n  ```"

    block = _only_block(message)

    assert block.value == [{"id": "1", "name": "Alice"}]


def test_csv_semicolon_and_quoted_fields() -> None:
    message = '```csv\nid;name;note\n1;Alice;"hello; world"\n```'

    block = _only_block(message)

    assert block.format == "csv"
    assert block.value == [{"id": "1", "name": "Alice", "note": "hello; world"}]


@pytest.mark.parametrize("delimiter", ["\t", "|"])
def test_csv_other_delimiters(delimiter: str) -> None:
    message = f"```csv\nid{delimiter}name\n1{delimiter}Alice\n```"

    block = _only_block(message)

    assert block.value == [{"id": "1", "name": "Alice"}]


def test_csv_duplicate_headers_are_disambiguated() -> None:
    message = "```csv\nid,id,\n1,2,3\n```"

    block = _only_block(message)

    assert block.value == [{"id": "1", "id_2": "2", "column_3": "3"}]


def test_csv_without_header_gets_generated_columns() -> None:
    message = "```csv\n1,Alice\n2,Bob\n```"

    block = _only_block(message)

    assert block.value == [
        {"column_1": "1", "column_2": "Alice"},
        {"column_1": "2", "column_2": "Bob"},
    ]


def test_csv_header_only_is_preserved_as_data_in_auto_mode() -> None:
    message = "```csv\nid,name\n```"

    block = _only_block(message)

    assert block.value == [{"column_1": "id", "column_2": "name"}]


def test_csv_forced_header_mode() -> None:
    message = "```csv\n1,Alice\n2,Bob\n```"

    block = separate(message, csv_header=True).data[0]

    assert block.value == [{"1": "2", "Alice": "Bob"}]


def test_csv_forced_headerless_mode() -> None:
    message = "```csv\nid,name\n1,Alice\n```"

    block = separate(message, csv_header=False).data[0]

    assert block.value == [
        {"column_1": "id", "column_2": "name"},
        {"column_1": "1", "column_2": "Alice"},
    ]


def test_csv_header_option_must_be_bool() -> None:
    with pytest.raises(TypeError, match="csv_header"):
        separate("text", csv_header="yes")  # type: ignore[arg-type]


def test_malformed_csv_is_separated_with_error() -> None:
    message = '```csv\nid,name\n1,"Alice\n```'

    block = _only_block(message)

    assert block.format == "csv"
    assert block.value is None
    assert block.error is not None
    assert "CSV parsing failed" in block.error


def test_fenced_payload_has_priority_over_enclosing_markup() -> None:
    message = '<div>\n```json\n{"a": 1}\n```\n</div>'

    result = separate(message)

    assert result.text_segments == ("<div>", "</div>")
    assert len(result.data) == 1
    assert result.data[0].format == "json"
    assert result.data[0].value == {"a": 1}


@pytest.mark.parametrize(
    ("message", "expected_format", "expected_value"),
    [
        (
            'JSON: {"html": "<div>x</div>", "ok": true} конец',
            "json",
            {"html": "<div>x</div>", "ok": True},
        ),
        (
            'XML: <root><data>{"a":1}</data></root> конец',
            "xml",
            '<root><data>{"a":1}</data></root>',
        ),
    ],
)
def test_overlapping_payloads_choose_outer_block(
    message: str,
    expected_format: str,
    expected_value: object,
) -> None:
    result = separate(message)

    assert result.text_segments == (message.split(":")[0] + ":", "конец")
    assert len(result.data) == 1
    assert result.data[0].format == expected_format
    assert result.data[0].value == expected_value


def test_data_only_message_has_two_empty_text_segments() -> None:
    message = '```json\n{"a": 1}\n```'

    result = separate(message)

    assert result.text_segments == ("", "")
    assert result.data[0].value == {"a": 1}


@pytest.mark.parametrize("message", ["", "   ", "Просто текст без данных."])
def test_no_data(message: str) -> None:
    result = separate(message)

    assert result.text_segments == (message,)
    assert [part.type for part in result.parts] == ["text"]
    assert result.data == ()


def test_input_must_be_string() -> None:
    with pytest.raises(TypeError, match="Expected a string"):
        separate(123)  # type: ignore[arg-type]


def test_input_limit_rejects_too_large_text() -> None:
    with pytest.raises(ValueError, match="Input is too large"):
        separate("123456", max_input_chars=5)


def test_input_limit_can_be_disabled() -> None:
    message = "123456"

    result = separate(message, max_input_chars=None)

    assert result.text_segments == (message,)
    assert result.data == ()


def test_block_limit_rejects_too_many_blocks() -> None:
    with pytest.raises(ValueError, match="Too many structured blocks"):
        separate('{"a": 1}{"b": 2}', max_blocks=1)


def test_block_limit_can_be_disabled() -> None:
    result = separate('{"a": 1}{"b": 2}', max_blocks=None)

    assert len(result.data) == 2


def test_limits_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_input_chars"):
        separate("text", max_input_chars=0)
    with pytest.raises(ValueError, match="max_blocks"):
        separate("text", max_blocks=0)


def test_to_dict_compact_serialization() -> None:
    message = "```yaml\nx: .nan\n```\n```csv\nid,name\n1,A\n```"

    payload = separate(message).to_dict()

    assert set(payload) == {"text_segments", "parts", "data"}
    assert payload["text_segments"] == ["", "", ""]
    assert payload["parts"] == [
        {"id": 1, "type": "text", "text_index": 0},
        {"id": 2, "type": "data", "data_id": 1},
        {"id": 3, "type": "text", "text_index": 1},
        {"id": 4, "type": "data", "data_id": 2},
        {"id": 5, "type": "text", "text_index": 2},
    ]
    assert payload["data"][0]["format"] == "yaml"
    assert payload["data"][0]["value"] == {"x": "NaN"}
    assert payload["data"][1]["format"] == "csv"
    assert payload["data"][1]["value"] == [{"id": "1", "name": "A"}]
    json.dumps(payload, allow_nan=False)


def test_result_has_no_legacy_or_duplicate_fields() -> None:
    result = separate('До {"a": 1} После')

    for field in (
        "query",
        "query_without_placeholders",
        "original",
        "text_before",
        "text_after",
        "placeholder",
    ):
        assert not hasattr(result, field)
        assert not hasattr(result.data[0], field)


def test_text_segments_between_multiple_blocks() -> None:
    message = "До\n```yaml\nx: 1\n```\nМежду\n```csv\nid,name\n1,A\n```\nПосле"

    result = separate(message)

    assert result.text_segments == ("До", "Между", "После")
    assert _layout(result) == [
        ("text", "До"),
        ("data", 1),
        ("text", "Между"),
        ("data", 2),
        ("text", "После"),
    ]


def test_parts_interleave_text_and_data_for_mixed_formats() -> None:
    message = (
        "Инструкция до данных.\n"
        "```json\n"
        '{"order_id": 42}\n'
        "```\n"
        "Текст между JSON и YAML.\n"
        "```yaml\n"
        "customer:\n"
        "  name: Alice\n"
        "```\n"
        "Текст между YAML и CSV.\n"
        "```csv\n"
        "id,amount\n"
        "1,100\n"
        "```\n"
        "Финальный текст."
    )

    result = separate(message)

    assert [part.id for part in result.parts] == [1, 2, 3, 4, 5, 6, 7]
    assert [part.type for part in result.parts] == [
        "text",
        "data",
        "text",
        "data",
        "text",
        "data",
        "text",
    ]
    assert [part.text_index for part in result.parts if part.type == "text"] == [0, 1, 2, 3]
    assert [part.data_id for part in result.parts if part.type == "data"] == [1, 2, 3]
    assert [block.format for block in result.data] == ["json", "yaml", "csv"]
    assert result.text_segments == (
        "Инструкция до данных.",
        "Текст между JSON и YAML.",
        "Текст между YAML и CSV.",
        "Финальный текст.",
    )
    assert _layout(result)[0] == ("text", "Инструкция до данных.")
    assert _layout(result)[-1] == ("text", "Финальный текст.")


def test_parts_for_plain_message() -> None:
    message = "Просто текст"

    result = separate(message)

    assert result.parts == (MessagePart(id=1, type="text", text_index=0),)
    assert result.text_segments == (message,)


def test_parts_for_data_only_message() -> None:
    message = '```json\n{"a": 1}\n```'

    result = separate(message)

    assert result.parts == (
        MessagePart(id=1, type="text", text_index=0),
        MessagePart(id=2, type="data", data_id=1),
        MessagePart(id=3, type="text", text_index=1),
    )
    assert result.text_segments == ("", "")
