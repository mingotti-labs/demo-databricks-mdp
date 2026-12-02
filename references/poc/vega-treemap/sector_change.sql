WITH d AS (
  SELECT max(valuation_date) AS end_day FROM valuation_daily_index_member
),
s AS (
  SELECT max(valuation_date) AS start_day FROM valuation_daily_index_member, d WHERE valuation_date <= date_sub(d.end_day, 30)
),
e AS (SELECT m.company_id, m.price_close, m.market_value_amount FROM valuation_daily_index_member m JOIN d ON m.valuation_date = d.end_day),
b AS (SELECT m.company_id, m.price_close, m.market_value_amount FROM valuation_daily_index_member m JOIN s ON m.valuation_date = s.start_day)
SELECT c.gics_sector_name AS sector_name,
  sum(e.market_value_amount) / 1e12 AS market_value_trillion,
  sum(b.market_value_amount * e.price_close / b.price_close) / sum(b.market_value_amount) - 1 AS change_ratio
FROM e JOIN b ON e.company_id = b.company_id
JOIN silver_domain_investments.company c ON c.company_id = e.company_id
WHERE c.gics_sector_name IS NOT NULL
GROUP BY c.gics_sector_name ORDER BY market_value_trillion DESC
