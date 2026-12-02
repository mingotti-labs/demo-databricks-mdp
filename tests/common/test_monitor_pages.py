import json

from common import inflation_dashboard, market_climate_dashboard


def climate() -> dict:
    return json.loads(market_climate_dashboard.build())


def widgets(dashboard: dict, page_name: str) -> dict:
    page = next(p for p in dashboard["pages"] if p["name"] == page_name)
    return {w["widget"]["name"]: w["widget"] for w in page["layout"]}


def test_market_climate_pages_are_in_reading_order():
    assert [p["displayName"] for p in climate()["pages"]] == ["Overview", "Climate Deep Dive", "Sector Deep Dive", "Company Deep Dive", "Filters"]


def test_inflation_pages_are_overview_then_commodities_without_a_company_page():
    names = [p["displayName"] for p in json.loads(inflation_dashboard.build())["pages"]]
    assert names == ["Overview", "Commodities Deep Dive", "Filters"]


def test_the_answers_table_shows_the_day_measured():
    columns = widgets(climate(), "climate")["answers"]["spec"]["encodings"]["columns"]
    assert ("measured_date", "Measured on") in [(c["fieldName"], c["displayName"]) for c in columns]


def test_map_datasets_follow_the_date_and_the_period():
    datasets = {d["name"]: d for d in climate()["datasets"]}
    for name in ("ds_market_map", "ds_sector_map"):
        keywords = {p["keyword"] for p in datasets[name]["parameters"]}
        assert {"as_of_date", "window_code"} <= keywords, name
    assert "sector_name" in {p["keyword"] for p in datasets["ds_sector_map"]["parameters"]}


def test_every_map_page_has_a_period_choice_bound_to_its_map():
    dashboard = climate()
    for page, filter_name, dataset in (("deep-dive", "filter-period-climate", "ds_market_map"), ("sector-deep-dive", "filter-period-sector", "ds_sector_map")):
        bound = {q["query"]["datasetName"] for q in widgets(dashboard, page)[filter_name]["queries"]}
        assert {dataset, "ds_map_periods"} == bound


def test_the_sector_filter_also_drives_the_sector_map():
    bound = {q["query"]["datasetName"] for q in widgets(climate(), "sector-deep-dive")["filter-sector"]["queries"]}
    assert "ds_sector_map" in bound


def test_climate_deep_dive_has_both_maps_above_its_tables():
    page = next(p for p in climate()["pages"] if p["name"] == "deep-dive")
    top = {w["widget"]["name"]: w["position"]["y"] for w in page["layout"]}
    assert top["sector-map"] < top["company-map"] < top["index-day"]
