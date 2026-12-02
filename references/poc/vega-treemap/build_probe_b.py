"""Probe V2: a treemap laid out in SQL (rows of tiles) and drawn by Vega-Lite rectangles.

Items are sorted by market value; an item's row is floor(share before it * row count), row count = round(sqrt(n)).
A row's height is its share of the total, a tile's width its share of the row. Coordinates are 0-1.
Writes probe_b_dashboard.json with two widgets: the sectors and the companies of Information Technology.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
FIELDS = ["label_name", "change_ratio", "size_value", "x0", "x1", "y0", "y1"]

DAYS = """
d AS (SELECT max(valuation_date) AS end_day FROM valuation_daily_index_member),
s AS (SELECT max(valuation_date) AS start_day FROM valuation_daily_index_member, d WHERE valuation_date <= date_sub(d.end_day, 30)),
e AS (SELECT m.company_id, m.listing_id, m.price_close, m.market_value_amount FROM valuation_daily_index_member m JOIN d ON m.valuation_date = d.end_day),
b AS (SELECT m.company_id, m.price_close, m.market_value_amount FROM valuation_daily_index_member m JOIN s ON m.valuation_date = s.start_day),
pairs AS (SELECT c.gics_sector_name AS sector_name, l.trading_symbol_code, e.market_value_amount AS end_value,
  b.market_value_amount AS start_value, e.price_close / b.price_close AS price_factor
  FROM e JOIN b ON e.company_id = b.company_id
  JOIN silver_domain_investments.company c ON c.company_id = e.company_id
  JOIN silver_domain_investments.listing l ON l.listing_id = e.listing_id
  WHERE c.gics_sector_name IS NOT NULL)
"""

SECTOR_ITEMS = """items AS (SELECT sector_name AS label_name, sum(end_value) AS size_value,
  sum(start_value * price_factor) / sum(start_value) - 1 AS change_ratio FROM pairs GROUP BY sector_name)"""

COMPANY_ITEMS = """items AS (SELECT trading_symbol_code AS label_name, end_value AS size_value, price_factor - 1 AS change_ratio
  FROM pairs WHERE sector_name = 'Information Technology')"""

LAYOUT = """
shared AS (SELECT *, size_value / sum(size_value) OVER () AS share,
  coalesce(sum(size_value) OVER (ORDER BY size_value DESC ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0)
    / sum(size_value) OVER () AS share_before,
  round(sqrt(count(*) OVER ())) AS row_count FROM items),
rowed AS (SELECT *, least(floor(share_before * row_count), row_count - 1) AS row_index FROM shared),
row_share AS (SELECT *, sum(share) OVER (PARTITION BY row_index) AS row_total,
  coalesce(sum(share) OVER (PARTITION BY row_index ORDER BY size_value DESC ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS in_row_before
  FROM rowed),
row_top AS (SELECT row_index, coalesce(sum(row_total) OVER (ORDER BY row_index ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS y0, row_total
  FROM (SELECT DISTINCT row_index, row_total FROM row_share))
SELECT r.label_name, r.change_ratio, r.size_value / 1e12 AS size_value,
  r.in_row_before / r.row_total AS x0, (r.in_row_before + r.share) / r.row_total AS x1,
  t.y0, t.y0 + t.row_total AS y1
FROM row_share r JOIN row_top t ON r.row_index = t.row_index ORDER BY r.size_value DESC
"""

TILE_X = {"field": "x0", "type": "quantitative", "scale": {"domain": [0, 1]}, "axis": None}
TILE_Y = {"field": "y0", "type": "quantitative", "scale": {"domain": [0, 1], "reverse": True}, "axis": None}


def query(items: str) -> str:
    return " ".join(f"WITH {DAYS}, {items}, {LAYOUT}".split()) + " "


def spec() -> dict:
    label = {"mark": {"type": "text", "fontWeight": "bold", "fontSize": 13, "dy": -8},
             "encoding": {"x": {"field": "cx", "type": "quantitative"}, "y": {"field": "cy", "type": "quantitative"},
                          "text": {"field": "shown_name"}}}
    change = {"mark": {"type": "text", "fontSize": 12, "dy": 9},
              "encoding": {"x": {"field": "cx", "type": "quantitative"}, "y": {"field": "cy", "type": "quantitative"},
                           "text": {"field": "shown_change"}}}
    tile = {"mark": {"type": "rect", "stroke": "white", "strokeWidth": 2, "cornerRadius": 3},
            "encoding": {"x": TILE_X, "x2": {"field": "x1"}, "y": TILE_Y, "y2": {"field": "y1"},
                         "color": {"field": "change_ratio", "type": "quantitative", "legend": None,
                                   "scale": {"domain": [-0.1, 0, 0.1], "range": ["#c0392b", "#eeeeee", "#1e8449"], "clamp": True}},
                         "tooltip": [{"field": "label_name", "title": "Name"},
                                     {"field": "size_value", "type": "quantitative", "format": ".2f", "title": "Market value (US$ tn)"},
                                     {"field": "change_ratio", "type": "quantitative", "format": "+.1%", "title": "30-day change"}]}}
    return {"transform": [
        {"calculate": "toNumber(datum.change_ratio)", "as": "change_ratio"},
        {"calculate": "toNumber(datum.size_value)", "as": "size_value"},
        {"calculate": "toNumber(datum.x0)", "as": "x0"}, {"calculate": "toNumber(datum.x1)", "as": "x1"},
        {"calculate": "toNumber(datum.y0)", "as": "y0"}, {"calculate": "toNumber(datum.y1)", "as": "y1"},
        {"calculate": "(toNumber(datum.x0) + toNumber(datum.x1)) / 2", "as": "cx"},
        {"calculate": "(toNumber(datum.y0) + toNumber(datum.y1)) / 2", "as": "cy"},
        {"calculate": "(datum.x1 - datum.x0) * (datum.y1 - datum.y0)", "as": "area"},
        {"calculate": "datum.area > 0.004 ? datum.label_name : ''", "as": "shown_name"},
        {"calculate": "datum.area > 0.004 ? format(datum.change_ratio, '+.1%') : ''", "as": "shown_change"}],
        "encoding": {"x": {"scale": {"domain": [0, 1]}, "axis": None}, "y": {"scale": {"domain": [0, 1], "reverse": True}, "axis": None}},
        "layer": [tile, label, change]}


def widget(name: str, title: str, dataset: str, y: int) -> dict:
    vl = {"$schema": "https://vega.github.io/schema/vega-lite/v6.json", "data": {"name": "databricks_query"},
          "width": "container", "height": "container", "config": {"autosize": {"type": "fit", "contains": "padding"}, "view": {"stroke": None}}, **spec()}
    return {"widget": {"name": name,
                       "queries": [{"name": "main_query", "query": {"datasetName": dataset,
                                    "fields": [{"name": n, "expression": f"`{n}`"} for n in FIELDS], "disaggregated": True}}],
                       "spec": {"version": 1, "widgetType": "custom-vega-viz", "jsonSpec": {"type": "vega-lite", "spec": json.dumps(vl)},
                                "encodings": {"fields": [{"fieldName": n} for n in FIELDS]}, "data": {"queryName": "main_query"},
                                "frame": {"showTitle": True, "title": title}}},
            "position": {"x": 0, "y": y, "width": 12, "height": 10}}


def main() -> None:
    (HERE / "sector_layout.sql").write_text(query(SECTOR_ITEMS))
    (HERE / "company_layout.sql").write_text(query(COMPANY_ITEMS))
    dashboard = {"datasets": [{"name": "ds_sectors", "displayName": "Sectors", "queryLines": [query(SECTOR_ITEMS)]},
                              {"name": "ds_companies", "displayName": "IT companies", "queryLines": [query(COMPANY_ITEMS)]}],
                 "pages": [{"name": "probe", "displayName": "Probe", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1",
                            "layout": [widget("sectors", "Sectors, 30-day change", "ds_sectors", 0),
                                       widget("companies", "Information Technology companies, 30-day change", "ds_companies", 10)]}]}
    (HERE / "probe_b_dashboard.json").write_text(json.dumps(dashboard, indent=1))


if __name__ == "__main__":
    main()
