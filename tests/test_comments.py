from sqlscriptgen.helpers.comments import (
    extract_and_tokenize_block_comments,
    find_line_comment_start,
    split_inline_comment,
)


def test_find_line_comment_start_ignores_comment_markers_inside_strings():
    line = "SELECT 'not -- a comment' AS [value] -- real comment"

    assert find_line_comment_start(line) == line.index("-- real comment")


def test_split_inline_comment_handles_escaped_sql_quotes():
    code, comment = split_inline_comment("[field], 'can''t -- stop' AS [txt] -- note")

    assert code == "[field], 'can''t -- stop' AS [txt]"
    assert comment == "-- note"


def test_block_comment_tokenization_preserves_original_comment_text():
    sql = "/* context\nline 2 */\n[field1]"

    tokenized, token_map = extract_and_tokenize_block_comments(sql)

    assert list(token_map.values()) == ["/* context\nline 2 */"]
    assert "__SQLSCRIPTGEN_BLOCK_COMMENT_0__" in tokenized
    assert "[field1]" in tokenized


def test_block_comment_markers_inside_strings_are_not_tokenized():
    sql = "SELECT '/* literal */' AS [txt]"

    tokenized, token_map = extract_and_tokenize_block_comments(sql)

    assert tokenized == sql
    assert token_map == {}
