"""Prompt separation built on top of :mod:`llm_content_extractor`.

The library is good at extracting a payload, but a user prompt can contain
several payloads and the caller needs to know *where* each one was.  This
module adds discovery, ordering, compact text/data references and JSON-safe
models around the library's extractors.
"""

from __future__ import annotations

import base64
import csv
import io
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Literal

import yaml
from llm_content_extractor import ContentType, HTMLExtractor, extract

from .models import DataBlock, DataFormat, DataSource, MessagePart, SeparatedMessage

DEFAULT_MAX_INPUT_CHARS = 1_000_000
DEFAULT_MAX_BLOCKS = 1_000

_MAX_YAML_NODES = 50_000
_MAX_YAML_DEPTH = 200
_MAX_JSON_DEPTH = 512

_OPENING_FENCE_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<marker>`{3,}|~{3,})(?P<info>[^\r\n]*)$")
_CLOSING_FENCE_RE = re.compile(r"^[ \t]*(?P<marker>`{3,}|~{3,})[ \t]*$")

_HTML_ROOT_TAGS = frozenset(
    {
        "a",
        "address",
        "article",
        "aside",
        "b",
        "blockquote",
        "body",
        "button",
        "code",
        "dd",
        "div",
        "dl",
        "dt",
        "em",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "head",
        "header",
        "hr",
        "html",
        "i",
        "img",
        "input",
        "label",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "select",
        "small",
        "span",
        "strong",
        "table",
        "tbody",
        "td",
        "textarea",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)

_HTML_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

_START_TAG_NAME_RE = re.compile(r"<([A-Za-z_][\w:.-]*)", re.UNICODE)
_END_TAG_RE = re.compile(r"</\s*([A-Za-z_][\w:.-]*)\s*>", re.UNICODE)
_ROOT_TAG_RE = re.compile(r"<([A-Za-z_][\w:.-]*)", re.UNICODE)


@dataclass(frozen=True, slots=True)
class _Candidate:
    start: int
    end: int
    format: DataFormat
    value: Any
    raw: str
    source: DataSource
    language: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class _Tag:
    start: int
    end: int
    name: str | None
    kind: Literal["start", "end", "empty", "header", "comment", "cdata"]


@dataclass(frozen=True, slots=True)
class _Fence:
    start: int
    end: int
    body: str
    info: str
    indent: int


def separate(
    text: str,
    *,
    max_input_chars: int | None = DEFAULT_MAX_INPUT_CHARS,
    max_blocks: int | None = DEFAULT_MAX_BLOCKS,
    csv_header: bool | None = None,
) -> SeparatedMessage:
    """Split a user message into text segments and structured data blocks.

    Args:
        text: Original user message.
        max_input_chars: Reject inputs longer than this many characters.
            ``None`` disables the limit.
        max_blocks: Reject messages with more structured blocks than this.
            ``None`` disables the limit.
        csv_header: CSV-only override.  ``None`` enables auto-detection,
            ``True`` treats the first row as a header, and ``False`` treats all
            rows as data.

    Returns:
        A compact :class:`SeparatedMessage` with ``text_segments``, ``parts``
        and ``data``.
    """

    if not isinstance(text, str):
        raise TypeError(f"Expected a string, got {type(text).__name__}")
    if csv_header is not None and not isinstance(csv_header, bool):
        raise TypeError("csv_header must be a bool or None")
    if max_input_chars is not None and max_input_chars <= 0:
        raise ValueError("max_input_chars must be positive or None")
    if max_blocks is not None and max_blocks <= 0:
        raise ValueError("max_blocks must be positive or None")
    if max_input_chars is not None and len(text) > max_input_chars:
        raise ValueError(f"Input is too large: {len(text)} > {max_input_chars} characters")

    fence_matches = _find_fences(text)
    fence_spans = [(fence.start, fence.end) for fence in fence_matches]

    candidates: list[_Candidate] = []
    for fence in fence_matches:
        candidate = _candidate_from_fence(fence, text, csv_header=csv_header)
        if candidate is not None:
            candidates.append(candidate)

    masked = _mask_spans(text, fence_spans)
    embedded = _find_embedded_candidates(text, masked, fence_spans)
    candidates.extend(embedded)

    candidates.sort(key=lambda item: (item.start, item.end))

    if max_blocks is not None and len(candidates) > max_blocks:
        raise ValueError(f"Too many structured blocks: {len(candidates)} > {max_blocks}")

    blocks: list[DataBlock] = []
    for index, candidate in enumerate(candidates, start=1):
        blocks.append(
            DataBlock(
                id=index,
                format=candidate.format,
                value=candidate.value,
                raw=candidate.raw,
                source=candidate.source,
                start=candidate.start,
                end=candidate.end,
                language=candidate.language,
                error=candidate.error,
            )
        )

    data = tuple(blocks)
    text_segments = _text_segments(text, data)
    parts = _message_parts(data)
    return SeparatedMessage(text_segments=text_segments, parts=parts, data=data)


def _find_fences(text: str) -> list[_Fence]:
    lines: list[tuple[int, str]] = []
    position = 0
    for line in text.splitlines(keepends=True):
        lines.append((position, line))
        position += len(line)

    fences: list[_Fence] = []
    index = 0
    while index < len(lines):
        start, line = lines[index]
        content = line.rstrip("\r\n")
        opening = _OPENING_FENCE_RE.match(content)
        if opening is None:
            index += 1
            continue

        opening_line_end = start + len(line)
        if opening_line_end >= len(text):
            index += 1
            continue

        marker = opening.group("marker")
        marker_character = marker[0]
        marker_length = len(marker)

        closing_index: int | None = None
        probe = index + 1
        while probe < len(lines):
            closing_start, closing_line = lines[probe]
            closing_content = closing_line.rstrip("\r\n")
            closing = _CLOSING_FENCE_RE.fullmatch(closing_content)
            if closing is not None:
                closing_marker = closing.group("marker")
                if closing_marker[0] == marker_character and len(closing_marker) >= marker_length:
                    closing_index = probe
                    break
            probe += 1

        if closing_index is None:
            index += 1
            continue

        closing_start, closing_line = lines[closing_index]
        closing_content = closing_line.rstrip("\r\n")
        fences.append(
            _Fence(
                start=start,
                end=closing_start + len(closing_content),
                body=text[opening_line_end:closing_start],
                info=opening.group("info").strip(),
                indent=len(opening.group("indent")),
            )
        )
        index = closing_index + 1

    return fences


def _dedent_fence_body(body: str, indent: int) -> str:
    """Remove the fence's own indentation without changing YAML semantics."""

    if indent <= 0:
        return body

    dedented: list[str] = []
    for line in body.splitlines(keepends=True):
        remove = 0
        while remove < indent and remove < len(line) and line[remove] in " \t":
            remove += 1
        dedented.append(line[remove:])
    return "".join(dedented)


def _candidate_from_fence(
    fence: _Fence,
    text: str,
    *,
    csv_header: bool | None = None,
) -> _Candidate | None:
    body = _dedent_fence_body(fence.body, fence.indent)
    if not body.strip():
        return None

    raw = body.strip()
    fence_text = text[fence.start : fence.end]
    start, end = fence.start, fence.end
    info = fence.info
    language = info.split()[0].lower() if info else ""

    if language == "json":
        value, error = _extract_json(raw)
        return _Candidate(start, end, "json", value, raw, "fenced", error=error)

    if language == "xml":
        value, error = _extract_xml(raw)
        return _Candidate(start, end, "xml", value, raw, "fenced", error=error)

    if language in {"html", "htm"}:
        value, error = _extract_html(raw)
        return _Candidate(start, end, "html", value, raw, "fenced", error=error)

    if language in {"yaml", "yml"}:
        value, error = _extract_yaml(body)
        return _Candidate(
            start,
            end,
            "yaml",
            value,
            body.strip("\r\n"),
            "fenced",
            error=error,
        )

    if language == "csv":
        value, error = _extract_csv(body, header=csv_header)
        return _Candidate(start, end, "csv", value, raw, "fenced", error=error)

    if language:
        value, error = _extract_code(fence_text, language)
        return _Candidate(
            start,
            end,
            "code",
            value,
            raw,
            "fenced",
            language=language,
            error=error,
        )

    # A fence without an info string: classify by the payload itself, then
    # fall back to a generic code block.  This is what makes ```...``` blocks
    # useful without forcing the user to write a language label.
    if raw.lstrip().startswith(("{", "[")):
        value, error = _extract_json(raw)
        if value is not None:
            return _Candidate(start, end, "json", value, raw, "fenced")

    if raw.lstrip().startswith("<"):
        markup_format, value, _ = _extract_markup_auto(raw)
        if value is not None and markup_format is not None:
            return _Candidate(start, end, markup_format, value, raw, "fenced")

    value, error = _extract_code(fence_text, "")
    return _Candidate(
        start,
        end,
        "code",
        value,
        raw,
        "fenced",
        error=error,
    )


def _json_depth_exceeded(fragment: str) -> bool:
    """Check JSON nesting before the parser can hit its recursion limit.

    The C JSON decoder raises ``RecursionError`` for very deep payloads
    instead of ``ValueError``, and the exact threshold depends on the stack
    size and platform.  A bounded pre-scan keeps the behavior deterministic.
    """

    depth = 0
    in_string = False
    escaped = False
    for character in fragment:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue

        if character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > _MAX_JSON_DEPTH:
                return True
        elif character in "]}":
            depth -= 1
    return False


def _parse_json(fragment: str) -> tuple[Any | None, str | None, bool]:
    """Return ``(value, error, too_deep)`` for a JSON fragment."""

    if _json_depth_exceeded(fragment):
        return None, f"JSON nesting exceeds {_MAX_JSON_DEPTH} levels", True
    try:
        return extract(fragment, ContentType.JSON), None, False
    except RecursionError as exc:
        # Safety net for environments with a lower stack or recursion limit.
        return None, f"JSON nesting exceeds supported depth: {exc}", True
    except ValueError as exc:
        return None, str(exc), False


def _extract_json(fragment: str) -> tuple[Any | None, str | None]:
    value, error, _ = _parse_json(fragment)
    return value, error


def _extract_xml(fragment: str) -> tuple[str | None, str | None]:
    try:
        return extract(fragment, ContentType.XML), None
    except ValueError as exc:
        return None, str(exc)


def _extract_html(fragment: str) -> tuple[str | None, str | None]:
    plain = fragment.strip()

    try:
        value = extract(fragment, ContentType.HTML)
    except ValueError as exc:
        first_error = str(exc)
    else:
        if not _html_is_truncated(value, plain):
            return value, None

        # The library's regex-based HTML strategy can stop at the first
        # matching closing tag for nested identical tags.  Its lxml-backed
        # clean strategy repairs such fragments, so try that before falling
        # back to the original payload.
        try:
            repaired = extract(
                fragment,
                ContentType.HTML,
                extractor=HTMLExtractor(clean=True),
            )
        except ValueError:
            repaired = None

        if repaired is not None and not _html_is_truncated(repaired, plain):
            return repaired, None
        return plain, None

    try:
        repaired = extract(
            fragment,
            ContentType.HTML,
            extractor=HTMLExtractor(clean=True),
        )
    except ValueError as exc:
        return None, f"{first_error}; clean repair: {exc}"

    return repaired, None


def _html_is_truncated(value: str | None, plain: str) -> bool:
    if value is None:
        return True
    value = value.strip()
    return bool(value) and len(value) < len(plain) and plain.startswith(value)


def _extract_yaml(fragment: str) -> tuple[Any | None, str | None]:
    try:
        documents = list(yaml.safe_load_all(fragment))
    except (yaml.YAMLError, RecursionError) as exc:
        return None, f"YAML parsing failed: {exc}"

    if not documents:
        return None, "YAML contains no documents"

    value = documents[0] if len(documents) == 1 else documents
    try:
        return _to_json_safe(value), None
    except (ValueError, RecursionError) as exc:
        return None, f"YAML normalisation failed: {exc}"


def _to_json_safe(
    value: Any,
    seen: set[int] | None = None,
    *,
    budget: list[int] | None = None,
    depth: int = 0,
) -> Any:
    if depth > _MAX_YAML_DEPTH:
        raise ValueError(f"nesting exceeds {_MAX_YAML_DEPTH} levels")

    if budget is None:
        budget = [_MAX_YAML_NODES]
    budget[0] -= 1
    if budget[0] < 0:
        raise ValueError(f"payload exceeds {_MAX_YAML_NODES} nodes")

    if isinstance(value, float) and not math.isfinite(value):
        if math.isnan(value):
            return "NaN"
        return "Infinity" if value > 0 else "-Infinity"

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")

    if seen is None:
        seen = set()

    if isinstance(value, dict):
        identity = id(value)
        if identity in seen:
            return "<recursive>"
        seen.add(identity)
        try:
            return {
                str(key): _to_json_safe(
                    item,
                    seen,
                    budget=budget,
                    depth=depth + 1,
                )
                for key, item in value.items()
            }
        finally:
            seen.remove(identity)

    if isinstance(value, (list, tuple, set, frozenset)):
        identity = id(value)
        if identity in seen:
            return "<recursive>"
        seen.add(identity)
        try:
            return [_to_json_safe(item, seen, budget=budget, depth=depth + 1) for item in value]
        finally:
            seen.remove(identity)

    return str(value)


def _extract_csv(
    fragment: str,
    *,
    header: bool | None = None,
) -> tuple[list[dict[str, str]] | None, str | None]:
    text = fragment.lstrip("\ufeff").strip("\r\n")
    if not text.strip():
        return None, "Cannot parse empty CSV"

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    try:
        rows = list(
            csv.reader(
                io.StringIO(text, newline=""),
                dialect=dialect,
                skipinitialspace=True,
                strict=True,
            )
        )
    except csv.Error as exc:
        return None, f"CSV parsing failed: {exc}"

    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return None, "CSV has no non-empty rows"

    try:
        has_header = csv.Sniffer().has_header(sample)
    except csv.Error:
        has_header = False

    if header is not None:
        has_header = header
    elif len(rows) < 2:
        # A single row is ambiguous and is safer to keep as data.
        has_header = False

    if has_header:
        headers = _normalise_csv_headers(rows[0])
        data_rows = rows[1:]
    else:
        headers = []
        data_rows = rows

    width = max([len(headers)] + [len(row) for row in data_rows])
    seen_headers = set(headers)
    next_index = len(headers) + 1
    while len(headers) < width:
        headers.append(_unique_header(f"column_{next_index}", seen_headers))
        next_index += 1

    records: list[dict[str, str]] = []
    for row in data_rows:
        records.append(
            {header: row[index] if index < len(row) else "" for index, header in enumerate(headers)}
        )

    return records, None


def _normalise_csv_headers(cells: list[str]) -> list[str]:
    headers: list[str] = []
    seen: set[str] = set()
    for index, cell in enumerate(cells, start=1):
        base = cell.strip() or f"column_{index}"
        headers.append(_unique_header(base, seen))
    return headers


def _unique_header(base: str, seen: set[str]) -> str:
    candidate = base
    suffix = 2
    while candidate in seen:
        candidate = f"{base}_{suffix}"
        suffix += 1
    seen.add(candidate)
    return candidate


def _extract_code(fence_text: str, language: str) -> tuple[str | None, str | None]:
    try:
        if language:
            value = extract(fence_text, ContentType.CODE, language=language)
        else:
            value = extract(fence_text, ContentType.CODE)
        return value, None
    except ValueError as exc:
        return None, str(exc)


def _extract_markup_auto(
    fragment: str,
) -> tuple[DataFormat | None, str | None, str | None]:
    if _looks_like_html(fragment):
        order: tuple[tuple[DataFormat, Callable[[str], tuple[str | None, str | None]]], ...] = (
            ("html", _extract_html),
            ("xml", _extract_xml),
        )
    else:
        order = (
            ("xml", _extract_xml),
            ("html", _extract_html),
        )

    errors: list[str] = []
    for markup_format, extractor in order:
        value, error = extractor(fragment)
        if value is not None:
            return markup_format, value, None
        if error:
            errors.append(f"{markup_format}: {error}")

    return None, None, " | ".join(errors) if errors else None


def _looks_like_html(fragment: str) -> bool:
    stripped = fragment.lstrip()
    if re.match(r"<\?xml\b", stripped, re.IGNORECASE):
        return False
    if re.match(r"<!doctype\s+html\b", stripped, re.IGNORECASE):
        return True
    match = _ROOT_TAG_RE.search(stripped)
    return bool(match and match.group(1).lower() in _HTML_ROOT_TAGS)


def _mask_spans(text: str, spans: Iterable[tuple[int, int]]) -> str:
    characters = list(text)
    for start, end in spans:
        characters[start:end] = " " * (end - start)
    return "".join(characters)


def _find_embedded_candidates(
    text: str,
    masked: str,
    fence_spans: list[tuple[int, int]],
) -> list[_Candidate]:
    candidates = _json_candidates(text, masked)
    candidates.extend(_markup_candidates(text, masked, fence_spans))
    candidates = [
        candidate
        for candidate in candidates
        if not any(
            _overlaps(candidate.start, candidate.end, start, end) for start, end in fence_spans
        )
    ]
    return _resolve_overlaps(candidates)


def _json_candidates(text: str, masked: str) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    matches = _json_matches(masked)
    cursor = 0

    while cursor < len(masked):
        object_index = masked.find("{", cursor)
        array_index = masked.find("[", cursor)
        indexes = [index for index in (object_index, array_index) if index != -1]
        if not indexes:
            break
        start = min(indexes)

        if masked[start] == "[" and _looks_like_index_access(masked, start):
            cursor = start + 1
            continue

        end = matches.get(start)
        if end is None:
            cursor = start + 1
            continue

        raw = text[start:end]
        value, _, too_deep = _parse_json(raw)
        if too_deep:
            # Do not retry nested openings: that turns a deeply nested
            # payload into a quadratic walk over its inner brackets.
            cursor = end
        elif value is not None:
            candidates.append(_Candidate(start, end, "json", value, raw, "embedded"))
            cursor = end
        else:
            cursor = start + 1

    return candidates


def _looks_like_index_access(text: str, start: int) -> bool:
    """Avoid treating ``array[0]`` or ``obj["key"]`` as JSON data."""

    if start <= 0:
        return False
    previous = text[start - 1]
    return previous.isalnum() or previous in "_$."


def _json_matches(text: str) -> dict[int, int]:
    """Map opening braces/brackets to their exclusive closing offsets.

    This is a single linear pass, unlike scanning from every opening token.
    Mismatched closers are ignored: a valid nested object can still be found
    even when its surrounding JSON-like text is invalid.
    """

    pairs = {"{": "}", "[": "]"}
    stack: list[tuple[str, int]] = []
    matches: dict[int, int] = {}
    in_string = False
    escaped = False

    for index, character in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue

        if character == '"':
            in_string = True
        elif character in pairs:
            stack.append((character, index))
        elif character in "}]" and stack and pairs[stack[-1][0]] == character:
            _, open_index = stack.pop()
            matches[open_index] = index + 1

    return matches


def _markup_candidates(
    text: str,
    masked: str,
    fence_spans: list[tuple[int, int]],
) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for start, end in _find_markup_spans(masked):
        if any(
            _overlaps(start, end, fence_start, fence_end) for fence_start, fence_end in fence_spans
        ):
            continue

        raw = text[start:end]
        markup_format, value, _ = _extract_markup_auto(raw)
        if value is None or markup_format is None:
            continue
        candidates.append(_Candidate(start, end, markup_format, value, raw, "embedded"))

    return candidates


def _find_markup_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    stack: list[str] = []
    root_start: int | None = None
    pending_prefix: tuple[int, int] | None = None

    for token in _iter_markup_tokens(text):
        if token.kind == "header":
            if not stack:
                if pending_prefix is None or text[pending_prefix[1] : token.start].strip():
                    pending_prefix = (token.start, token.end)
                else:
                    pending_prefix = (pending_prefix[0], token.end)
            continue

        if token.kind in {"comment", "cdata"}:
            continue

        if token.kind == "empty":
            if not stack:
                start = token.start
                if pending_prefix is not None and not text[pending_prefix[1] : token.start].strip():
                    start = pending_prefix[0]
                spans.append((start, token.end))
                pending_prefix = None
            continue

        if token.kind == "start":
            name = token.name
            if name is None:
                continue
            if not stack:
                start = token.start
                if pending_prefix is not None and not text[pending_prefix[1] : token.start].strip():
                    start = pending_prefix[0]
                pending_prefix = None

                # A lone void/self-closing tag is too ambiguous for embedded
                # data; fenced payloads still cover this case.
                if name in _HTML_VOID_TAGS:
                    continue
                root_start = start
                stack.append(name)
            elif name not in _HTML_VOID_TAGS:
                stack.append(name)
            continue

        if token.kind == "end":
            name = token.name
            if not stack or name is None:
                continue

            if name == stack[-1]:
                stack.pop()
            else:
                try:
                    match_index = len(stack) - 1 - stack[::-1].index(name)
                except ValueError:
                    continue
                del stack[match_index:]

            if not stack and root_start is not None:
                spans.append((root_start, token.end))
                root_start = None
                pending_prefix = None

    return spans


def _iter_markup_tokens(text: str) -> Iterable[_Tag]:
    cursor = 0
    while cursor < len(text):
        start = text.find("<", cursor)
        if start == -1:
            return
        token = _parse_markup_token(text, start)
        if token is None:
            cursor = start + 1
            continue
        yield token
        cursor = token.end


def _parse_markup_token(text: str, start: int) -> _Tag | None:
    if text.startswith("<!--", start):
        comment_end = text.find("-->", start + 4)
        if comment_end == -1:
            return None
        return _Tag(start, comment_end + 3, None, "comment")

    if text.startswith("<![CDATA[", start):
        cdata_end = text.find("]]>", start + 9)
        if cdata_end == -1:
            return None
        return _Tag(start, cdata_end + 3, None, "cdata")

    if text.startswith("<?", start):
        pi_end = text.find("?>", start + 2)
        if pi_end == -1:
            return None
        return _Tag(start, pi_end + 2, None, "header")

    if text[start : start + 9].lower() == "<!doctype":
        doctype_end = _tag_end(text, start + 9)
        if doctype_end is None:
            return None
        return _Tag(start, doctype_end, None, "header")

    if text.startswith("</", start):
        match = _END_TAG_RE.match(text, start)
        if match is None:
            return None
        return _Tag(start, match.end(), match.group(1).lower(), "end")

    match = _START_TAG_NAME_RE.match(text, start)
    if match is None:
        return None

    tag_end = _tag_end(text, match.end())
    if tag_end is None:
        return None

    inner = text[match.end() : tag_end - 1].rstrip()
    kind: Literal["start", "empty"] = "empty" if inner.endswith("/") else "start"
    return _Tag(start, tag_end, match.group(1).lower(), kind)


def _tag_end(text: str, cursor: int) -> int | None:
    quote: str | None = None
    while cursor < len(text):
        character = text[cursor]
        if quote is not None:
            if character == quote:
                quote = None
        elif character in {'"', "'"}:
            quote = character
        elif character == ">":
            return cursor + 1
        elif character == "<":
            return None
        cursor += 1
    return None


def _overlaps(first_start: int, first_end: int, second_start: int, second_end: int) -> bool:
    return first_start < second_end and second_start < first_end


def _resolve_overlaps(candidates: list[_Candidate]) -> list[_Candidate]:
    selected: list[_Candidate] = []
    ordered = sorted(candidates, key=lambda item: (item.start, -item.end))
    last_end = -1

    for candidate in ordered:
        if candidate.start < last_end:
            continue
        selected.append(candidate)
        last_end = candidate.end

    return selected


def _payload_span(text: str, block: DataBlock) -> tuple[int, int]:
    """Include surrounding inline backticks in a block's rendered span."""

    start, end = block.start, block.end
    if block.source != "embedded":
        return start, end

    left = 0
    while start - left - 1 >= 0 and text[start - left - 1] == "`":
        left += 1

    right = 0
    while end + right < len(text) and text[end + right] == "`":
        right += 1

    if left and right and left == right:
        return start - left, end + right
    return start, end


def _text_segments(
    text: str,
    blocks: tuple[DataBlock, ...],
) -> tuple[str, ...]:
    """Return text gaps around structured blocks, one per position."""

    if not blocks:
        return (text,)

    segments: list[str] = []
    cursor = 0
    for block in blocks:
        start, end = _payload_span(text, block)
        segments.append(text[cursor:start].strip())
        cursor = end
    segments.append(text[cursor:].strip())
    return tuple(segments)


def _message_parts(blocks: tuple[DataBlock, ...]) -> tuple[MessagePart, ...]:
    """Interleave text references and data references into one ordered list."""

    parts: list[MessagePart] = []
    for index, block in enumerate(blocks):
        parts.append(
            MessagePart(
                id=len(parts) + 1,
                type="text",
                text_index=index,
            )
        )
        parts.append(
            MessagePart(
                id=len(parts) + 1,
                type="data",
                data_id=block.id,
            )
        )

    parts.append(
        MessagePart(
            id=len(parts) + 1,
            type="text",
            text_index=len(blocks),
        )
    )
    return tuple(parts)
