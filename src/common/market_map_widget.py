"""The map widget (custom Vega-Lite) over the datasets of `market_map.py`: rectangles from the query's x0/x1/y0/y1."""
from common.dashboard_widgets import vega
from common.market_map import FIELDS

NUMBERS = [{"calculate": f"toNumber(datum.{f})", "as": f} for f in ["change_ratio", "size_value", "x0", "x1", "y0", "y1"]] + [
    {"calculate": "datum.pe_ratio == null || datum.pe_ratio === '' ? null : toNumber(datum.pe_ratio)", "as": "pe_ratio"}]
CENTRES = [
    {"calculate": "(datum.x0 + datum.x1) / 2", "as": "cx"}, {"calculate": "(datum.y0 + datum.y1) / 2", "as": "cy"},
    {"calculate": "(datum.x1 - datum.x0) * (datum.y1 - datum.y0)", "as": "area"},
    {"calculate": "datum.area > 0.004 ? datum.label_name : ''", "as": "shown_name"},
    {"calculate": "datum.area > 0.004 ? format(datum.change_ratio, '+.1%') : ''", "as": "shown_change"},
    {"calculate": "datum.area > 0.006 ? (datum.pe_ratio == null ? 'P/E n/a' : 'P/E ' + format(datum.pe_ratio, '.1f')) : ''", "as": "shown_pe"}]
AXES = {"x": {"scale": {"domain": [0, 1]}, "axis": None}, "y": {"scale": {"domain": [0, 1], "reverse": True}, "axis": None}}
SELECTION = [{"name": "databricks_mark_selection", "select": {"type": "point", "fields": ["sector_name"]}}]
HINT = "Click a sector in the map above to see its companies"


def tiles(select_sector: bool) -> dict:
    layer = {"mark": {"type": "rect", "stroke": "white", "strokeWidth": 2, "cornerRadius": 3, **({"cursor": "pointer"} if select_sector else {})},
             "encoding": {"x": {"field": "x0", "type": "quantitative", **AXES["x"]}, "x2": {"field": "x1"},
                          "y": {"field": "y0", "type": "quantitative", **AXES["y"]}, "y2": {"field": "y1"},
                          "color": {"field": "change_ratio", "type": "quantitative", "legend": None,
                                    "scale": {"domain": [-0.1, 0, 0.1], "range": ["#c0392b", "#eeeeee", "#1e8449"], "clamp": True}},
                          "tooltip": [{"field": "label_name", "title": "Name"}, {"field": "company_name", "title": "Company"},
                                      {"field": "size_value", "type": "quantitative", "format": ".2f", "title": "Market value (US$ trillion)"},
                                      {"field": "change_ratio", "type": "quantitative", "format": "+.1%", "title": "Price change (adjusted)"},
                                      {"field": "pe_ratio", "type": "quantitative", "format": ".1f", "title": "P/E (10-year adjusted earnings)"}]}}
    if select_sector:
        layer["params"] = SELECTION
    return layer


def labels() -> list[dict]:
    at = {"x": {"field": "cx", "type": "quantitative"}, "y": {"field": "cy", "type": "quantitative"}}
    return [{"mark": {"type": "text", "fontWeight": "bold", "fontSize": 13, "dy": -14}, "encoding": {**at, "text": {"field": "shown_name"}}},
            {"mark": {"type": "text", "fontSize": 12, "dy": 2}, "encoding": {**at, "text": {"field": "shown_change"}}},
            {"mark": {"type": "text", "fontSize": 11, "dy": 16, "opacity": 0.8}, "encoding": {**at, "text": {"field": "shown_pe"}}}]


def map_spec(kind: str) -> dict:
    """kind: 'sectors' (clickable), 'clicked_companies' (companies of the clicked sector, hint until then) or 'companies'."""
    config = {"config": {"autosize": {"type": "fit", "contains": "padding"}, "view": {"stroke": None}}}
    level = {"sectors": "sector"}.get(kind, "company")
    drawn = {"transform": [{"filter": f"datum.level_code == '{level}'"}, *NUMBERS, *CENTRES], "encoding": AXES,
             "layer": [tiles(kind == "sectors"), *labels()]}
    if kind != "clicked_companies":
        return {**config, **drawn}
    count = [{"filter": "datum.level_code == 'company'"}, {"joinaggregate": [{"op": "distinct", "field": "sector_name", "as": "sector_count"}]}]
    drawn["transform"] = [*count, {"filter": "datum.sector_count == 1"}, *NUMBERS, *CENTRES]
    hint = {"transform": [*count, {"filter": "datum.sector_count > 1"}, {"aggregate": [{"op": "count", "as": "n"}]}],
            "mark": {"type": "text", "fontSize": 14}, "encoding": {"text": {"value": HINT}}}
    return {**config, "layer": [drawn, hint]}


def market_map(name: str, title: str, dataset: str, kind: str, x: int, y: int, w: int, h: int, description: str | None = None) -> dict:
    return vega(name, title, dataset, FIELDS, map_spec(kind), x, y, w, h, description)
