from sqlscriptgen.helpers.selectlist import parse_select_list


MESSY_SELECT_LIST = r"""/* Here is some comment context that I 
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


def test_parse_messy_select_list_extracts_only_real_sql_items():
    parsed = parse_select_list(MESSY_SELECT_LIST)

    assert parsed.items == [
        "[field1]",
        "[field2]",
        "[field3]",
        "[field4]",
        "[field5]",
        "[field8]",
        "[field9]",
        "[field10]",
    ]


def test_parse_messy_select_list_preserves_comment_positions():
    parsed = parse_select_list(MESSY_SELECT_LIST)

    assert parsed.header_comments[0].startswith("/* Here is some comment context")
    assert parsed.header_comments[1] == "--pre comment"
    assert parsed.trailing_comments[2] == "-- comment here for field3"
    assert parsed.trailing_comments[4] == "--[field6],"
    assert parsed.between_comments[2] == ["--comment here for context before field4"]
    assert parsed.between_comments[4][0].startswith("/* Here is some more comment context")
    assert "--,[field7]" in parsed.between_comments[4]
    assert parsed.between_comments[-1][0] == "-- post comment"
    assert parsed.between_comments[-1][1].startswith("/* post comment block")


def test_parse_handles_nested_functions_and_type_commas_as_single_items():
    sql = """
    COALESCE([first_name], [preferred_name]) AS [name],
    CONVERT(decimal(16,5), [amount]) AS [amount_decimal],
    AVG(CONVERT(float,[score])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS [score_avg]
    """

    parsed = parse_select_list(sql)

    assert parsed.items == [
        "COALESCE([first_name], [preferred_name]) AS [name]",
        "CONVERT(decimal(16,5), [amount]) AS [amount_decimal]",
        "AVG(CONVERT(float,[score])) OVER (ORDER BY [date_field] ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS [score_avg]",
    ]


def test_parse_handles_multiline_case_expression_as_one_item():
    sql = """
    CASE
        WHEN [status] = 'A' THEN 'Active'
        WHEN [status] = 'I' THEN 'Inactive'
        ELSE 'Unknown'
    END AS [status_name],
    [created_at]
    """

    parsed = parse_select_list(sql)

    assert parsed.items == [
        "CASE WHEN [status] = 'A' THEN 'Active' WHEN [status] = 'I' THEN 'Inactive' ELSE 'Unknown' END AS [status_name]",
        "[created_at]",
    ]


def test_parse_does_not_split_on_commas_or_comments_inside_strings():
    sql = """
    'a,b,c' AS [csv_text],
    'not -- a comment' AS [line_text],
    'not /* a block */ comment' AS [block_text]
    """

    parsed = parse_select_list(sql)

    assert parsed.items == [
        "'a,b,c' AS [csv_text]",
        "'not -- a comment' AS [line_text]",
        "'not /* a block */ comment' AS [block_text]",
    ]
