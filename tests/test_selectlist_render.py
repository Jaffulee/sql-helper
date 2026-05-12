from sqlscriptgen.helpers.selectlist import ParsedSelectList, normalize_select_list, parse_select_list, render_select_list


def test_render_select_list_with_leading_commas():
    parsed = ParsedSelectList(
        items=["[field1]", "[field2]", "[field3]"],
        trailing_comments=[None, None, None],
        between_comments=[[], [], []],
        header_comments=[],
    )

    assert render_select_list(parsed, leading_comma=True) == "[field1]\n,[field2]\n,[field3]"


def test_render_select_list_with_trailing_commas():
    parsed = ParsedSelectList(
        items=["[field1]", "[field2]", "[field3]"],
        trailing_comments=[None, None, None],
        between_comments=[[], [], []],
        header_comments=[],
    )

    assert render_select_list(parsed, leading_comma=False) == "[field1],\n[field2],\n[field3]"


def test_render_function_output_preserves_comments_in_canonical_layout():
    sql = """
    /* query context */
    [field1],
    -- context for field2
    [field2] -- important
    """

    output = normalize_select_list(sql)

    assert output == "\n".join(
        [
            "/* query context */",
            "[field1]",
            "-- context for field2",
            ",[field2] -- important",
        ]
    )


def test_render_can_exclude_comment_groups():
    parsed = parse_select_list(
        """
        -- header
        [field1] -- trailing
        -- between
        ,[field2]
        """
    )

    assert render_select_list(
        parsed,
        include_header_comments=False,
        include_between_comments=False,
        include_trailing_comments=False,
    ) == "[field1]\n,[field2]"


def test_parse_render_parse_round_trip_preserves_structured_output():
    sql = """
    [field1],
    COALESCE([a], [b]) AS [value],
    CASE WHEN [flag] = 1 THEN 'yes' ELSE 'no' END AS [flag_text] -- derived
    -- post comment
    """

    first = parse_select_list(sql)
    rendered = render_select_list(first)
    second = parse_select_list(rendered)

    assert second == first
