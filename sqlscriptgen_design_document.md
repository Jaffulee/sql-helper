# SQL Helper / `sqlscriptgen` Design Document

## 1. Project purpose

`sqlscriptgen` is a Python utility package for generating, transforming, and normalising SQL snippets, especially long SQL `SELECT` lists used in Microsoft SQL Server workflows.

The project began as a collection of standalone scripts for repetitive SQL-writing tasks. The goal of the package is to consolidate those scripts into a small, composable toolkit that can handle realistic, messy SQL snippets while remaining deliberately scoped.

The package is **not** intended to be a full SQL parser or general-purpose SQL formatter. Instead, it focuses on a practical workflow:

1. Start with a messy select-list or field-list fragment.
2. Strip or preserve comments safely.
3. Split the fragment into logical field/expression items.
4. Apply transformations or generators at scale.
5. Re-render a paste-ready SQL fragment.

Example target workflow:

```sql
[field1]
,[field2]
,[field3] -- important note
```

can become:

```sql
AVG(CONVERT(float,[field1])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field1_moving_avg
,AVG(CONVERT(float,[field2])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field2_moving_avg
,AVG(CONVERT(float,[field3])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field3_moving_avg -- important note
```

The central design principle is:

> Parse once into structured select-list items, transform only the code items, then render comments back in stable positions.

### Design guardrails

The package should optimise for predictable, conservative transformations rather than perfect SQL formatting.

Core guardrails:

- Treat the input as a select-list fragment, not a whole SQL document.
- Prefer canonical output over exact whitespace preservation.
- Preserve comment intent, but do not promise byte-for-byte layout round-tripping.
- Keep low-level parsing helpers policy-free; placement rules belong in `selectlist.py`.
- Make transform functions string-in/string-out so they remain easy to use from scripts and notebooks.
- Keep the structured `ParsedSelectList` API available for advanced workflows and tests.
- Fail clearly when an alias/name cannot be inferred instead of silently generating misleading SQL.
- Avoid dialect conversion beyond explicit identifier quoting options until there is a real dialect abstraction.

The main implementation risk is parsing more SQL than the project intends to support. The parser should be robust for common select-list expressions such as functions, nested parentheses, bracketed identifiers, quoted strings, `CASE` expressions, and window functions, but it should not grow into a general SQL AST.

---

## 2. Repository structure

Current planned structure:

```text
sql-helper/
├─ examples/
├─ pyproject.toml
├─ README.md
├─ src/
│  ├─ sqlscriptgen/
│  │  ├─ __init__.py
│  │  ├─ examples/
│  │  │  ├─ complicated_query_workflow.py
│  │  │  └─ __init__.py
│  │  ├─ generators/
│  │  │  ├─ checksum.py
│  │  │  ├─ derived.py
│  │  │  ├─ merge.py
│  │  │  ├─ select_from_headers.py
│  │  │  └─ __init__.py
│  │  ├─ helpers/
│  │  │  ├─ comments.py
│  │  │  ├─ identifiers.py
│  │  │  ├─ selectlist.py
│  │  │  ├─ templates.py
│  │  │  └─ __init__.py
│  │  ├─ metadata/
│  │  │  ├─ metadata.py
│  │  │  └─ __init__.py
│  │  ├─ transforms/
│  │  │  ├─ affix.py
│  │  │  ├─ aliasing.py
│  │  │  ├─ casting.py
│  │  │  ├─ insertions.py
│  │  │  └─ __init__.py
│  └─ sqlscriptgen_archive/
│     ├─ Creation/
│     └─ Exploration/
└─ tests/
   ├─ test_comments.py
   ├─ test_selectlist.py
   └─ test_transforms_smoke.py
```

### Notes

- `src/sqlscriptgen/` is the real package.
- `src/sqlscriptgen_archive/` preserves the original scripts for provenance and comparison.
- `examples/` and `src/sqlscriptgen/examples/` can both exist, but the package-internal example is useful for import-based demonstration.
- `tests/` should contain repeatable `pytest` tests.
- Each module may include a small `if __name__ == "__main__":` dev block for manual testing.

---

## 3. Package layers

The package has four main layers.

### 3.1 Helpers

Helpers provide reusable building blocks. They do not generally produce final SQL by themselves, except for `selectlist.py` rendering.

| Module | Role |
|---|---|
| `helpers/comments.py` | Low-level comment tokenisation and inline comment splitting |
| `helpers/selectlist.py` | Parse/render select-list fragments with comment preservation |
| `helpers/identifiers.py` | Identifier style presets, name extraction, future output quoting |
| `helpers/templates.py` | Consistent `{expr}` / `{name}` template formatting |

### 3.2 Transforms

Transforms take a select-list fragment and return another select-list fragment.

| Module | Role |
|---|---|
| `transforms/aliasing.py` | Add aliases, alias-as-self, alias by template |
| `transforms/affix.py` | Add prefix/suffix text to each item |
| `transforms/casting.py` | Wrap items in `CONVERT(...)` or equivalent |
| `transforms/insertions.py` | Insert text before `AS`, or other positional insertions |

### 3.3 Generators

Generators produce larger SQL fragments or generated select lists.

| Module | Role |
|---|---|
| `generators/derived.py` | General derived-column generator using templates |
| `generators/merge.py` | Generate `Target.col = Source.col` merge update blocks |
| `generators/checksum.py` | Generate checksum expressions |
| `generators/select_from_headers.py` | Excel/tab-delimited headers to SQL select statement |

### 3.4 Metadata

Metadata tools are dialect-specific utility query generators.

| Module | Role |
|---|---|
| `metadata/metadata.py` | SQL Server object-definition query generation |

This may later become:

```text
metadata/sqlserver.py
metadata/snowflake.py
```

---

## 4. Core data model: `ParsedSelectList`

The most important internal structure is `ParsedSelectList`, defined in `helpers/selectlist.py`.

Conceptual shape:

```python
@dataclass
class ParsedSelectList:
    items: list[str]
    trailing_comments: list[str | None]
    between_comments: list[list[str]]
    header_comments: list[str]
```

### Fields

#### `items`

Clean select-list expressions with comments removed.

Example:

```python
[
    "[field1]",
    "[field2]",
    "[field3]",
]
```

#### `trailing_comments`

Inline comments associated with each item.

Input:

```sql
[field3] -- comment here
```

becomes:

```python
items[2] = "[field3]"
trailing_comments[2] = "-- comment here"
```

#### `between_comments`

Standalone comments that occur after item `i` and before item `i + 1`.

This includes:

- standalone `-- ...` lines
- block comments `/* ... */`
- commented-out fields such as `--,[field7]`
- post-list comments after the last item

If a comment appears after the last item, it is stored in `between_comments[-1]`.

#### `header_comments`

Standalone comments before the first item.

---

## 5. Comment-handling design

Comment handling is split across two modules.

### 5.1 `helpers/comments.py`

This module is low-level and policy-free.

It should answer questions like:

- Where does a `--` comment begin?
- Is this line a comment-only line?
- Can block comments be replaced by sentinel tokens?

It should **not** decide whether a comment belongs to a header, a previous item, or the next item. That is select-list-specific logic and belongs in `selectlist.py`.

Key functions:

```python
extract_and_tokenize_block_comments(sql, preserve_newlines=True)
find_line_comment_start(line)
split_inline_comment(line)
is_comment_only_line(code, comment)
is_block_comment_token(line, token_map)
expand_block_comment_token(line, token_map)
```

### 5.2 `helpers/selectlist.py`

This module decides comment placement.

Main kwargs:

```python
parse_select_list(
    sql,
    *,
    strip_comments=True,
    preserve_comments=True,
    preserve_block_newlines=True,
)
```

Rendering kwargs:

```python
render_select_list(
    parsed,
    *,
    leading_comma=True,
    include_header_comments=True,
    include_between_comments=True,
    include_trailing_comments=True,
)
```

### 5.3 Comment-placement rules

When parsing top-to-bottom:

1. Block comments are replaced by sentinel tokens so their location is preserved.
2. A block comment before the first item becomes `header_comments`.
3. A block comment after item `i` becomes `between_comments[i]`.
4. A `--` comment-only line before the first item becomes `header_comments`.
5. A `--` comment-only line after item `i` becomes `between_comments[i]`.
6. An inline `--` comment on a code line becomes `trailing_comments[i]` for the last item on that line.
7. Commented-out fields remain comments and do not become items.

This means:

```sql
[field5] --[field6],
--,[field7]
,[field8]
```

parses as:

```python
items = ["[field5]", "[field8]"]
trailing_comments[0] = "--[field6],"
between_comments[0] = ["--,[field7]"]
```

---

## 6. Generic stress-test input

The following test case is the current canonical stress test for parsing, comments, and rendering:

```python
TEST_CASE = r"""/* Here is some comment context that I 
left in
test code
EXEC stored_proc1 -- highlight this and click run
more text context */
--pre comment
			[field1]
	,[field2]
		,    [field3] -- comment here for field3

		--comment here for context before field4
,          [field4] -- more comment 
, [field5] --[field6],
/* Here is some more comment context that I 
left in
test code
EXEC stored_proc1 -- highlight this and click run
SELECT COUNT([field6]) FROM table
more text context */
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
```

Expected item extraction:

```python
[
    "[field1]",
    "[field2]",
    "[field3]",
    "[field4]",
    "[field5]",
    "[field8]",
    "[field9]",
    "[field10]",
]
```

Expected behaviour:

- top block comment and `--pre comment` are header comments
- `[field3]` keeps its trailing comment
- standalone context comment before `[field4]` stays between `[field3]` and `[field4]`
- `[field5] --[field6],` does not create `[field6]`
- `--,[field7]` does not create `[field7]`
- the second block comment stays between `[field5]` and `[field8]`
- post comments stay after `[field10]`

---

## 7. Identifier design

Identifier logic lives in `helpers/identifiers.py`.

### 7.1 Supported input styles

Identifier styles are resolved from presets or quote pairs.

| Preset | Output | Notes |
|---|---|---|
| `sqlserver` | `[name]` | SQL Server / T-SQL style |
| `bracket` | `[name]` | Alias of `sqlserver` style |
| `quoted` | `"name"` | ANSI-style double quote |
| `ansi` | `"name"` | Alias of `quoted` |
| `snowflake` | `"name"` | Friendly alias; same quote style, with case-sensitivity caveat |
| `postgres` | `"name"` | Same quote style |
| `backtick` | `` `name` `` | MySQL / BigQuery style |
| `mysql` | `` `name` `` | Same quote style |

The helper supports:

```python
resolve_identifier_style("sqlserver")
resolve_identifier_style("quoted")
resolve_identifier_style(("[", "]"))
```

### 7.2 Base-name extraction

The key public function is:

```python
extract_base_identifier_name(
    expr,
    *,
    input_identifier="sqlserver",
    which="last",
)
```

Examples:

```python
"[field1]"               -> "field1"
"cc.[field3]"            -> "field3"
"[schema].[table].[col]" -> "col"
'"Column Name"'          -> "Column Name"
"`col`"                  -> "col"
```

`which="last"` is the default because it works best for qualified identifiers.

### 7.3 Strict extraction

A future or current optional kwarg may be used:

```python
strict: bool = False
```

If `strict=False`, the function may fall back to unquoted identifiers:

```python
plain_col   -> plain_col
t.plain_col -> plain_col
```

If `strict=True`, only the requested delimited style is recognised.

### 7.4 Output identifier style

Output identifier style is planned but not yet fully wired across transforms.

Likely helpers:

```python
quote_identifier(name, style="sqlserver")
rewrite_identifier_delimiters(
    expr,
    *,
    input_identifier="sqlserver",
    output_identifier="quoted",
)
```

Planned examples:

```python
quote_identifier("field1", style="sqlserver") -> "[field1]"
quote_identifier("field1", style="quoted")    -> '"field1"'
rewrite_identifier_delimiters("cc.[field1]", input_identifier="sqlserver", output_identifier="quoted")
# -> cc."field1"
```

Default behaviour should be conservative:

```python
output_identifier=None
```

meaning “preserve existing identifier delimiters unless explicitly requested.”

---

## 8. Template design

`helpers/templates.py` is a planned small glue module.

Its purpose is to avoid duplicated `.format(...)` and identifier extraction logic across transforms and generators.

### 8.1 Expression templates

Expression templates use:

- `{expr}`: the full current select-list item
- `{name}`: the extracted base identifier name

Example:

```python
template = "AVG(CONVERT(float,{expr})) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)"
```

Applied to:

```sql
[field1]
```

produces:

```sql
AVG(CONVERT(float,[field1])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
```

### 8.2 Alias templates

Alias templates usually use `{name}`.

Example:

```python
alias_template = "{name}_moving_avg"
```

Applied to `[field1]` produces:

```sql
field1_moving_avg
```

### 8.3 Planned functions

```python
apply_expression_template(
    expr: str,
    *,
    template: str,
    input_identifier="sqlserver",
) -> str

apply_alias_template(
    expr: str,
    *,
    alias_template: str,
    input_identifier="sqlserver",
) -> str

apply_templates_to_items(
    items: list[str],
    *,
    expression_template: str,
    alias_template: str | None = None,
    input_identifier="sqlserver",
) -> list[str]
```

---

## 9. Transform modules

Transforms generally follow this pattern:

1. Parse raw SQL with `parse_select_list(...)`.
2. Modify `parsed.items`.
3. Render with `render_select_list(...)`.

Common kwargs:

```python
strip_comments=True
preserve_comments=True
preserve_block_newlines=True
leading_comma=True
input_identifier="sqlserver"
output_identifier=None  # planned
```

### 9.1 `transforms/aliasing.py`

Implemented or planned functions:

```python
alias_select_list(...)
alias_as_self(...)
alias_with_template(...)
```

Use cases:

```sql
[field1]
,[field2]
```

becomes:

```sql
[field1] AS field1
,[field2] AS field2
```

or:

```sql
[field1] AS field1_moving_avg
,[field2] AS field2_moving_avg
```

Options:

- `alias_template`
- `alias_suffix`
- `use_as_keyword=True`
- `overwrite_existing=False`
- `input_identifier="sqlserver"`

Legacy scripts replaced:

- `realias_as_self.py`
- `realias_as_self_without_as.py` after fixing missing separator

### 9.2 `transforms/affix.py`

Planned unified replacement for prefix/suffix scripts.

Main function:

```python
add_affix(
    sql,
    *,
    text: str,
    position: "start" | "end",
    dot: bool = False,
    ...
)
```

Examples:

```python
add_affix(sql, text="Target", position="start", dot=True)
# [field1] -> Target.[field1]

add_affix(sql, text=") AS Alias_Placeholder", position="end")
# [field1] -> [field1]) AS Alias_Placeholder
```

Legacy scripts replaced:

- `prefix_creator.py`
- `prefix_creator_literal_no_dot.py`
- `prefix_creator_literal_no_dot_v2.py`
- `suffix_creator.py`

`prefix_creator_literal_no_dot_v2.py` remains useful as a reference for optional preserve-layout behaviour, but canonical item-based formatting is likely the default.

### 9.3 `transforms/insertions.py`

Planned replacement for `suffix_creator_before_as.py`.

Main function:

```python
insert_before_as(sql, *, text: str, ...)
```

Example:

```sql
SUM([value]) AS value
```

with text:

```sql
 / 1000
```

becomes:

```sql
SUM([value]) / 1000 AS value
```

### 9.4 `transforms/casting.py`

Planned replacement for `convert_all_fields.py`.

Main function:

```python
convert_fields(
    sql,
    *,
    dtype: str,
    function: str = "CONVERT",
    ...
)
```

Initial SQL Server style:

```sql
[field1]
```

becomes:

```sql
CONVERT(decimal(16,5),[field1])
```

Later enhancements:

- `TRY_CONVERT`
- skip already converted fields
- dialect-specific casting forms such as `CAST(expr AS type)`

---

## 10. Generator modules

Generators create new blocks rather than simple in-place transforms.

### 10.1 `generators/derived.py`

This is the most important generator for complex workflows.

It replaces:

- `function_on_self_thrice.py`
- `function_on_self_twice.py`
- `function_on_self_thrice_one_off.py`

Planned function:

```python
derived_columns(
    sql,
    *,
    expression_template: str,
    alias_template: str | None = None,
    input_identifier="sqlserver",
    strip_comments=True,
    preserve_comments=True,
    leading_comma=True,
) -> str
```

Example:

```python
derived_columns(
    sql,
    expression_template="AVG(CONVERT(float,{expr})) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)",
    alias_template="{name}_moving_avg",
)
```

Input:

```sql
[field1]
,[field2]
```

Output:

```sql
AVG(CONVERT(float,[field1])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field1_moving_avg
,AVG(CONVERT(float,[field2])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field2_moving_avg
```

### 10.2 `generators/merge.py`

Replacement for `merge_update_equality_prefix.py`.

Planned function:

```python
merge_update_set(
    sql,
    *,
    target_alias="Target",
    source_alias="Source",
    ...
) -> str
```

Input:

```sql
[field1]
,[field2]
```

Output:

```sql
Target.[field1] = Source.[field1]
,Target.[field2] = Source.[field2]
```

### 10.3 `generators/checksum.py`

Replacement for `checksum_creator.py`.

Planned function:

```python
checksum_expression(
    sql,
    *,
    algorithm="SHA2_256",
    alias="CheckSum",
    cast="[varbinary](max)",
    ...
) -> str
```

Output:

```sql
(hashbytes('SHA2_256',concat(
CONVERT([varbinary](max),[field1]),
CONVERT([varbinary](max),[field2]),
CONVERT([varbinary](max),[field3])
))) AS CheckSum
```

Accepted documented edge cases:

- NULLs are treated according to SQL Server `CONCAT`/conversion behaviour.
- Concatenation collisions are accepted by design because field choice is intentional.
- Comment preservation is less directly mappable because checksum output is one expression rather than one item per field.

### 10.4 `generators/select_from_headers.py`

Replacement for `select_excel_field_names.py`.

Planned function:

```python
select_from_excel_headers(
    text,
    *,
    delimiter="\t",
    identifier="quoted",
    from_clause="FROM [path].[to].[object]",
    terminator=";",
) -> str
```

Input copied from Excel:

```text
Column1	Column2	Column3
```

Output:

```sql
SELECT
"Column1",
"Column2",
"Column3"
FROM [path].[to].[object]
;
```

The mixed quoting in the original script should later be made consistent through identifier style options.

---

## 11. Metadata module

### 11.1 `metadata/metadata.py`

Replacement for `ob_definition.py`.

This is SQL Server-specific.

Planned function:

```python
object_definition_query(object_name: str) -> str
```

Correct SQL Server output should quote the object name as a string literal:

```sql
SELECT OBJECT_DEFINITION(OBJECT_ID('schema.object')) AS ObjectDefinition;
```

The original script likely needs correction unless the user manually typed quotes.

This tool does not belong in select-list transforms. It is a metadata/introspection query generator.

---

## 12. Legacy script classification

### 12.1 Keep as core concepts

| Legacy script | New home | Notes |
|---|---|---|
| `checksum_creator.py` | `generators/checksum.py` | Keep concept; document accepted edge cases |
| `convert_all_fields.py` | `transforms/casting.py` | Keep concept |
| `merge_update_equality_prefix.py` | `generators/merge.py` | Keep concept |
| `realias_as_self.py` | `transforms/aliasing.py` | Keep concept |
| `select_excel_field_names.py` | `generators/select_from_headers.py` | Keep concept |
| `suffix_creator.py` | `transforms/affix.py` | Merge with prefix |
| `suffix_creator_before_as.py` | `transforms/insertions.py` | Keep concept, rename clearly |
| `prefix_creator_literal_no_dot_v2.py` | `transforms/affix.py` | Best preserve-layout reference |
| `function_on_self_thrice.py` | `generators/derived.py` | Keep concept as generic templater |
| `ob_definition.py` | `metadata/metadata.py` | Keep concept; SQL Server-specific |

### 12.2 Merge or drop later

| Legacy script | Status | Reason |
|---|---|---|
| `function_on_self_twice.py` | Drop/merge | Special case of generic templater |
| `function_on_self_thrice_one_off.py` | Drop/merge | Hard-coded instance of generic templater |
| `prefix_creator.py` | Drop/merge | Covered by affix with `position="start"`, `dot=True` |
| `prefix_creator_literal_no_dot.py` | Drop/merge | Covered by affix with `position="start"`, `dot=False` |
| `realias_as_self_without_as.py` | Fix/merge | Missing separator; becomes `use_as_keyword=False` |
| `sql_comma_newliner.py` | Drop | Too naïve; replaced by select-list normalizer |
| `sql_newline_cleaner.py` | Drop | Broken and unsafe as general formatter |

---

## 13. Standard kwargs across package

For most public transform/generator functions:

```python
strip_comments: bool = True
preserve_comments: bool = True
preserve_block_newlines: bool = True
leading_comma: bool = True
input_identifier: str | tuple[str, str] = "sqlserver"
output_identifier: str | tuple[str, str] | None = None  # planned
```

Not every function needs every kwarg, but naming should be consistent.

### Comment kwargs

- `strip_comments=True`: comments are removed before transformation.
- `preserve_comments=True`: comments are stored and rendered back.
- `preserve_block_newlines=True`: block-comment removal keeps rough line positioning.

### Formatting kwargs

- `leading_comma=True`: render as:

```sql
item1
,item2
,item3
```

### Identifier kwargs

- `input_identifier`: how to read identifiers for name extraction.
- `output_identifier`: future option for rewriting identifier delimiters.

---

## 14. Test strategy

Tests should be written as `pytest` tests and should protect the parser contract before broadening the transform/generator surface.

The test suite has three priorities:

1. Prove that messy select-list fragments are parsed into the right items.
2. Prove that comments are preserved in stable, intentional positions.
3. Prove that transforms and generators only modify real code items.

Manual `if __name__ == "__main__":` blocks are useful for local experiments, but they are not a substitute for repeatable tests.

### 14.1 Test layout

Planned test files:

```text
tests/
|-- conftest.py
|-- fixtures/
|   |-- selectlists.py
|   `-- expected_outputs.py
|-- test_comments.py
|-- test_selectlist_parse.py
|-- test_selectlist_render.py
|-- test_identifiers.py
|-- test_templates.py
|-- test_transforms_aliasing.py
|-- test_transforms_affix.py
|-- test_transforms_casting.py
|-- test_transforms_insertions.py
|-- test_generators_derived.py
|-- test_generators_merge.py
|-- test_generators_checksum.py
|-- test_generators_select_from_headers.py
|-- test_metadata.py
`-- test_public_api.py
```

Use fixture modules for long SQL examples so individual tests stay readable.

### 14.2 Core fixtures

The canonical stress test from section 6 should become a named fixture, for example `MESSY_SELECT_LIST`.

Expected parsed items:

```python
[
    "[field1]",
    "[field2]",
    "[field3]",
    "[field4]",
    "[field5]",
    "[field8]",
    "[field9]",
    "[field10]",
]
```

Additional reusable fixtures should cover:

- simple one-item select lists
- trailing-comma and no-trailing-comma variants
- leading-comma and standard comma-at-end variants
- nested functions with commas
- `CASE WHEN ... THEN ... ELSE ... END` expressions
- window functions with `OVER (...)`
- string literals containing commas
- string literals containing `--` and `/* ... */`-like text
- bracketed, quoted, backtick, and plain identifiers
- pre-aliased expressions
- comment-only input
- empty and whitespace-only input

### 14.3 `test_comments.py`

Scope: low-level comment detection only.

Test cases:

- `find_line_comment_start` finds `--` outside simple code.
- `find_line_comment_start` ignores `--` inside single-quoted strings.
- `find_line_comment_start` handles escaped SQL single quotes such as `'can''t -- comment'`.
- `split_inline_comment` returns `(code, comment)` for `[field] -- note`.
- `split_inline_comment` returns no comment for `[field]` without inline comment.
- comment-only lines such as `-- note` are detected.
- commented-out fields such as `--,[field7]` are treated as comments, not code.
- block comments can be tokenized and expanded without losing their original text.
- block comment tokenization preserves rough line count when `preserve_newlines=True`.

### 14.4 `test_selectlist_parse.py`

Scope: convert raw select-list fragments into `ParsedSelectList`.

Test cases:

- parses a simple list into clean `items`.
- supports both leading-comma and trailing-comma input styles.
- ignores blank lines.
- parses nested function calls containing commas, such as `COALESCE([a], [b])`.
- parses decimal/type expressions containing commas, such as `CONVERT(decimal(16,5), [value])`.
- parses `CASE` expressions as one item even when spread over multiple lines.
- parses window functions with `OVER (ORDER BY ... ROWS BETWEEN ...)`.
- preserves inline comments as `trailing_comments`.
- places pre-list comments in `header_comments`.
- places standalone comments between items in `between_comments`.
- places post-list comments after the final item.
- does not turn commented-out fields into items.
- canonical stress-test input extracts exactly the expected items.

### 14.5 `test_selectlist_render.py`

Scope: render `ParsedSelectList` back into SQL.

Test cases:

- renders with `leading_comma=True` as:

```sql
[field1]
,[field2]
,[field3]
```

- renders with `leading_comma=False` as:

```sql
[field1],
[field2],
[field3]
```

- includes or excludes header comments using `include_header_comments`.
- includes or excludes between comments using `include_between_comments`.
- includes or excludes trailing comments using `include_trailing_comments`.
- renders post-list comments after the last item.
- round-trips the canonical stress-test semantically: parse, render, parse again, and compare structured fields.
- renders empty input as an empty string.

### 14.6 `test_identifiers.py`

Scope: identifier style resolution and base-name extraction.

Test cases:

- resolves `sqlserver` and `bracket` to `[`, `]`.
- resolves `quoted`, `ansi`, `snowflake`, and `postgres` to `"`, `"`.
- resolves `backtick` and `mysql` to `` ` ` ``.
- accepts explicit quote-pair tuples.
- extracts `field1` from `[field1]`.
- extracts `field3` from `cc.[field3]`.
- extracts `col` from `[schema].[table].[col]`.
- extracts `Column Name` from `"Column Name"`.
- extracts plain identifiers when `strict=False`.
- returns `None` or raises a documented exception when strict extraction fails.
- quotes names with `quote_identifier`.
- rewrites delimiters only when `output_identifier` is explicitly requested.

### 14.7 `test_templates.py`

Scope: consistent expression and alias templating.

Test cases:

- applies `{expr}` to the full expression unchanged.
- applies `{name}` using extracted base identifier names.
- supports templates that use both `{expr}` and `{name}`.
- raises a clear error when `{name}` is requested but no base name can be extracted.
- applies expression and alias templates across multiple items.
- does not mutate comments directly; comment handling remains a select-list concern.

### 14.8 Transform tests

Scope: string-in/string-out behavior for item-by-item transforms.

`test_transforms_aliasing.py`:

- `alias_as_self` aliases `[field1]` as `field1`.
- `alias_with_template` applies suffix-style aliases such as `{name}_moving_avg`.
- `use_as_keyword=False` emits space aliasing.
- `overwrite_existing=False` leaves existing `AS` aliases unchanged.
- `overwrite_existing=True` replaces existing aliases.
- comments from the canonical stress test are preserved.
- commented-out fields are not aliased.

`test_transforms_affix.py`:

- prefix with `dot=True` emits `Target.[field1]`.
- prefix with `dot=False` emits literal prefix text.
- suffix appends text to each item.
- affix operations preserve comments.
- affix operations skip commented-out fields.

`test_transforms_casting.py`:

- `convert_fields(dtype="float")` wraps each item as `CONVERT(float,<expr>)`.
- supports complex data types such as `decimal(16,5)`.
- supports `function="TRY_CONVERT"`.
- optional skip behavior avoids double-wrapping existing `CONVERT(...)` items.
- comments are preserved.

`test_transforms_insertions.py`:

- inserts text before top-level `AS`.
- leaves expressions without `AS` unchanged or follows a documented fallback.
- handles lowercase/mixed-case `as`.
- does not split on `AS` inside strings.
- comments are preserved.

### 14.9 Generator tests

Scope: generated SQL blocks that are not merely direct transforms.

`test_generators_derived.py`:

- applies expression templates to each parsed item.
- applies alias templates with extracted names.
- supports no alias template.
- preserves comments when one output item maps to one input item.
- canonical moving-average example matches expected output.

`test_generators_merge.py`:

- generates `Target.[field] = Source.[field]` pairs.
- supports custom target/source aliases.
- preserves identifier delimiters by default.
- skips commented-out fields.

`test_generators_checksum.py`:

- generates the documented `HASHBYTES`/`CONCAT` expression.
- uses the configured algorithm.
- uses the configured cast type.
- emits the configured alias.
- documents that per-field comments are not preserved one-to-one because the output is one expression.

`test_generators_select_from_headers.py`:

- parses tab-delimited headers.
- parses configurable delimiters.
- quotes output identifiers using the requested style.
- emits the configured `FROM` clause and terminator.
- handles blank header cells according to documented behavior.

### 14.10 Metadata and public API tests

`test_metadata.py`:

- `object_definition_query("schema.object")` emits `OBJECT_ID('schema.object')`.
- single quotes inside object names are escaped as SQL string literals.
- output ends with a semicolon if that is part of the documented API.

`test_public_api.py`:

- package imports work from `src` layout after editable install.
- `import sqlscriptgen as ssg` exposes the documented public functions.
- public functions are the same objects as their deeper module imports.

### 14.11 Regression and behavior-contract tests

Whenever a legacy script behavior is ported, add at least one regression test using a representative input/output pair from that script.

Golden-output tests are useful for:

- canonical stress-test rendering
- moving-average derived column output
- merge update block output
- checksum expression output

Avoid excessive golden tests for every whitespace variant. For parser behavior, prefer asserting the structured `ParsedSelectList` fields because that makes failures easier to diagnose.

### 14.12 Test execution

Run the suite from the project root:

```powershell
pytest
```

Run a focused module:

```powershell
pytest tests/test_selectlist_parse.py
```

Because the package uses a `src/` layout and absolute imports, install locally during development from the project root:

```powershell
pip install -e .
```

Do **not** run `pip install -e .` from inside `src/sqlscriptgen/helpers` or another subfolder.

### 14.13 Manual development smoke tests

Each module can include a small manual test block:

```python
if __name__ == "__main__":
    # local dev smoke test
    ...
```

Because the package uses a `src/` layout and absolute imports, run these as modules from the project root:

```powershell
python -m sqlscriptgen.helpers.selectlist
python -m sqlscriptgen.helpers.identifiers
python -m sqlscriptgen.transforms.aliasing
```

---

## 15. Example end-to-end workflow

The future `examples/complicated_query_workflow.py` should demonstrate the main value of the package.

Conceptual script:

```python
from sqlscriptgen.helpers.selectlist import parse_select_list, render_select_list
from sqlscriptgen.generators.derived import derived_columns

RAW_SELECT_LIST = r"""
/* context */
[field1]
,[field2]
,[field3] -- important field
"""

result = derived_columns(
    RAW_SELECT_LIST,
    expression_template=(
        "AVG(CONVERT(float,{expr})) "
        "OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)"
    ),
    alias_template="{name}_moving_avg",
    strip_comments=True,
    preserve_comments=True,
)

print(result)
```

Expected output:

```sql
/* context */
AVG(CONVERT(float,[field1])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field1_moving_avg
,AVG(CONVERT(float,[field2])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field2_moving_avg
,AVG(CONVERT(float,[field3])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS field3_moving_avg -- important field
```

This example proves:

- messy input can be parsed
- comments do not break transformations
- comments are preserved
- identifiers are extracted for aliases
- long select statements scale cleanly

---

## 16. Design boundaries and accepted edge cases

The package intentionally does not try to solve every SQL parsing problem.

Accepted limitations:

- Not a full SQL parser.
- Comments inside string literals are only partially handled.
- Block comments inside complex inline expressions may not preserve exact inline position.
- Identifier extraction is best-effort.
- SQL dialect support initially means identifier quote presets, not full dialect syntax conversion.
- Checksum null-handling and concatenation collision risks are documented and accepted by design.

The main focus is reliable tooling for controlled select-list fragments and repetitive SQL-generation workflows.

### 16.1 Foreseeable implementation issues

The plan is workable, but the following risks should be handled deliberately:

- Select-list splitting is still non-trivial. Commas inside functions, data types, strings, `CASE` expressions, and window functions must be handled before higher-level transforms are trusted.
- Comment preservation can conflict with exact layout preservation. The project should promise stable comment placement, not exact original whitespace.
- Identifier extraction will remain best-effort for derived expressions. APIs that need `{name}` should fail clearly or let callers provide explicit aliases.
- Existing-alias detection based only on ` AS ` can be fooled by strings or nested SQL. A shared top-level token scanner would reduce duplicate edge cases.
- The distinction between transforms and generators may blur. The practical rule should be: transforms preserve one output item per input item; generators may collapse or expand the shape.
- The current package should not expose high-level transforms before their helper dependencies are implemented and tested.
- Golden output tests can become brittle if they assert incidental whitespace. Prefer structured assertions for parser behavior and reserve golden tests for final rendered examples.

---

## 17. Recommended next implementation order

Current repository state:

1. `transforms/aliasing.py` exists, but depends on helper modules that are not present in the current checkout.
2. `transforms/affix.py`, `transforms/casting.py`, and `transforms/insertions.py` are placeholders.
3. `helpers/`, `generators/`, `metadata/`, tests, package metadata, and examples still need to be created.

Foundation modules to implement and test first:

1. `helpers/comments.py`
2. `helpers/selectlist.py`
3. `helpers/identifiers.py`
4. `helpers/templates.py`
5. `transforms/aliasing.py` integration with the helper layer

Recommended next modules:

1. `generators/derived.py`
2. `transforms/casting.py`
3. `transforms/affix.py`
4. `transforms/insertions.py`
5. `generators/merge.py`
6. `generators/checksum.py`
7. `generators/select_from_headers.py`
8. `metadata/metadata.py`
9. `examples/complicated_query_workflow.py`

The highest-value next step is the helper foundation, especially `helpers/selectlist.py`, because every transform and most generators depend on trustworthy parsing and rendering.

---

## 18. Public API direction

Eventually, `src/sqlscriptgen/__init__.py` should re-export the most useful functions:

```python
from sqlscriptgen.helpers.selectlist import parse_select_list, render_select_list, normalize_select_list
from sqlscriptgen.transforms.aliasing import alias_as_self, alias_with_template
from sqlscriptgen.transforms.affix import add_affix
from sqlscriptgen.transforms.casting import convert_fields
from sqlscriptgen.generators.derived import derived_columns
from sqlscriptgen.generators.merge import merge_update_set
from sqlscriptgen.generators.checksum import checksum_expression
from sqlscriptgen.generators.select_from_headers import select_from_excel_headers
```

This lets users write:

```python
import sqlscriptgen as ssg

result = ssg.derived_columns(...)
```

while the deeper module structure remains available for advanced use.

---

## 19. Summary

`sqlscriptgen` should become a small, composable SQL snippet toolkit with a strong focus on long select-list workflows.

The core architecture is:

```text
comments.py      -> low-level comment detection
selectlist.py    -> parse/render items with comments
identifiers.py   -> extract base names and handle identifier styles
templates.py     -> standardise {expr}/{name} formatting
transforms/      -> item-by-item transformations
generators/      -> larger SQL fragment generation
metadata/        -> dialect-specific helper queries
examples/        -> end-to-end workflows
```

This design allows the original script suite to collapse into a smaller, clearer package while preserving the practical workflows that made the scripts useful in the first place.
