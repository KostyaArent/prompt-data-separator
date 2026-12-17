"""Direct checks for the behaviour this project relies on in the library."""

from __future__ import annotations

from llm_content_extractor import (
    CodeBlockExtractor,
    ContentType,
    HTMLExtractor,
    extract,
)


def test_json_extractor_repairs_trailing_comma() -> None:
    assert extract('{"items": [1, 2, 3,],}', ContentType.JSON) == {"items": [1, 2, 3]}


def test_extract_returns_only_the_first_json_payload() -> None:
    # The project enumerates and orders payloads itself; the library is used
    # per-candidate, so this contract is important to keep covered.
    assert extract('{"a": 1} {"b": 2}', ContentType.JSON) == {"a": 1}


def test_code_extractor_can_enumerate_multiple_fences() -> None:
    text = "```python\nprint('one')\n```\n```javascript\nconsole.log('two')\n```"

    blocks = CodeBlockExtractor().extract_all_blocks(text)

    assert [block["language"] for block in blocks] == ["python", "javascript"]


def test_html_nested_same_tag_truncation_and_repair() -> None:
    fragment = "<div><div>inner</div></div>"

    # Baseline library behaviour that motivated the clean-up fallback in the
    # separator.  Asserting it makes the workaround explicit and testable.
    assert extract(fragment, ContentType.HTML) == "<div><div>inner</div>"

    repaired = extract(
        fragment,
        ContentType.HTML,
        extractor=HTMLExtractor(clean=True),
    )
    assert repaired == fragment
