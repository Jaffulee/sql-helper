"""Low-level SQL comment helpers.

These functions intentionally avoid select-list placement policy. They only
identify comments while respecting the quoting forms this project supports.
"""

from __future__ import annotations

BLOCK_COMMENT_PREFIX = "__SQLSCRIPTGEN_BLOCK_COMMENT_"


def find_line_comment_start(line: str) -> int | None:
    """Return the index of a line comment marker outside supported quotes."""
    in_single = False
    in_bracket = False
    in_double = False
    in_backtick = False
    i = 0

    while i < len(line):
        ch = line[i]
        nxt = line[i + 1] if i + 1 < len(line) else ""

        if in_single:
            if ch == "'" and nxt == "'":
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue

        if in_bracket:
            if ch == "]":
                in_bracket = False
            i += 1
            continue

        if in_double:
            if ch == '"':
                in_double = False
            i += 1
            continue

        if in_backtick:
            if ch == "`":
                in_backtick = False
            i += 1
            continue

        if ch == "-" and nxt == "-":
            return i
        if ch == "'":
            in_single = True
        elif ch == "[":
            in_bracket = True
        elif ch == '"':
            in_double = True
        elif ch == "`":
            in_backtick = True
        i += 1

    return None


def split_inline_comment(line: str) -> tuple[str, str | None]:
    """Split a line into code and trailing line comment."""
    idx = find_line_comment_start(line)
    if idx is None:
        return line.rstrip(), None
    return line[:idx].rstrip(), line[idx:].rstrip()


def is_comment_only_line(code: str, comment: str | None) -> bool:
    """Return True when the line contains only a line comment."""
    return comment is not None and not code.strip()


def extract_and_tokenize_block_comments(
    sql: str,
    preserve_newlines: bool = True,
) -> tuple[str, dict[str, str]]:
    """Replace block comments outside supported quotes with sentinel tokens."""
    token_map: dict[str, str] = {}
    output: list[str] = []
    in_single = False
    in_bracket = False
    in_double = False
    in_backtick = False
    i = 0
    token_number = 0

    while i < len(sql):
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""

        if in_single:
            output.append(ch)
            if ch == "'" and nxt == "'":
                output.append(nxt)
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue

        if in_bracket:
            output.append(ch)
            if ch == "]":
                in_bracket = False
            i += 1
            continue

        if in_double:
            output.append(ch)
            if ch == '"':
                in_double = False
            i += 1
            continue

        if in_backtick:
            output.append(ch)
            if ch == "`":
                in_backtick = False
            i += 1
            continue

        if ch == "/" and nxt == "*":
            end = sql.find("*/", i + 2)
            if end == -1:
                end = len(sql) - 2
            comment = sql[i : end + 2]
            token = f"{BLOCK_COMMENT_PREFIX}{token_number}__"
            token_number += 1
            token_map[token] = comment
            output.append(token)
            if preserve_newlines:
                output.append("\n" * comment.count("\n"))
            i = end + 2
            continue

        if ch == "'":
            in_single = True
        elif ch == "[":
            in_bracket = True
        elif ch == '"':
            in_double = True
        elif ch == "`":
            in_backtick = True

        output.append(ch)
        i += 1

    return "".join(output), token_map


def is_block_comment_token(line: str, token_map: dict[str, str]) -> bool:
    """Return True when a stripped line is exactly one block-comment token."""
    return line.strip() in token_map


def expand_block_comment_token(line: str, token_map: dict[str, str]) -> str:
    """Expand a stripped token line back to the original block comment."""
    stripped = line.strip()
    return token_map.get(stripped, line)
