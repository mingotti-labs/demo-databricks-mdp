## 1. Map module (D1, D2, D4, D5)

- [x] 1.1 `src/common/market_map.py`: the layout query function (D2) over an `items` CTE; tests in `tests/common/test_market_map.py` check the text has the window per `level_code, group_key` and the top-3 rule; run the query in dev for every period and check per group: x within each row sums to 1, rows stack from 0 to 1, the three largest are on row 0
- [x] 1.2 The period and change CTEs (D4): end day from `VALUATION_AS_OF`, start per `:window_code`, change from `price_daily.price_close_adjusted`; test that every period code is handled; in dev, check no member on both days lacks an adjusted close
- [x] 1.3 The map widget builder (D5), with and without the sector selection; test the widget passes `custom-vega-viz` with `jsonSpec.type == "vega-lite"`, lists the dataset fields, and has no `href`

## 2. Market Climate Monitor (D3, D6, D7)

- [x] 2.1 `market_climate_queries.py`: `ds_market_map`, `ds_sector_map`, `ds_map_periods`; map datasets added to `DATE_DATASETS` and given `window_code` (and `sector_name` for `ds_sector_map`) parameters; `ds_answers` adds `measured_date`; tests for the parameters
- [x] 2.2 `market_climate_dashboard.py`: page order climate, deep-dive, sector-deep-dive, company-deep-dive, filters; `climate` shown as "Overview" with "Measured on" in the answers table and the page text updated; Climate Deep Dive gets the period filter, sector map and company map above its tables; Sector Deep Dive gets the company map and a period filter, its sector filter also bound to `ds_sector_map`; test the page names and order
- [x] 2.3 `uv run python cicd/build_dashboards.py`; `uv run pytest` passes (including the generated-files check)

## 3. Inflation-Deflation Monitor (D8)

- [x] 3.1 `inflation_dashboard.py`: first page shown as "Overview", no Company Deep Dive page, datasets or parameters; `test_company_page.py` expects the page in the Market Climate and Strategy dashboards only; regenerate; `uv run pytest` passes

## 4. Check in dev

- [ ] 4.1 `databricks bundle validate`; draft PR deployed to dev by `deploy-dev`
- [ ] 4.2 Open both dev dashboards with the user: page names and order; "Measured on" equals the "Climate as of" day; every period recolours the maps; a sector click shows its companies; Sector Deep Dive's map follows its sector filter; tiles carry name, change and P/E; no Company Deep Dive in Inflation-Deflation

## 5. After merge

- [ ] 5.1 prd: CI deploys the dashboards; open the prd Market Climate Monitor and check 12M has data
- [ ] 5.2 Archive; memory
