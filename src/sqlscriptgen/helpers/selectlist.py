"""Parse and render SQL select-list fragments."""

from __future__ import annotations

from dataclasses import dataclass

from sqlscriptgen.helpers.comments import (
    expand_block_comment_token,
    extract_and_tokenize_block_comments,
    is_block_comment_token,
    is_comment_only_line,
    split_inline_comment,
)


@dataclass(frozen=True)
class ParsedSelectList:
    """Structured representation of a select-list fragment.

    Invariant: `trailing_comments` and `between_comments` have the same length
    as `items`. `between_comments[i]` stores standalone comments after item i
    and before the next item, including comments after the final item.
    """

    items: list[str]
    trailing_comments: list[str | None]
    between_comments: list[list[str]]
    header_comments: list[str]


def parse_select_list(
    sql: str,
    *,
    strip_comments: bool = True,
    preserve_comments: bool = True,
    preserve_block_newlines: bool = True,
) -> ParsedSelectList:
    """Parse a SQL select-list fragment into items and comment positions."""
    tokenized, token_map = extract_and_tokenize_block_comments(
        sql,
        preserve_newlines=preserve_block_newlines,
    )

    items: list[str] = []
    trailing_comments: list[str | None] = []
    between_comments: list[list[str]] = []
    header_comments: list[str] = []
    buffer = ""

    def add_item(expr: str, trailing_comment: str | None = None) -> None:
        cleaned = _clean_item(expr)
        if not cleaned:
            return
        items.append(cleaned)
        trailing_comments.append(trailing_comment if preserve_comments else None)
        between_comments.append([])

    def add_standalone_comment(comment: str) -> None:
        if not preserve_comments:
            return
        if items:
            between_comments[-1].append(comment)
        else:
            header_comments.append(comment)

    for raw_line in tokenized.splitlines():
        if is_block_comment_token(raw_line, token_map):
            if buffer.strip() and _expression_complete(buffer):
                add_item(buffer)
                buffer = ""
            add_standalone_comment(expand_block_comment_token(raw_line, token_map))
            continue

        code, comment = split_inline_comment(raw_line)

        if is_comment_only_line(code, comment):
            if buffer.strip() and _expression_complete(buffer):
                add_item(buffer)
                buffer = ""
            add_standalone_comment(comment or "")
            continue

        if not code.strip():
            continue

        combined = _join_code(buffer, code)
        complete_parts, remainder = _split_top_level_commas(combined)
        for part in complete_parts:
            add_item(part)

        buffer = remainder.strip()

        if comment is not None:
            if buffer.strip() and _expression_complete(buffer):
                add_item(buffer, comment)
                buffer = ""
            elif items:
                if preserve_comments:
                    trailing_comments[-1] = comment
            else:
                add_standalone_comment(comment)
        elif buffer.strip() and _expression_complete(buffer):
            add_item(buffer)
            buffer = ""

    if buffer.strip():
        add_item(buffer)

    if not strip_comments and preserve_comments:
        # This parser always separates comments from items. The flag is kept in
        # the public API so callers can use the documented signature while the
        # rendering flags control whether comments are emitted.
        pass

    return ParsedSelectList(
        items=items,
        trailing_comments=trailing_comments,
        between_comments=between_comments,
        header_comments=header_comments if preserve_comments else [],
    )


def render_select_list(
    parsed: ParsedSelectList,
    *,
    leading_comma: bool = True,
    include_header_comments: bool = True,
    include_between_comments: bool = True,
    include_trailing_comments: bool = True,
) -> str:
    """Render a parsed select-list in canonical form."""
    lines: list[str] = []

    if include_header_comments:
        lines.extend(parsed.header_comments)

    for index, item in enumerate(parsed.items):
        prefix = "," if leading_comma and index > 0 else ""
        suffix = ""
        if not leading_comma and index < len(parsed.items) - 1:
            suffix = ","

        line = f"{prefix}{item}{suffix}"
        if include_trailing_comments and parsed.trailing_comments[index]:
            line = f"{line} {parsed.trailing_comments[index]}"
        lines.append(line)

        if include_between_comments:
            lines.extend(parsed.between_comments[index])

    return "\n".join(lines)


def normalize_select_list(sql: str, *, leading_comma: bool = True) -> str:
    """Parse and immediately render a select-list fragment."""
    return render_select_list(parse_select_list(sql), leading_comma=leading_comma)


def _join_code(buffer: str, code: str) -> str:
    stripped = code.strip()
    if not buffer:
        return stripped
    return f"{buffer} {stripped}"


def _clean_item(expr: str) -> str:
    return expr.strip().strip(",").strip()


def _split_top_level_commas(text: str) -> tuple[list[str], str]:
    parts: list[str] = []
    start = 0
    state = _ScannerState()

    for idx, ch in enumerate(text):
        state.consume(text, idx)
        if ch == "," and state.is_top_level_comma_position():
            parts.append(text[start:idx])
            start = idx + 1

    return parts, text[start:]


def _expression_complete(expr: str) -> bool:
    state = _ScannerState()
    for idx, _ch in enumerate(expr):
        state.consume(expr, idx)
    return state.is_balanced()


class _ScannerState:
    def __init__(self) -> None:
        self.paren_depth = 0
        self.case_depth = 0
        self.in_single = False
        self.in_bracket = False
        self.in_double = False
        self.in_backtick = False
        self._skip_next = False

    def consume(self, text: str, idx: int) -> None:
        if self._skip_next:
            self._skip_next = False
            return

        ch = text[idx]
        nxt = text[idx + 1] if idx + 1 < len(text) else ""

        if self.in_single:
            if ch == "'" and nxt == "'":
                self._skip_next = True
                return
            if ch == "'":
                self.in_single = False
            return

        if self.in_bracket:
            if ch == "]":
                self.in_bracket = False
            return

        if self.in_double:
            if ch == '"':
                self.in_double = False
            return

        if self.in_backtick:
            if ch == "`":
                self.in_backtick = False
            return

        if ch == "'":
            self.in_single = True
            return
        if ch == "[":
            self.in_bracket = True
            return
        if ch == '"':
            self.in_double = True
            return
        if ch == "`":
            self.in_backtick = True
            return
        if ch == "(":
            self.paren_depth += 1
            return
        if ch == ")":
            self.paren_depth = max(0, self.paren_depth - 1)
            return

        if _starts_word(text, idx, "CASE"):
            self.case_depth += 1
        elif _starts_word(text, idx, "END") and self.case_depth:
            self.case_depth -= 1

    def is_top_level_comma_position(self) -> bool:
        return (
            self.paren_depth == 0
            and self.case_depth == 0
            and not self.in_single
            and not self.in_bracket
            and not self.in_double
            and not self.in_backtick
        )

    def is_balanced(self) -> bool:
        return (
            self.paren_depth == 0
            and self.case_depth == 0
            and not self.in_single
            and not self.in_bracket
            and not self.in_double
            and not self.in_backtick
        )


def _starts_word(text: str, idx: int, word: str) -> bool:
    end = idx + len(word)
    if text[idx:end].upper() != word:
        return False
    before = text[idx - 1] if idx > 0 else " "
    after = text[end] if end < len(text) else " "
    return not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_")
