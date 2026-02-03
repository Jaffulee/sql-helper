# src/sqlscriptgen/transforms/aliasing.py
"""
aliasing.py

Transforms for adding / modifying aliases in SQL select-list fragments.

This module is designed to work with the select-list parsing + comment preservation
from helpers/selectlist.py, and the identifier extraction utilities from helpers/identifiers.py.

Typical workflows:
- "alias as self":
    [field1]        -> [field1] AS field1
    SUM([x])        -> SUM([x]) AS x   (best-effort; depends on extractable base name)

- "alias with template":
    [field1]        -> [field1] AS field1_moving_avg
    cc.[field3]     -> cc.[field3] AS field3_moving_avg

Important scope note:
- This is not a full SQL parser. Aliasing behavior is best-effort.
- If an expression already has an alias, you can choose to skip or overwrite.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from sqlscriptgen.helpers.selectlist import ParsedSelectList, parse_select_list, render_select_list
from sqlscriptgen.helpers.identifiers import extract_base_identifier_name


# -----------------------------
# Internal helpers
# -----------------------------

def _split_as_alias(expr: str) -> tuple[str, Optional[str]]:
    """
    Best-effort split of an expression into (lhs, alias) if it contains a top-level AS alias.

    Rules:
    - Looks for the last occurrence of ' AS ' (case-insensitive) and splits there.
    - Does not parse SQL deeply; may be fooled by 'AS' inside strings or nested constructs.
    - Good enough for many select-list workflows.

    Returns:
        (lhs, alias) where alias excludes the 'AS' keyword, or (expr, None) if no alias found.
    """
    # case-insensitive search for " AS "
    upper = expr.upper()
    token = " AS "
    idx = upper.rfind(token)
    if idx == -1:
        return expr.strip(), None

    lhs = expr[:idx].strip()
    rhs = expr[idx + len(token):].strip()
    if not rhs:
        return expr.strip(), None

    return lhs, rhs


def _build_alias_name(
    expr: str,
    *,
    alias_template: Optional[str],
    alias_suffix: str,
    input_identifier: str,
) -> str:
    """
    Compute the alias name for an expression.

    If alias_template is None:
        alias name is the extracted base identifier name + alias_suffix
    Else:
        alias name is alias_template.format(name=<base>) (then alias_suffix appended)

    Raises:
        ValueError if base name cannot be extracted.
    """
    base = extract_base_identifier_name(expr, input_identifier=input_identifier, which="last")
    if not base:
        raise ValueError(f"Could not extract base identifier name from expression: {expr!r}")

    if alias_template is None:
        name = base
    else:
        # allow both {name} and {expr} in templates
        name = alias_template.format(name=base, expr=expr)

    return f"{name}{alias_suffix}"


def _apply_alias_to_expr(
    expr: str,
    *,
    use_as_keyword: bool,
    alias_name: str,
) -> str:
    """
    Return expression aliased with the provided alias name.
    """
    if use_as_keyword:
        return f"{expr} AS {alias_name}"
    return f"{expr} {alias_name}"


# -----------------------------
# Public API (string in -> string out)
# -----------------------------

def alias_select_list(
    sql: str,
    *,
    input_identifier: str = "sqlserver",
    alias_template: Optional[str] = None,
    alias_suffix: str = "",
    use_as_keyword: bool = True,
    overwrite_existing: bool = False,
    strip_comments: bool = True,
    preserve_comments: bool = True,
    preserve_block_newlines: bool = True,
    leading_comma: bool = True,
) -> str:
    """
    Add aliases to each item in a select-list fragment.

    Args:
        sql:
            Raw select-list fragment (may include messy whitespace and comments).
        input_identifier:
            Identifier style used to extract base names (e.g., 'sqlserver', 'quoted', 'backtick').
        alias_template:
            Template for alias name. If None, alias-as-self is used (base name).
            Template can use:
              - {name}: extracted base identifier name
              - {expr}: original expression
            Example: "{name}_moving_avg"
        alias_suffix:
            Additional suffix appended after alias_template/base name.
            Example: "_moving_avg"
        use_as_keyword:
            If True, emit "AS". If False, emit space aliasing.
        overwrite_existing:
            If False, items that already contain a top-level "AS <alias>" are left unchanged.
            If True, their alias is replaced.
        strip_comments / preserve_comments / preserve_block_newlines:
            Passed through to parse_select_list.
        leading_comma:
            Passed through to render_select_list.

    Returns:
        Canonically rendered select-list string with aliases applied.
    """
    parsed = parse_select_list(
        sql,
        strip_comments=strip_comments,
        preserve_comments=preserve_comments,
        preserve_block_newlines=preserve_block_newlines,
    )

    new_items: list[str] = []

    for item in parsed.items:
        lhs, existing_alias = _split_as_alias(item)

        if existing_alias is not None and not overwrite_existing:
            new_items.append(item)
            continue

        # When overwriting, alias should be computed from the LHS (not the existing alias)
        source_expr = lhs if existing_alias is not None else item

        alias_name = _build_alias_name(
            source_expr,
            alias_template=alias_template,
            alias_suffix=alias_suffix,
            input_identifier=input_identifier,
        )

        # Preserve original expression text (including any pre-existing alias if overwriting? no)
        aliased_expr = _apply_alias_to_expr(lhs if existing_alias is not None else item, use_as_keyword=use_as_keyword, alias_name=alias_name)
        new_items.append(aliased_expr)

    parsed2 = replace(parsed, items=new_items)
    return render_select_list(parsed2, leading_comma=leading_comma)


def alias_as_self(
    sql: str,
    *,
    input_identifier: str = "sqlserver",
    alias_suffix: str = "",
    use_as_keyword: bool = True,
    overwrite_existing: bool = False,
    strip_comments: bool = True,
    preserve_comments: bool = True,
    preserve_block_newlines: bool = True,
    leading_comma: bool = True,
) -> str:
    """
    Convenience wrapper for alias-as-self (base name) + optional suffix.
    """
    return alias_select_list(
        sql,
        input_identifier=input_identifier,
        alias_template=None,
        alias_suffix=alias_suffix,
        use_as_keyword=use_as_keyword,
        overwrite_existing=overwrite_existing,
        strip_comments=strip_comments,
        preserve_comments=preserve_comments,
        preserve_block_newlines=preserve_block_newlines,
        leading_comma=leading_comma,
    )


def alias_with_template(
    sql: str,
    *,
    alias_template: str,
    input_identifier: str = "sqlserver",
    use_as_keyword: bool = True,
    overwrite_existing: bool = False,
    strip_comments: bool = True,
    preserve_comments: bool = True,
    preserve_block_newlines: bool = True,
    leading_comma: bool = True,
) -> str:
    """
    Convenience wrapper for aliasing with a template (e.g. "{name}_moving_avg").
    """
    return alias_select_list(
        sql,
        input_identifier=input_identifier,
        alias_template=alias_template,
        alias_suffix="",
        use_as_keyword=use_as_keyword,
        overwrite_existing=overwrite_existing,
        strip_comments=strip_comments,
        preserve_comments=preserve_comments,
        preserve_block_newlines=preserve_block_newlines,
        leading_comma=leading_comma,
    )


# -----------------------------
# Dev testing
# -----------------------------

if __name__ == "__main__":
    TEST_CASE = r"""/* Header comment */
--pre comment
			[field1]
	,[field2]
		,    [field3] -- comment here for field3

		--comment here for context before field4
,          [field4] -- more comment 
, [field5] --[field6],
/* Middle comment */
	--,[field7]

	,   [field8],
    [field9],
    [field10]
    -- post comment
    /* post comment block
    test
    for
    multiple
    lines
    */"""

    print("---- ALIAS AS SELF ----")
    print(alias_as_self(TEST_CASE, input_identifier="sqlserver", use_as_keyword=True))

    print("\n---- ALIAS WITH TEMPLATE ----")
    print(alias_with_template(TEST_CASE, alias_template="{name}_moving_avg", input_identifier="sqlserver"))

    print("\n---- OVERWRITE EXISTING (demo) ----")
    demo = "[field1] AS old_alias,\n[field2]"
    print(alias_select_list(demo, overwrite_existing=True, alias_template="{name}_new"))
