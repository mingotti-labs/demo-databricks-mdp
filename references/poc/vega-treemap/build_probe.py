"""Probe: does an AI/BI custom-vega-viz widget accept a full Vega spec (jsonSpec.type "vega") and draw a treemap?

Writes probe_dashboard.json: one dataset (sector_change.sql) and one widget, a sector treemap sized by market value
and coloured by the 30-day market-value-weighted price change.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
FIELDS = ["sector_name", "market_value_trillion", "change_ratio"]

VEGA = {
    "$schema": "https://vega.github.io/schema/vega/v6.json",
    "width": 900, "height": 480, "padding": 4, "autosize": "none",
    "data": [
        {"name": "databricks_query"},
        {"name": "tree", "source": "databricks_query", "transform": [
            {"type": "formula", "expr": "toNumber(datum.market_value_trillion)", "as": "size"},
            {"type": "formula", "expr": "toNumber(datum.change_ratio)", "as": "change"},
            {"type": "nest", "keys": ["sector_name"]},
            {"type": "treemap", "field": "size", "sort": {"field": "value", "order": "descending"},
             "round": True, "method": "squarify", "paddingInner": 3, "size": [{"signal": "width"}, {"signal": "height"}]},
            {"type": "filter", "expr": "datum.sector_name"},
        ]},
    ],
    "scales": [{"name": "color", "type": "linear", "domain": [-0.1, 0, 0.1], "clamp": True,
                "range": ["#c0392b", "#eeeeee", "#1e8449"]}],
    "marks": [
        {"type": "rect", "from": {"data": "tree"}, "encode": {"enter": {
            "x": {"field": "x0"}, "y": {"field": "y0"}, "x2": {"field": "x1"}, "y2": {"field": "y1"},
            "fill": {"scale": "color", "field": "change"}, "cornerRadius": {"value": 4},
            "tooltip": {"signal": "{'Sector': datum.sector_name, 'Market value (US$ tn)': format(datum.size, '.2f'), '30-day change': format(datum.change, '+.1%')}"}}}},
        {"type": "text", "from": {"data": "tree"}, "encode": {"enter": {
            "x": {"signal": "(datum.x0 + datum.x1) / 2"}, "y": {"signal": "(datum.y0 + datum.y1) / 2 - 8"},
            "align": {"value": "center"}, "baseline": {"value": "middle"}, "fontSize": {"value": 13}, "fontWeight": {"value": "bold"},
            "text": {"signal": "datum.x1 - datum.x0 > 70 ? datum.sector_name : ''"}, "fill": {"value": "#1b1b1b"}}}},
        {"type": "text", "from": {"data": "tree"}, "encode": {"enter": {
            "x": {"signal": "(datum.x0 + datum.x1) / 2"}, "y": {"signal": "(datum.y0 + datum.y1) / 2 + 10"},
            "align": {"value": "center"}, "baseline": {"value": "middle"}, "fontSize": {"value": 12},
            "text": {"signal": "datum.x1 - datum.x0 > 50 ? format(datum.change, '+.1%') : ''"}, "fill": {"value": "#1b1b1b"}}}},
    ],
}


def widget() -> dict:
    return {"widget": {"name": "sector-treemap",
                       "queries": [{"name": "main_query", "query": {"datasetName": "ds_sector_change",
                                    "fields": [{"name": n, "expression": f"`{n}`"} for n in FIELDS], "disaggregated": True}}],
                       "spec": {"version": 1, "widgetType": "custom-vega-viz",
                                "jsonSpec": {"type": "vega", "spec": json.dumps(VEGA)},
                                "encodings": {"fields": [{"fieldName": n} for n in FIELDS]}, "data": {"queryName": "main_query"},
                                "frame": {"showTitle": True, "title": "Sectors, 30-day change (full Vega treemap probe)"}}},
            "position": {"x": 0, "y": 0, "width": 12, "height": 10}}


def main() -> None:
    query = " ".join((HERE / "sector_change.sql").read_text().split()) + " "
    dashboard = {"datasets": [{"name": "ds_sector_change", "displayName": "Sector change", "queryLines": [query]}],
                 "pages": [{"name": "probe", "displayName": "Probe", "pageType": "PAGE_TYPE_CANVAS",
                            "layoutVersion": "GRID_V1", "layout": [widget()]}]}
    (HERE / "probe_dashboard.json").write_text(json.dumps(dashboard, indent=1))


if __name__ == "__main__":
    main()
