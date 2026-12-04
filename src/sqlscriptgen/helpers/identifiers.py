# src/sqlscriptgen/helpers/identifiers.py
"""
identifiers.py

Helpers for working with SQL identifiers across common dialect styles.

Primary intent (for this project):
- Extract a stable "base name" from select-list items so we can build aliases using templates.
  Example:
      "[field1]"              -> "field1"
      "cc.[field3]"           -> "field3"
      '"Column Name"'         -> "Column Name"
      "`col`"                 -> "col"
      "[schema].[table].[col]"-> "col"

This is NOT a full SQL parser. It provides best-effort extraction that works well
for the select-list generator workflow.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple
import re


# -----------------------------
# Identifier style resolution
# -----------------------------

@dataclass(frozen=True)
class IdentifierStyle:
    """
    Defines how identifiers are delimited.

    Examples:
    - SQL Server: [name]
    - ANSI quoted: "name"
    - MySQL-style: `name`
    """
    open: str
    close: str


_PRESET_STYLES = {
    # Dialect-ish presets
    "sqlserver": IdentifierStyle("[", "]"),
    "snowflake": IdentifierStyle('"', '"'),
    "postgres": IdentifierStyle('"', '"'),
    "ansi": IdentifierStyle('"', '"'),
    "mysql": IdentifierStyle("`", "`"),

    # Direct style names
    "bracket": IdentifierStyle("[", "]"),
    "quoted": IdentifierStyle('"', '"'),
    "doublequote": IdentifierStyle('"', '"'),
    "backtick": IdentifierStyle("`", "`"),
}


def resolve_identifier_style(style: str | Tuple[str, str] | IdentifierStyle) -> IdentifierStyle:
    """
    Resolve an identifier style from:
    - preset name: "sqlserver", "snowflake", "quoted", "backtick", ...
    - explicit pair: ("[", "]"), ('"', '"'), ("`", "`")
    - IdentifierStyle instance

    Raises:
        ValueError if style cannot be resolved.
    """
    if isinstance(style, IdentifierStyle):
        return style

    if isinstance(style, tuple):
        if len(style) != 2:
            raise ValueError("Identifier style tuple must be (open, close).")
        return IdentifierStyle(style[0], style[1])

    key = style.strip().lower()
    if key in _PRESET_STYLES:
        return _PRESET_STYLES[key]

    raise ValueError(f"Unknown identifier style: {style!r}. Try 'sqlserver', 'quoted', 'backtick', etc.")


# -----------------------------
# Base-name extraction
# -----------------------------

_UNQUOTED_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _extract_all_delimited(expr: str, style: IdentifierStyle) -> list[str]:
    """
    Extract all delimited identifiers for a given style.
    For SQL Server, finds all occurrences of [ ... ].
    For quoted styles, finds all occurrences of " ... " (no deep escaping).
    """
    o = re.escape(style.open)
    c = re.escape(style.close)
    # Best-effort: non-greedy capture, stops at first closing delimiter.
    # This is sufficient for typical identifiers (no embedded closing delimiter).
    pattern = re.compile(o + r"(.*?)" + c)
    return pattern.findall(expr)


def extract_base_identifier_name(
    expr: str,
    *,
    input_identifier: str | Tuple[str, str] | IdentifierStyle = "sqlserver",
    which: str = "last",
) -> Optional[str]:
    """
    Extract the base identifier name from an expression.

    Typical use cases:
    - "[field1]" -> "field1"
    - "cc.[field3]" -> "field3"
    - "[schema].[table].[col]" -> "col"
    - '"Column Name"' -> "Column Name"
    - "`col`" -> "col"

    Args:
        expr:
            A single select-list item or expression.
        input_identifier:
            The delimiter style to look for. Usually "sqlserver" while working with SSMS.
        which:
            Which delimited identifier to choose when multiple are present:
            - "last" (default): pick the last delimited identifier (best for schema.table.col)
            - "first": pick the first delimited identifier

    Returns:
        The extracted identifier text without delimiters, or None if no identifier found.

    Notes / limitations:
    - This does not fully parse SQL expressions.
    - If expr has no delimiters, we attempt a conservative fallback:
        - if expr is a bare identifier like "field1", return it
        - if expr is "alias.field1", return "field1" only if both parts look like identifiers
    """
    style = resolve_identifier_style(input_identifier)
    delimited = _extract_all_delimited(expr, style)

    if delimited:
        if which == "first":
            return delimited[0].strip()
        if which == "last":
            return delimited[-1].strip()
        raise ValueError("Parameter 'which' must be 'first' or 'last'.")

    # Fallbacks for un-delimited identifiers (best-effort, conservative)
    s = expr.strip()

    # If the whole expression is a bare identifier
    if _UNQUOTED_NAME_RE.match(s):
        return s

    # If it looks like alias.column
    if "." in s:
        parts = [p.strip() for p in s.split(".") if p.strip()]
        if len(parts) == 2 and _UNQUOTED_NAME_RE.match(parts[0]) and _UNQUOTED_NAME_RE.match(parts[1]):
            return parts[1]

    return None


def make_alias_from_template(
    expr: str,
    *,
    alias_template: str,
    input_identifier: str | Tuple[str, str] | IdentifierStyle = "sqlserver",
) -> str:
    """
    Convenience helper: compute an alias using an alias template.

    Template fields:
    - {name}: base identifier name extracted from expr
    - {expr}: the original expression (provided for completeness)

    Example:
        expr="[field1]"
        alias_template="{name}_moving_avg"
        -> "field1_moving_avg"

    If the base name cannot be extracted, raises ValueError.
    """
    name = extract_base_identifier_name(expr, input_identifier=input_identifier, which="last")
    if not name:
        raise ValueError(f"Could not extract base identifier name from expression: {expr!r}")

    return alias_template.format(name=name, expr=expr)
