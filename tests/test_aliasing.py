"""Integration coverage for aliases built from parsed select lists."""

from sqlscriptgen.transforms.aliasing import alias_as_self, alias_with_template


def test_alias_as_self_preserves_comments_and_existing_alias():
    sql = "-- header\nt.[event_id] -- id\n, t.[created_at] AS date_created"
    assert alias_as_self(sql) == (
        "-- header\nt.[event_id] AS event_id -- id\n,t.[created_at] AS date_created"
    )


def test_alias_template_uses_quoted_source_column():
    assert alias_with_template(
        't."visits"', alias_template="{name}_total", input_identifier="quoted"
    ) == 't."visits" AS visits_total'


def test_alias_can_replace_existing_alias():
    assert alias_as_self(
        "t.[event_id] AS old_name", overwrite_existing=True
    ) == "t.[event_id] AS event_id"
