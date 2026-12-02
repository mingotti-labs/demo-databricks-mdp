## Why

The user will show the monitor dashboards to other people (2026-12-02). The pages should read from the summary to the
detail, and the market's moves should be visible at a glance, not only in tables. The Inflation-Deflation Monitor does not
need its own Company Deep Dive.

## What Changes

- **Market Climate Monitor**, pages in this order:
  1. *Overview* (was "Market Climate Monitor"): the answers table gets a "Measured on" column, the day the answers come
     from. The date at the top is unchanged (default today; the latest climate day on or before it).
  2. *Climate Deep Dive*: a sector map and a company map, above the existing tables. Tile size is market value, colour is
     the price change over the chosen period, and each tile shows the name, the change and the P/E. A click on a sector
     tile shows its companies in the company map. A *Period* choice: 1W, 30D (default), 3M, 6M, 12M, YTD.
  3. *Sector Deep Dive* (was page 4): a company map of the chosen sector, with the same period choice.
  4. *Company Deep Dive* (was page 3), unchanged.
- **Inflation-Deflation Monitor**: the first page is renamed *Overview* (was "Inflation-Deflation Monitor"); the Company
  Deep Dive page is removed. The Strategy Monitor keeps its Company Deep Dive.
- The maps are Vega-Lite custom visualizations whose tile positions come from the dataset query (Vega-Lite cannot lay out
  a treemap and the dashboards refuse full Vega, probes V1-V3).
- Not in this change: links from a tile to Company Deep Dive (refused or not working, probe V3), the ETF deep dive
  (later), the commodity star (unchanged, the user's rule), the dashboards' overall look (a later brainstorm).

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `gold-market-climate`: the Market climate dashboard (page names and order, the "Measured on" column, the maps); the
  Company Deep Dive requirement (no longer in the Inflation-Deflation Monitor).
- `gold-inflation-deflation`: the Inflation-Deflation Monitor dashboard (first page named Overview, no Company Deep Dive).

## Impact

- Code: `src/common/market_climate_dashboard.py`, `market_climate_queries.py`, `inflation_dashboard.py`, a new
  `src/common/market_map.py` (layout query and the map widget); generated `src/dashboards/*.lvdash.json` and the Genie
  file (`ds_answers` is an example query); tests in `tests/common/`.
- Table slots: none (queries only). Quota 476 of 500 on 2026-12-02 (stop line 488).
- Runs: none; the dashboards are redeployed by the merge. Data: `valuation_daily_index_member` holds about 13 months in
  dev (from 2025-10-28), so 12M fits.
- Probes V1-V3 (`references/poc/vega-treemap/`, register `references/docs/registers/probes.md`) are committed with this
  proposal.

## Cross-repo dependencies

None.

## Model

Sonnet for implementation: the layout query, the widget and the interactions were proven in dev (probes V2, V3); the rest
is page order, names and one column.
