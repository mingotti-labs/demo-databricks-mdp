"""Sector and company maps of the monitor dashboards (openspec monitor-pages-heatmaps).

A map is a treemap whose tile positions come from the dataset query (Vega-Lite cannot lay one out and the dashboards refuse
full Vega, probes V1-V3): the query returns `x0`, `x1`, `y0`, `y1` (0 to 1) per tile and the widget draws rectangles.
Bare table names as in `market_climate_queries.py`; `:as_of_date` and `:window_code` are dashboard parameters.
The widgets are in `market_map_widget.py` (it imports `dashboard_widgets`, which imports the queries that import this module).
"""
WINDOWS = [("1W", "1 week"), ("30D", "30 days"), ("3M", "3 months"), ("6M", "6 months"), ("12M", "12 months"), ("YTD", "Year to date")]
DEFAULT_WINDOW = "30D"
TOP_ROW_COUNT = 3
FIELDS = ["level_code", "sector_name", "label_name", "company_name", "change_ratio", "pe_ratio", "size_value", "x0", "x1", "y0", "y1"]

START_TARGET = (
    "CASE :window_code WHEN '1W' THEN date_sub(d.end_day, 7) WHEN '3M' THEN add_months(d.end_day, -3) "
    "WHEN '6M' THEN add_months(d.end_day, -6) WHEN '12M' THEN add_months(d.end_day, -12) "
    "WHEN 'YTD' THEN date_sub(date_trunc('YEAR', d.end_day), 1) ELSE date_sub(d.end_day, 30) END"
)

PERIOD_AND_PAIRS = f"""
d AS (SELECT max(valuation_date) AS end_day FROM valuation_daily_index_member
  WHERE valuation_date <= coalesce(:as_of_date, DATE '9999-12-31')),
s AS (SELECT coalesce(max(CASE WHEN valuation_date <= {START_TARGET} THEN valuation_date END), min(valuation_date)) AS start_day
  FROM valuation_daily_index_member CROSS JOIN d),
e AS (SELECT m.company_id, m.listing_id, m.price_date, m.market_value_amount, m.is_used,
    m.earnings_ten_year_average_inflation_adjusted_amount AS earnings,
    m.price_earnings_ten_year_average_inflation_adjusted_ratio AS pe_ratio
  FROM valuation_daily_index_member m JOIN d ON m.valuation_date = d.end_day),
b AS (SELECT m.listing_id, m.price_date, m.market_value_amount FROM valuation_daily_index_member m JOIN s ON m.valuation_date = s.start_day),
pairs AS (SELECT c.gics_sector_name AS sector_name, c.company_name, l.trading_symbol_code, e.market_value_amount AS end_value,
    b.market_value_amount AS start_value, e.is_used, e.earnings, e.pe_ratio, pe.price_close_adjusted / pb.price_close_adjusted AS price_factor
  FROM e JOIN b ON e.listing_id = b.listing_id
  JOIN silver_domain_investments.price_daily pe ON pe.listing_id = e.listing_id AND pe.price_date = e.price_date
  JOIN silver_domain_investments.price_daily pb ON pb.listing_id = b.listing_id AND pb.price_date = b.price_date
  JOIN silver_domain_investments.company c ON c.company_id = e.company_id
  JOIN silver_domain_investments.listing l ON l.listing_id = e.listing_id
  WHERE c.gics_sector_name IS NOT NULL AND e.market_value_amount > 0 AND b.market_value_amount > 0 AND pb.price_close_adjusted > 0)
"""

SECTOR_ITEMS = """
SELECT 'sector' AS level_code, 'all' AS group_key, sector_name, sector_name AS label_name, CAST(NULL AS STRING) AS company_name,
  sum(end_value) AS size_value, sum(start_value * price_factor) / sum(start_value) - 1 AS change_ratio,
  CASE WHEN sum(CASE WHEN is_used THEN earnings END) > 0
    THEN sum(CASE WHEN is_used THEN end_value END) / sum(CASE WHEN is_used THEN earnings END) END AS pe_ratio
FROM pairs GROUP BY sector_name
"""

COMPANY_ITEMS = """
SELECT 'company' AS level_code, sector_name AS group_key, sector_name, trading_symbol_code AS label_name, company_name,
  end_value AS size_value, price_factor - 1 AS change_ratio, pe_ratio
FROM pairs
"""

LAYOUT = f"""
ranked AS (SELECT *, size_value / sum(size_value) OVER g AS share,
  row_number() OVER (PARTITION BY level_code, group_key ORDER BY size_value DESC) AS item_rank,
  greatest(2, round(sqrt(count(*) OVER g))) AS row_count FROM items
  WINDOW g AS (PARTITION BY level_code, group_key)),
top AS (SELECT *, sum(CASE WHEN item_rank <= {TOP_ROW_COUNT} THEN share ELSE 0 END) OVER (PARTITION BY level_code, group_key) AS top_share,
  coalesce(sum(CASE WHEN item_rank > {TOP_ROW_COUNT} THEN share END) OVER (PARTITION BY level_code, group_key ORDER BY item_rank
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS rest_before FROM ranked),
rowed AS (SELECT *, CASE WHEN item_rank <= {TOP_ROW_COUNT} THEN 0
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


def map_query(items: str) -> str:
    """The map dataset query: `items` is the SELECT that gives each tile its level, group, size, change and P/E."""
    return f"WITH {PERIOD_AND_PAIRS}, items AS ({items}), {LAYOUT}"


def sector_and_company_query() -> str:
    """Sector tiles and, per sector, company tiles (one dataset so a click on a sector filters the company map)."""
    return map_query(SECTOR_ITEMS + " UNION ALL " + COMPANY_ITEMS)


def sector_company_query() -> str:
    """The companies of `:sector_name`."""
    return map_query(COMPANY_ITEMS + " WHERE sector_name = :sector_name")


def periods_query() -> str:
    values = ", ".join(f"('{code}', '{name}', {order})" for order, (code, name) in enumerate(WINDOWS))
    return f"SELECT * FROM VALUES {values} AS t(window_code, window_name, window_order) ORDER BY window_order"
