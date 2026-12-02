import json

from common.market_map import (
    FIELDS,
    START_TARGET,
    WINDOWS,
    periods_query,
    sector_and_company_query,
    sector_company_query,
)
from common.market_map_widget import map_spec, market_map


def test_every_period_has_a_start_rule():
    for code, _ in WINDOWS:
        assert code == "30D" or f"WHEN '{code}'" in START_TARGET
    assert "ELSE date_sub(d.end_day, 30)" in START_TARGET


def test_the_layout_is_computed_per_group_with_the_top_three_on_the_first_row():
    query = sector_and_company_query()
    assert "PARTITION BY level_code, group_key" in query
    assert "item_rank <= 3 THEN 0" in query
    assert "price_close_adjusted" in query


def test_the_sector_map_follows_the_chosen_sector_and_both_follow_the_dashboard_date():
    assert ":sector_name" in sector_company_query()
    for query in (sector_and_company_query(), sector_company_query()):
        assert ":as_of_date" in query and ":window_code" in query


def test_period_options_list_every_period_in_order():
    query = periods_query()
    positions = [query.index(f"('{code}'") for code, _ in WINDOWS]
    assert positions == sorted(positions)


def test_a_map_is_a_vega_lite_widget_without_links():
    widget = market_map("m", "Map", "ds_map", "sectors", 0, 0, 12, 8)["widget"]
    assert widget["spec"]["widgetType"] == "custom-vega-viz"
    assert widget["spec"]["jsonSpec"]["type"] == "vega-lite"
    assert [f["fieldName"] for f in widget["spec"]["encodings"]["fields"]] == FIELDS
    assert "href" not in widget["spec"]["jsonSpec"]["spec"]


def test_only_the_sector_map_selects_a_sector():
    assert "databricks_mark_selection" in json.dumps(map_spec("sectors"))
    assert "databricks_mark_selection" not in json.dumps(map_spec("clicked_companies"))
    assert "databricks_mark_selection" not in json.dumps(map_spec("companies"))


def test_companies_of_the_clicked_sector_show_a_hint_until_one_sector_is_left():
    spec = json.dumps(map_spec("clicked_companies"))
    assert "Click a sector" in spec and "sector_count == 1" in spec
    assert "Click a sector" not in json.dumps(map_spec("companies"))
