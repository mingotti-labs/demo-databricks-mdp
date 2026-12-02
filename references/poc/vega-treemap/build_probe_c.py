"""Probe V3: SQL-laid-out treemaps with a period choice and click-a-sector-to-see-its-companies.

One dataset `ds_map` holds both levels (level_code 'sector' and 'company'; company tiles laid out within their
sector), so a click on a sector tile (the reserved `databricks_mark_selection` param) cross-filters the company
widget. Layout: the three largest items share the first row; the rest fill rows by their share of the remainder.
Widgets: sector map layered with labels + selection, the same map single-view (no labels) in case layered + selection
renders blank, and the company map.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from common.dashboard_widgets import filter_widget, string_parameter, table  # noqa: E402

WINDOWS = [("1W", 1), ("30D", 2), ("3M", 3), ("6M", 4), ("12M", 5), ("YTD", 6)]
FIELDS = ["level_code", "sector_name", "label_name", "company_name", "change_ratio", "pe_ratio", "size_value", "x0", "x1", "y0", "y1"]

START_TARGET = ("CASE :window_code WHEN '1W' THEN date_sub(d.end_day, 7) WHEN '3M' THEN add_months(d.end_day, -3) "
                "WHEN '6M' THEN add_months(d.end_day, -6) WHEN '12M' THEN add_months(d.end_day, -12) "
                "WHEN 'YTD' THEN date_sub(date_trunc('YEAR', d.end_day), 1) ELSE date_sub(d.end_day, 30) END")

PAIRS = f"""
d AS (SELECT max(valuation_date) AS end_day FROM valuation_daily_index_member),
s AS (SELECT max(valuation_date) AS start_day FROM valuation_daily_index_member, d WHERE valuation_date <= {START_TARGET}),
e AS (SELECT m.company_id, m.listing_id, m.price_close, m.market_value_amount, m.is_used, m.earnings_ten_year_average_inflation_adjusted_amount AS earnings, m.price_earnings_ten_year_average_inflation_adjusted_ratio AS pe_ratio FROM valuation_daily_index_member m JOIN d ON m.valuation_date = d.end_day),
b AS (SELECT m.company_id, m.price_close, m.market_value_amount FROM valuation_daily_index_member m JOIN s ON m.valuation_date = s.start_day),
pairs AS (SELECT c.gics_sector_name AS sector_name, c.company_name, l.trading_symbol_code, e.market_value_amount AS end_value, e.is_used, e.earnings, e.pe_ratio,
  b.market_value_amount AS start_value, e.price_close / b.price_close AS price_factor
  FROM e JOIN b ON e.company_id = b.company_id
  JOIN silver_domain_investments.company c ON c.company_id = e.company_id
  JOIN silver_domain_investments.listing l ON l.listing_id = e.listing_id
  WHERE c.gics_sector_name IS NOT NULL),
items AS (
  SELECT 'sector' AS level_code, 'all' AS group_key, sector_name, sector_name AS label_name, CAST(NULL AS STRING) AS company_name,
    sum(end_value) AS size_value, sum(start_value * price_factor) / sum(start_value) - 1 AS change_ratio,
    CASE WHEN sum(CASE WHEN is_used THEN earnings END) > 0
      THEN sum(CASE WHEN is_used THEN end_value END) / sum(CASE WHEN is_used THEN earnings END) END AS pe_ratio
  FROM pairs GROUP BY sector_name
  UNION ALL
  SELECT 'company', sector_name, sector_name, trading_symbol_code, company_name, end_value, price_factor - 1, pe_ratio FROM pairs)
"""

LAYOUT = """
ranked AS (SELECT *, size_value / sum(size_value) OVER g AS share,
  row_number() OVER (PARTITION BY level_code, group_key ORDER BY size_value DESC) AS item_rank,
  greatest(2, round(sqrt(count(*) OVER g))) AS row_count FROM items
  WINDOW g AS (PARTITION BY level_code, group_key)),
top AS (SELECT *, sum(CASE WHEN item_rank <= 3 THEN share ELSE 0 END) OVER (PARTITION BY level_code, group_key) AS top_share,
  coalesce(sum(CASE WHEN item_rank > 3 THEN share END) OVER (PARTITION BY level_code, group_key ORDER BY item_rank
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS rest_before FROM ranked),
rowed AS (SELECT *, CASE WHEN item_rank <= 3 THEN 0
  ELSE 1 + least(floor(rest_before / (1 - top_share) * (row_count - 1)), row_count - 2) END AS row_index FROM top),
row_share AS (SELECT *, sum(share) OVER (PARTITION BY level_code, group_key, row_index) AS row_total,
  coalesce(sum(share) OVER (PARTITION BY level_code, group_key, row_index ORDER BY item_rank
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS in_row_before FROM rowed),
row_top AS (SELECT level_code, group_key, row_index, row_total, coalesce(sum(row_total) OVER (PARTITION BY level_code, group_key
    ORDER BY row_index ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS y0
  FROM (SELECT DISTINCT level_code, group_key, row_index, row_total FROM row_share))
SELECT r.level_code, r.sector_name, r.label_name, r.company_name, r.change_ratio, r.pe_ratio, r.size_value / 1e12 AS size_value,
  r.in_row_before / r.row_total AS x0, (r.in_row_before + r.share) / r.row_total AS x1, t.y0, t.y0 + t.row_total AS y1
FROM row_share r JOIN row_top t USING (level_code, group_key, row_index) ORDER BY r.level_code DESC, r.size_value DESC
"""

NUMBERS = [{"calculate": f"toNumber(datum.{f})", "as": f} for f in ["change_ratio", "size_value", "x0", "x1", "y0", "y1"]] + [
    {"calculate": "datum.pe_ratio == null || datum.pe_ratio === '' ? null : toNumber(datum.pe_ratio)", "as": "pe_ratio"}]
CENTRES = [{"calculate": "(datum.x0 + datum.x1) / 2", "as": "cx"}, {"calculate": "(datum.y0 + datum.y1) / 2", "as": "cy"},
           {"calculate": "(datum.x1 - datum.x0) * (datum.y1 - datum.y0)", "as": "area"},
           {"calculate": "datum.area > 0.004 ? datum.label_name : ''", "as": "shown_name"},
           {"calculate": "datum.area > 0.004 ? format(datum.change_ratio, '+.1%') : ''", "as": "shown_change"},
           {"calculate": "datum.area > 0.006 ? (datum.pe_ratio == null ? 'P/E n/a' : 'P/E ' + format(datum.pe_ratio, '.1f')) : ''", "as": "shown_pe"}]
AXES = {"x": {"scale": {"domain": [0, 1]}, "axis": None}, "y": {"scale": {"domain": [0, 1], "reverse": True}, "axis": None}}
COMPANY_PAGE = ("https://dbc-e3197e2d-933b.cloud.databricks.com/dashboardsv3/01f1d8d4f99b1735b58cb27991bfa15a/published/pages/"
                "company-deep-dive?o=7474656246309217&f_company-deep-dive%7Efilter-company.s=")
SELECT = [{"name": "databricks_mark_selection", "select": {"type": "point", "fields": ["sector_name"]}}]


def tile(with_select: bool) -> dict:
    layer = {"mark": {"type": "rect", "stroke": "white", "strokeWidth": 2, "cornerRadius": 3, "cursor": "pointer"},
             "encoding": {"x": {"field": "x0", "type": "quantitative", **AXES["x"]}, "x2": {"field": "x1"},
                          "y": {"field": "y0", "type": "quantitative", **AXES["y"]}, "y2": {"field": "y1"},
                          "color": {"field": "change_ratio", "type": "quantitative", "legend": None,
                                    "scale": {"domain": [-0.1, 0, 0.1], "range": ["#c0392b", "#eeeeee", "#1e8449"], "clamp": True}},
                          "tooltip": [{"field": "label_name", "title": "Name"},
                                      {"field": "size_value", "type": "quantitative", "format": ".2f", "title": "Market value (US$ tn)"},
                                      {"field": "change_ratio", "type": "quantitative", "format": "+.1%", "title": "Change"},
                                      {"field": "pe_ratio", "type": "quantitative", "format": ".1f", "title": "P/E (10-year inflation-adjusted earnings)"}]}}
    if with_select:
        layer["params"] = SELECT
    return layer


def labels() -> list[dict]:
    at = {"x": {"field": "cx", "type": "quantitative"}, "y": {"field": "cy", "type": "quantitative"}}
    return [{"mark": {"type": "text", "fontWeight": "bold", "fontSize": 13, "dy": -14}, "encoding": {**at, "text": {"field": "shown_name"}}},
            {"mark": {"type": "text", "fontSize": 12, "dy": 2}, "encoding": {**at, "text": {"field": "shown_change"}}},
            {"mark": {"type": "text", "fontSize": 11, "dy": 16, "opacity": 0.8}, "encoding": {**at, "text": {"field": "shown_pe"}}}]


def sector_layered() -> dict:
    return {"transform": [{"filter": "datum.level_code == 'sector'"}, *NUMBERS, *CENTRES], "encoding": AXES,
            "layer": [tile(True), *labels()]}


def companies() -> dict:
    """Shows one sector's companies once a sector is clicked; with several sectors present it shows a hint."""
    shown = [{"filter": "datum.level_code == 'company'"},
             {"joinaggregate": [{"op": "distinct", "field": "sector_name", "as": "sector_count"}]}]
    hint = {"transform": [*shown, {"filter": "datum.sector_count > 1"}, {"aggregate": [{"op": "count", "as": "n"}]}],
            "mark": {"type": "text", "fontSize": 14}, "encoding": {"text": {"value": "Click a sector in the map above to see its companies"}}}
    tiles = {"transform": [*shown, {"filter": "datum.sector_count == 1"}, *NUMBERS, *CENTRES], "encoding": AXES,
             "layer": [tile(False), *labels()]}
    return {"layer": [tiles, hint]}


def company_table() -> dict:
    """Companies of the clicked sector (the sector row first); two link styles to the company page."""
    relative = "company-deep-dive?f_company-deep-dive%7Efilter-company.s={{company_name}}"
    cols = [{"fieldName": "label_name", "displayName": "Symbol (link with dashboard id)", "link": {"templatedURL": COMPANY_PAGE + "{{company_name}}"}},
            {"fieldName": "company_name", "displayName": "Company (link without dashboard id)", "link": {"templatedURL": relative}},
            {"fieldName": "change_ratio", "displayName": "Change", "format": {"type": "number-percent", "decimalPlaces": {"type": "exact", "places": 1}}},
            {"fieldName": "pe_ratio", "displayName": "P/E", "format": {"type": "number-plain", "decimalPlaces": {"type": "exact", "places": 1}}}]
    return {"widget": {"name": "company-table",
                       "queries": [{"name": "main_query", "query": {"datasetName": "ds_map",
                                    "fields": [{"name": c["fieldName"], "expression": f"`{c['fieldName']}`"} for c in cols], "disaggregated": True}}],
                       "spec": {"version": 2, "widgetType": "table", "encodings": {"columns": cols},
                                "frame": {"showTitle": True, "title": "Companies of the clicked sector"}}},
            "position": {"x": 0, "y": 20, "width": 12, "height": 8}}


def stand_in_page() -> dict:
    """A stand-in Company Deep Dive page: its filter is named like the real one, so the links can be tested here."""
    return {"name": "company-deep-dive", "displayName": "Company Deep Dive (stand-in)", "pageType": "PAGE_TYPE_CANVAS",
            "layoutVersion": "GRID_V1", "layout": [
                filter_widget("filter-company", "Company", "filter-single-select",
                              [("ds_company_names", "field", "company_name"), ("ds_company_pick", "parameter", "company_name")], 0, 0, 6),
                table("picked", "Picked company", "ds_company_pick", [("company_name", "Company", None), ("gics_sector_name", "Sector", None)], 0, 2, 12, 3)]}


def widget(name: str, title: str, spec: dict, y: int, h: int) -> dict:
    vl = {"$schema": "https://vega.github.io/schema/vega-lite/v6.json", "data": {"name": "databricks_query"},
          "width": "container", "height": "container",
          "config": {"autosize": {"type": "fit", "contains": "padding"}, "view": {"stroke": None}}, **spec}
    return {"widget": {"name": name,
                       "queries": [{"name": "main_query", "query": {"datasetName": "ds_map",
                                    "fields": [{"name": n, "expression": f"`{n}`"} for n in FIELDS], "disaggregated": True}}],
                       "spec": {"version": 1, "widgetType": "custom-vega-viz", "jsonSpec": {"type": "vega-lite", "spec": json.dumps(vl)},
                                "encodings": {"fields": [{"fieldName": n} for n in FIELDS]}, "data": {"queryName": "main_query"},
                                "frame": {"showTitle": True, "title": title}}},
            "position": {"x": 0, "y": y, "width": 12, "height": h}}


def query() -> str:
    return " ".join(f"WITH {PAIRS}, {LAYOUT}".split()) + " "


def main() -> None:
    (HERE / "map_layout.sql").write_text(query())
    options = "SELECT * FROM VALUES " + ", ".join(f"('{c}', {o})" for c, o in WINDOWS) + " AS t(window_code, window_order) ORDER BY window_order"
    dashboard = {"datasets": [
        {"name": "ds_map", "displayName": "Sector and company map", "queryLines": [query()],
         "parameters": [string_parameter("window_code", "Period", "30D")]},
        {"name": "ds_window_options", "displayName": "Periods", "queryLines": [options + " "]},
        {"name": "ds_company_names", "displayName": "Company names",
         "queryLines": ["SELECT DISTINCT company_name FROM silver_domain_investments.company ORDER BY 1 "]},
        {"name": "ds_company_pick", "displayName": "Picked company",
         "queryLines": ["SELECT company_name, gics_sector_name FROM silver_domain_investments.company WHERE company_name = :company_name "],
         "parameters": [string_parameter("company_name", "Company", "Walmart")]}],
        "pages": [{"name": "probe", "displayName": "Probe", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": [
            filter_widget("filter-window", "Period", "filter-single-select",
                          [("ds_window_options", "field", "window_code"), ("ds_map", "parameter", "window_code")], 0, 0, 4),
            widget("sectors", "Sectors (with labels): click one", sector_layered(), 2, 9),
            widget("companies", "Companies of the clicked sector", companies(), 11, 9),
            company_table()]}, stand_in_page()]}
    (HERE / "probe_c_dashboard.json").write_text(json.dumps(dashboard, indent=1))


if __name__ == "__main__":
    main()
