# Probes Register

A probe is a small throwaway experiment, run in dev before a design depends on
an assumption: what it asks, how it was run, what it showed. Each change records
its probes in its own `design.md`; this register lists them all in one place, so
a later change can find out what is already known instead of asking again.

**How to add one**: when a change runs a probe, add a row here in the same PR
that records its result in the change's `design.md`. A probe that failed or
disproved the plan belongs here too; those are the useful ones.

**Method**: a scratch pipeline or notebook in dev, usually on a copy of real
tables in the dev-only `pattern_bronze_publish` schema (or `zz_` tables), the
production code untouched. Scratch objects are dropped afterwards, with approval.

**Result**: *pass* (the assumption held), *pass with a constraint*, *fail*
(the design changed), *probe error* (the experiment was wrong, not the idea).

## Moving tables between pipelines

Change `acnc-two-pipelines` (2026-10-19). Record: its `design.md` "Probes".

| Probe | Question | Result |
|---|---|---|
| P1 | Does moving an Auto CDC SCD2 target (with a closed version) to another pipeline with `ALTER STREAMING TABLE ... SET TBLPROPERTIES('pipelines.pipelineId'=...)` keep its history? | Pass. Rows and closed versions unchanged; an unchanged rerun adds no version; one changed key adds exactly one. |
| P2 | What happens if the old pipeline still defines the table and runs after the move? | Pass (safe failure): `Table ... is already managed by pipeline <destination>`; nothing harmed. |
| P3 | Does deleting the emptied source pipeline keep the moved tables? | Pass with a constraint: tables stay, but `bundle deploy` refuses to delete a pipeline without `--auto-approve`, so delete it before the PR merges. |
| P4 | Does a two-part `name="schema.table"` resolve, and an in-pipeline read of another schema's dataset? | Pass. |
| P5 | Does `pipelines.reset.allowed=false` stop a full refresh from truncating an SCD2 table? | Pass: the full refresh is refused, a normal update runs, history kept. |

## Tagging tables with their design pattern

Change `design-pattern-table-tags` (2026-10-22).

| Probe | Question | Result |
|---|---|---|
| P1 | Can the run-as principal `ALTER STREAMING TABLE ... SET TAGS` with no `APPLY TAG` grant? | Pass. |
| P2 | Do the tags survive the next pipeline refresh? | Pass. |

## Timestamps stamped only on changed rows

Change `correct-platform-timestamps` (2026-10-22 to 10-23). Record: its archived `design.md`.

| Probe | Question | Result |
|---|---|---|
| P1 | When a dataset is removed from a pipeline's code, is its table dropped? | Pass: the table stays with its rows, still tied to the pipeline, so a migration must copy it out. |
| P2 | Does a null-safe SCD2 `MERGE` write only changed rows? | Pass: two unchanged runs wrote 0 rows (snapshot Auto CDC rewrote 65,907 current rows); a change closed one version and inserted one. Later retired. |
| P3 | Does a full rebuild that compares with the previous table keep `transformed_timestamp` on unchanged rows? | Pass. Now the Silver Normalised standard (`rebuild.py`). |
| P4 | Does Silver Landing read only changed rows from the SCD2 table's change feed? | Pass: Landing equals a full read; only changed rows are restamped. |
| P5 | Does standard snapshot Auto CDC without `ingested_timestamp` write 0 rows on an unchanged load? | Pass. This is the bronze full pattern. Root cause of the original bug: that per-load column passed in as untracked. |
| P6 | Can a function source pass raw's exact fetch time as the snapshot version? | Pass in the probe (version must be cut to the millisecond), **unusable in the real pipeline**: a function source cannot read a dataset defined in its own pipeline (`REFERENCE_DLT_DATASET_OUTSIDE_QUERY_DEFINITION`). The probe's raw lived outside the pipeline, which hid it. |
| P7 | Does Landing from the P5 table's change feed get only changed rows? | Pass. |
| P8 | Can streaming Auto CDC read raw? | Fail by design: a materialized view cannot be streamed (`STREAMING_FROM_MATERIALIZED_VIEW`). |

**Lesson from P6**: probe the real shape. A probe whose inputs differ from the
production pipeline's (here: raw inside or outside the pipeline) can pass for
the wrong reason.

## Rolling the pattern out

Change `rollout-bronze-full-pattern` (2026-10-23).

| Probe | Question | Result |
|---|---|---|
| P1 | Is `delta.enableChangeDataFeed` applied through `table_properties` to an SCD2 table that already exists and is pipeline-owned (ungm)? | Pass: the property is set, and Landing loaded every row once. |
| P2 | Does iso's deduplicated view, without the stamp, write 0 rows on an unchanged second load? | Pass. |

## Landing from an SCD1 table

Change `refactor-airroi-clickstream-neon` (2026-10-23).

| Probe | Question | Result |
|---|---|---|
| P1 | Does the change feed of an Auto CDC SCD1 target feed a Landing streaming table (inserts and updates, nothing on an unchanged run)? | Pass: 600 rows loaded; a new event gave 1 insert and a re-sent event 1 update in both tables; Landing equals SCD1; only changed rows were restamped. A first attempt looked like a failure and was a probe error: the raw `timestamp` is a string with a `T` separator, and my edited value (space separator) sorted as older. |

## Moving tables from a human pipeline to the service principal

Change `dev-runs-as-service-principal` (2026-10-29). Record:
`references/poc/pipeline-ownership/README.md` (scripts and data alongside).

| Probe | Question | Result |
|---|---|---|
| O1 | Can the human (workspace admin, table and catalog owner) move a table from its own pipeline to the SP's? | Fail: `DESTINATION_PIPELINE_PERMISSION_DENIED`; one identity must own and run both pipelines. |
| O2 | Can the human run a job as the SP (`run_as`)? | Fail: needs `servicePrincipal.user` on the SP. |
| O3 | Can a pipeline's owner be changed to the SP? | Fail: `Only metastore admins can change pipeline owner`; the metastore owner is `System user`. |
| O4 | Does deleting a pipeline drop its tables? | No: the tables stay, pointing at the deleted id (regular pipelines, five times). |
| O5 | Does a new pipeline adopt the left-behind tables? | No: `already managed by pipeline <deleted id>`. |
| O6 | After the source is deleted, does the move work, and does a moved Auto Loader table keep its checkpoint? | Pass: only the destination's owner is checked; rows and SCD1 state kept, only the new file read. |
| O7 | Can a pipeline table be handed over with `OWNER TO`? | Fail: `CHANGE_OWNER_NOT_ALLOWED_FOR_PIPELINE_TABLE`; the owner follows the pipeline's run-as. |
| O8 | With the human pipeline deleted and the SP granted `ALL PRIVILEGES, MANAGE`, can the SP move the tables to its own pipeline? | Fail: `User is not an owner of Pipeline '<deleted human pipeline>'`. No human-to-SP move without a reload; dropping and replaying the volume restored Yahoo bronze with identical counts. |

## Dividend portfolio sources

Change `dividend-portfolio-probes` (2026-10-25). Record: its `design.md`
"Probe results". Scripts: `references/poc/dividend-portfolio/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Can serverless reach Wikipedia, FMP, SEC, Yahoo, RBA and FRED? | Pass: every host answered. |
| P2 | How many tables does the metastore hold? | Pass: 301 (272 in `mdp_dev`/`mdp_prd`, 28 in `samples`); about 200 to 230 left. |
| P3 | Can the Wikipedia S&P 500 page be parsed? | Pass with a constraint: 503 rows, 500 CIKs, every date added parses; read CIK as text; `BRK.B` uses a dot; the changes table is gone from the page. |
| P4 | Does the FMP free plan give the S&P 500 list and dividend pay dates? | Fail: the list is paid (402), dividends only for some symbols (KO yes, O and BRK-B refused), calendar with a date range paid. FMP dropped from version one. |
| P4b | Is the FMP dividends calendar free without a date range? | Fail for the story: 44 symbols only, the free sample. |
| P5 | Do SEC company facts cover the ranking's figures? | Pass with constraints: concepts vary by company and over time (take the latest fiscal year); banks, insurers and REITs lack some figures; XOM's ticker and CIK now point to a new holding company with no 10-K, history under the old CIK. |
| P6 | Does `yfinance` fetch the whole index from serverless? | Pass: 503 tickers, no blocking; 1-year prices in one bulk call (54 s), full dividends (142 s), options for 502 (36 s). |
| P6b | Does `yfinance` give dividend pay dates? | Pass: `Ticker.calendar` has the next pay date for 413 of 420 payers, matching FMP for KO and JNJ; only the next one, so history builds weekly. |
| P7 | What do SEC company facts look like in long form for the mapped concepts? (change `sec-company-facts`, its P1) | Pass: about 2,250 rows and 600 KB per company, 1.14 million rows and 313 MB for 505; `cik, taxonomy, concept, unit, accn, start, end` is unique; `start` empty on point-in-time values. |
| P8 | What do Yahoo prices, dividends, calendar and options look like for 20 symbols? (change `yahoo-market-data`, its P1) | Pass with a constraint: keys `symbol, date` and `symbol, ex_date` unique; calendar gives `Dividend Date` and `Ex-Dividend Date`; ETFs have no calendar; option open interest is 0 on every strike (even AAPL) while volume is filled in, so volume is the activity measure. |
| P8b | Does the incremental Yahoo fetch work: only new days, a manual reload, resuming a repaired run? (change `yahoo-market-data`, its P2) | Pass: second run 1,034 price rows (two days per symbol), no calendar version; `reload_symbols=AAPL` reloads 252 days and AAPL's events; a run cancelled after 100 symbols and repaired keeps `{{job.run_id}}` and fetches only the other 417. |

## One Silver Landing schema

Change `single-silver-landing-schema` (2026-10-30). Record: its `design.md` "Probes"; scripts in `references/poc/single-silver-landing-schema/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Does a deployed pipeline accept a new default `schema:` and keep working? | Pass: `pipelines update` accepted it, the next update completed, the qualified-name table stayed with the same pipeline. |

## RBA rates

Change `rba-rates` (2026-10-31). Record: its `design.md` "Probes"; scripts in `references/poc/rba-rates/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Can serverless download RBA tables F11.1, F1, F2 and F5, and does the parser read them? | Pass: HTTP 200 for all four; 18,938, 46,902, 16,298 and 7,824 rows; first dates and the named series as expected. |

## FRED rates

Change `fred-rates` (2026-10-31). Record: its `design.md` "Probes"; scripts in `references/poc/fred-rates/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Can serverless call the FRED API with the key from the `fred` secret scope, and what do `series` and `series/observations` return for `DGS10`? | Pass: HTTP 200; 16,913 observations in one call from 1962-01-02 to 2026-10-29, 721 with the value `.`; `realtime_start/end` echo the request day; an unknown series is HTTP 400 with a JSON message. |
| P1b | Which FRED series is the Fed's policy rate, and how does it differ from `DGS10`? | Pass: `DFEDTARU` / `DFEDTARL` (target range, daily since 2008-12-16) were 4 / 3.75 on 2026-10-30, `DFF` (effective) 3.88, `FEDFUNDS` (monthly) 3.75; `DGS10`, the 10-year market yield, was 4.98. Different measures. |

## ISO market identifier codes

Change `iso-mic` (2026-10-31). Record: its `design.md` "Context"; scripts in `references/poc/iso-mic/`.

| Probe | Question | Result |
|---|---|---|
| P1 | What does the ISO 10383 CSV hold: key uniqueness, date format, rows per type and status? | Pass: 2,889 rows, `MIC` unique, 1,596 operating and 1,293 segment rows, 2,313 active, 574 expired, 2 updated; dates `YYYYMMDD`; country filled on every row. |
| P2 | What is the file's encoding, and which rows name an operating market that has no operating row? | UTF-8 without BOM, no charset in the header (`requests` would guess ISO-8859-1); 8 expired segments name a removed operating market, no operating row does. |

## Silver Domain: investments

Change `silver-domain-investments` (2026-10-31). Record: its `design.md` "Probes"; scripts in `references/poc/silver-domain-investments/`.

| Probe | Question | Result |
|---|---|---|
| P1 | For each current S&P 500 CIK, which new concepts appear in a 10-K ending in the last 18 months? | Pass: of 500, `Liabilities` 358, `AssetsCurrent` 417, `PreferredStockValue` 219, earnings per share 480; the liabilities fallback inputs exist for 139 of the 142 without `Liabilities`. |
| P2 | Which market does each current S&P 500 symbol trade on, per SEC `company_tickers_exchange.json` and per Yahoo? | Pass: both cover all 503 and agree on every one: 345 `XNYS`, 157 `XNAS`, 1 `XCBO`; Yahoo is the chosen source (no new table). |

## world-indexes (exploration, before a proposal)

Scripts and results in `references/poc/world-indexes/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Does Yahoo serve a daily price series for one index per major exchange? | 31 of 36 symbols return full history to 2026-10-30 (e.g. `^GSPC` from 1927, `^N225`, `^FTSE`, `^HSI`, `^BVSP`, `^AXJO`, `^NZ50`, `FTSEMIB.MI`). Failed or nearly empty: Saudi `^TASI.SR` (1 row), Thailand `^SET.BK` (1 row), Russia `IMOEX.ME` (empty), Sweden `^OMXS30` (empty); Argentina `^MERV` stops on 2026-10-16 and has no currency. Index volume is 0 on many days. |
| P2 | Are there other Yahoo symbols for those five gaps? | Sweden `^OMX` works (from 2008). Saudi, Thailand, Argentina only through USD ETFs (`KSA`, `THD`, `ARGT`) or one stock (`2222.SR`); Russia has nothing current (`MOEX.ME` stops 2026-07-09 with no close). |

## macro-prices (exploration, before a proposal)

Daily gold and commodity prices, US and Australian CPI (2026-11-02). Scripts and results in `references/poc/macro-prices/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Which Yahoo symbols give daily gold and commodity prices, and does their exchange map to a market? | CRB is `^TRCCRB` (from 1994, exchange `FGI`); `^CRB` and `^BCOM` fail. Daily: `GC=F`, `SI=F`, `HG=F` (`CMX`), `CL=F` (`NYM`), `^SPGSCI` (`SNP`), all from 2000 or earlier. ETFs `GLD`, `IAU`, `DBC`, `GSG` map to `XNYS` (`PCX`); `CMX`, `NYM`, `FGI`, `SNP` are not in `YAHOO_EXCHANGE_TO_MARKET`. |
| P2 | What do the FRED US CPI series hold? | `CPIAUCSL` (from 1947), `CPIAUCNS` (from 1913), `CPILFESL` (from 1957): monthly, dated the 1st of the month, last 2026-09-01. |
| P3 | What does RBA table G1 hold, and does the RBA parser read it? | Quarterly only (CPI index `GCPIAG`, base Sep 2025 month = 100, and four year-ended % series), from 1922, dated the quarter's last day as `30/09/2026`, with empty future rows. `parse_table` fails: it expects `03-Jan-2023` dates. |
| P4 | Does the ABS Data API (no key) serve the complete monthly CPI? | Yes, dataflow `ABS,CPI,2.0.0`, key `MEASURE.INDEX.TSEST.REGION.FREQ`: monthly all groups Australia `1.10001.10.50.M` from 2024-04 only (30 rows to 2026-09); quarterly `1.10001.10.50.Q` from 1948-Q3. No seasonally adjusted monthly series under `TSEST` 20. Structure URLs take `/ABS/CPI/2.0.0`, data URLs `ABS,CPI,2.0.0`. |
| P5 | Do the 8 commodity symbols get through the Yahoo fetch's own steps (bulk prices, actions, calendar, options)? | Pass for all 8 (`^TRCCRB`, `^SPGSCI`, `GC=F`, `SI=F`, `HG=F`, `CL=F`, `DBC`, `GSG`): prices and a calendar row with the exchange code; the calendar call prints "No fundamentals data found" and returns empty (as for `^VIX`). Only `DBC` and `GSG` have options; `DBC` has 9 events. `XNYM` and `XXXX` ("NO MARKET (E.G. UNLISTED)") are rows of `silver_domain_investments.market`. |
| P6 | Does `yf.download` with `start=1970-01-01`, as the fetch calls it, return each new commodity symbol's full history? | Pass: `^SPGSCI` 10,792 rows from 1984-01-03, `^TRCCRB` 8,174 from 1994-01-03, `GC=F`/`SI=F`/`HG=F` about 6,570 from 2000-08-30, `CL=F` 6,577 from 2000-08-23, `DBC` 5,218 from 2006-02-06 (9 distributions), `GSG` 5,103 from 2006-07-21; about 53,000 rows in all. |
| P7 | Do P4's two ABS CPI series requests work from serverless? | Yes, both 200 in 0.3 s: `1.10001.10.50.Q` 313 rows (1948-Q3 to 2026-Q3, last 103.64, 59 KB) and `1.10001.10.50.M` 30 rows (2024-04 to 2026-09, last 104.34, 6 KB). No empty `OBS_VALUE`. The label columns `Measure`, `Index`, `Adjustment Type`, `Region`, `Frequency`, `Unit of Measure`, `Reference Base Period` are present (base `Sep 2025 = 100.0`). |

## neon-clickstream-to-patterns

neon and clickstream moved to the patterns bundle (2026-11-04). Scripts and logs in `references/poc/table-cleanup/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Do the neon and clickstream pipelines run from the patterns bundle as the human, and pass their verify jobs? | Yes (`neon-clickstream-to-patterns`, 2026-11-04): neon seed 200/50/500/1,240, Lakeflow Connect through `neon_dev` as the human, counts equal Neon's; clickstream batch 3 with a new field absorbed, 800 rows, 600 with `device_type`. Nine slots used (483 to 492). |
| P2 | What does `bundle destroy` of the patterns bundle leave behind? | 19 resources deleted. The Lakeflow Connect tables go with their pipeline but their hidden `__materialization_mat_*` twins stay; the Auto Loader table and its twin stay. Dropped with approval; `references/poc/table-cleanup/` has the scripts and logs. |

## market-climate (story probes, before change 1)

10-year inflation-adjusted P/E with real data (2026-11-04). Notebook, scripts and results in `references/poc/market-climate/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Does the 10-year inflation-adjusted P/E give sensible values from our tables? | Yes: Apple's 10 10-Ks, CPI and factors give a 10-year average of 90.82 bn in today's money, P/E (10-year) 54.4 against trailing 38.3; the index (458 members) gives P/E (10-year) 40.8 and trailing 24.7, close to published CAPE in late 2025. History empty (see P2). |
| P2 | Why is P1's history empty, and why do some members have no market value? | Prices start 2025-10-28 for every member and SPY (a new symbol loads 365 days). 42 members have no cover share count on their latest filing (24 had one on an older filing); VYLR has no SEC data. Median member has 16 years of 10-Ks; 444 of 503 have a year end by 2016. |
| P3 | Why do share-class companies have no share count? | SEC sent no share facts for the latest filings of MA, NKE, UPS, FOXA, HSY; their last cover totals are from 2010 (MA, UPS), 2015 (NKE), 2019 (FOXA). HSY's `CommonStockSharesOutstanding` is one class only. Company facts leave out per-class values. |
| P4 | Does SEC report weighted average basic shares for them? | Yes, current to 2026: MA 883 m, NKE 1.48 bn, UPS 850 m, FOXA 421 m, GOOGL 12.17 bn, AAPL 14.66 bn; not HSY (stops 2015). |
| P5 | After `shares-outstanding-all-classes`, how many index members still have no share count? | 8 of 500 (dev, 2026-11-04; was 42): ARES, BRK.B, ERIE, HSY, STZ, TSN, V and VYLR (no SEC data). 459 have a cover count, 485 a weighted average, 492 either. MA 875 m, NKE 1.48 bn, UPS 851 m, FOXA 421 m. GOOGL's two counts (12.29 bn cover, 12.26 bn average) agree. |

## market-climate-silver

Column descriptions on materialized views (2026-11-04, dev, throwaway pipeline). Script and result in `references/poc/market-climate-silver/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Can `@dp.materialized_view(schema=...)` describe only some columns? | No: a partial `schema=` fails ("user-specified schema that is incompatible with the schema inferred from its query"). Listing every column with a `COMMENT` works and the comments reach Unity Catalog. || P2 | Do the new silver columns give the expected values in dev? | Yes (2026-11-04): Apple's FY2025 10-K row has 10 years, CPI 324.8, plain average 76.35 bn and inflation-adjusted 87.55 bn, equal to the story probe's figures; its FY2026 row (filed 2026-11-03) 84.99 / 97.66 bn at CPI 336.94. 444 of the current rows have 10 years. A period ending 2025-10-31 uses CPI 324.8 (September, October has no value). `^GSPC`: 14,332 rows from 1970-01-02 to 2026-11-03, close 7,568.92 above its 200-day average 7,315.89, slope +1.10%. |

## market-climate-gold

The gold queries and tables with real data (2026-11-04, dev). Scripts and results in `references/poc/market-climate-gold/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Does the valuation query give sensible figures? | Yes: 256 days from 2025-10-28; on 2026-11-03 489 of 500 members used (8 without a share count, 52 with fewer than 10 years), market value 66.5 tn, trailing P/E 24.4, plain 10-year 47.1, inflation-adjusted 10-year 40.0. The story probe (2026-11-02, 458 members) had 40.8 and 24.7. |
| P2 | Do the signals follow the rules? | Yes: no light disagrees with its yes count; the 2022-2023 Fed hike run is 2022-03-17 to 2024-01-26 (last hike 2023-07-27 plus 6 months). Found: the Fed series lags a few days, so the answer uses the latest observation up to 7 days old; climate rows then reach the last valuation day. |
| P3 | What do the built tables hold? | 256 valuation rows; signals from 1970 (trend), 2008-12 (Fed), 2025-10-28 (valuation, climate). Latest day red (sell) in both lenses, 3 of 3 yes. Over the 256 days both lenses are red on 243 days and yellow on 13: the 10-year ratio stays above 30. |
| P4 | Are the tags and descriptions in Unity Catalog? | Yes: `design_pattern = gold_materialized_view_sql` on both tables; 16 of 16 and 15 of 15 columns described. |

## market-climate-dashboard

The member valuation table, the renames and the dashboard queries (2026-11-05, dev). Scripts and results in `references/poc/market-climate-dashboard/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Do the new queries and then the new tables equal the old tables? | Yes, both times: valuation 256 rows and signals 38,286 rows, no row only in one side, every `ingested_timestamp` equal. Old tables and their hidden copies dropped in dev afterwards (approved). |
| P2 | Does the member query give sensible figures? | Yes: 128,000 rows (500 members x 256 days); on 2026-11-03 489 used, 7 `no_share_count`, 2 `no_net_income`, 1 `no_filing`, 1 `no_ten_year_average`; Nvidia pushes the P/E up most (+2.38), JPMorgan Chase down most (-0.62). |
| P3 | Does every dashboard dataset query run with the dashboard's catalog and schema defaults? | Yes, all 17, with the date and sector parameters bound; silver tables are reachable by two-part name. Latest day member sums equal the index row (differences 0.00). |
| P4 | Can the CI principal deploy a dashboard? | Yes with the warehouse id; a lookup by name fails (`databricks-sql-access` entitlement missing for the principal, 403 on listing warehouses). A dashboard created with `--json` shows no dataset catalog. |

## market-climate-genie

The Genie agent as code (2026-11-05, dev). Scripts and results in `references/poc/market-climate-genie/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Can the CI principal deploy a `genie_spaces` resource, and is `${var.catalog}` filled in inside `serialized_space`? | Create: yes (agent made on `c36e1ff0d4e62a24`, table `mdp_dev.gold_analytics_gateway.monitor_daily_signal`, `users` `CAN_RUN`). The next deploy FAILS at planning: reading the agent returns 403 `You need the aclPath entitlement: /sqlanalytics` because the principal has only `workspace-access`. Needs `databricks-sql-access` on the principal: granted by iac `cicd-sp-sql-access` (PR #83, applied 2026-11-05); after it the redeploy passes and the agent shows all five tables, 13 examples, 3 joins, 6 benchmarks. The API joins the `content` array with no separator, so each instruction line ends with a line break. A resource key must be unique across resource types (`market_climate_genie`, not `market_climate`). |
| P2 | Does every example and benchmark SQL of the agent run in dev with the catalog filled in? | Yes, all 13 examples and 6 benchmarks (`p2_result_dev.txt`). Latest day 2026-11-03: both lights red 3/3, index P/E 40.0458, EQT 749.74 against 12.78 trailing, 11 members left out. |
| P3 | Does Genie's own benchmark evaluation pass in dev? | First run 5 of 6: "Why is EQT's P/E so high?" was marked missing columns because Genie answered with the step-by-step table (right numbers, different shape) and the expected SQL wanted four columns in one row. The benchmark now asks for the two P/E figures; the explanation is left to the user check (P4). Second run 6 of 6 (`p3_eval_results_dev_run2.json`). |

## inflation-deflation-monitor

The inflation/deflation stars and their silver inputs (2026-11-05). Scripts and results in `references/poc/inflation-deflation-monitor/`.

| Probe | Question | Result |
|---|---|---|
| P1 | Does dev get the full history of the eight commodity benchmarks? | Not at first: `reload_symbols` restarted from the symbol's first stored day (2025-11-03 in dev), so nothing changed. After `plan()` loaded all history for a reloaded benchmark, the second run gave dev the same first dates as prd (1984 `^SPGSCI`, 1994 `^TRCCRB`, 2000 futures, 2006 funds), one day more recent data than prd. |
| P2 | Does the `market_rate_indicator_daily` query give the right figures? | Yes, on dev: the Fed 200-day average on 2026-09-30 equals a hand average (3.646350); the CPI change for September 2026 is 0.585110 on every day until the next reading; the real rate equals its two parts. The first hand check differed because FRED had no reading yet for 2026-10-30 (the query carries the last one). The 52-week window gives EQT 68.239998 and 47.939999, as the dashboard. |
| P3 | What ratings does the rule give over prd history? | About 250 rated days a year from 2001-06-18 (limited by gold futures, which start 2000-08), not 1994 as expected. Few deflation days: 4 days in 2015 and none in 2009 (the commodity and gold stars were on). 2004-2006 and 2010 mostly 3-4 stars. The monthly CPI change must be exempt from the 7-day age rule (the first run kept only 36 days a year). Latest day 2026-11-03 on prd data: 3 stars (commodities, consumer prices, interest rates on, gold off), Inflation Danger. |
| P4 | Do the dashboard and agent queries run, and does the agent pass its benchmarks in dev? | All 34 dashboard dataset queries (22 Market Climate, 12 Inflation-Deflation Monitor) and all 30 agent example and benchmark queries run on dev (`p4_dashboard_queries_dev.txt`). The first benchmark evaluation was 8 of 9: "How many inflation stars are on today?" got the right count (3) but the expected SQL returned two columns; narrowed to the count, the next run was 9 of 9 (`p3_eval_results_dev_run4.json`). Dev after `run_investments verify=true`: rating 3 (Inflation Danger) on 2026-11-03, the same as the prd-history probe; market climate rows unchanged (plus one new day); EQT 52-week figures unchanged (68.24, 47.94); table quota 484. |

## currency-monitor

The Currency Monitor part 1 (2026-11-05, 2026-11-06). Scripts and results in `references/poc/currency-monitor/`.

| Probe | Question | Result |
|---|---|---|
| P0 | Do the FRED series exist, and from when? | Yes, all 25 (plus Sweden's): daily exchange rates from 1971 (euro from 1999, yuan from 1981), broad dollar index from 2006, ECB rate from 1999, OECD 3-month and 10-year rates monthly. Stale on FRED: the euro area 10-year (last 2026-01); the short-term call money rates of Switzerland, New Zealand, China and Sweden stop between 2020 and 2025 (their 3-month rates are current); China has no 10-year (`p0_fred_series.txt`). |
| P1 | Do dev's FRED and Yahoo loads give the new series? | FRED yes (32 series, the new ones from their first dates). Yahoo no at first: the fetch turned `DX-Y.NYB` into `DX-Y-NYB` (dots become dashes for share classes), so Yahoo returned nothing. After the rule changed to a one-letter share-class suffix only, the index loaded from 1971-01-04 (14,180 days). Its exchange code `NYB` needed a mapping to the no-market code before the silver checks passed. |
| P2 | Is a cross rate right, and did the inflation series change? | CHF in AUD on 2026-10-30: table 1.726438, by hand 1.7264377. The inflation series equal prd's except the 200-day averages of three derived series, which differ by at most 8.3e-7 because they are now carried at 12 decimals; the values and all inflation signals are identical. |
| P3 | Does the dollar trend look right over history? | DXY strong on 94% of days in 2015 and 92% in 2022, 18% in 2025; the broad index agrees in direction most years (98% in 2022). 13,880 rows per currency from 1971 (euro from 1999, yuan from 1981). |
| P4 | Do the dashboard and agent queries run, and does the agent pass its benchmarks? | All 43 dashboard queries and all 39 agent queries run in dev (`p4_dashboard_queries_dev.txt`). Evaluation: 10 of 12, then 11 of 12, then 12 of 12 (`p3_eval_results_dev_run7.json`) after the instructions asked for both lenses when none is named and for the date of an interest reading, and one benchmark was aligned to the example's answer shape. |
| P5 | Can the agent answer "which country can deliver the highest yield considering its currency and interest rate, as a ranking table"? | Asked as is (`ask_yield_ranking_dev.json`) it answered, but added a short-term rate in percent to the currency's distance from its 200-day average as a fraction, so the ranking was the rate ranking, against the US dollar only. After the Yield Deep Dive (short-term rate plus the 12-month change in the base, percent) and its method as an instruction and example, the same question gave the sound ranking (AUD 4.6, CNY 0.9, GBP -1.6, USD -3.2, CAD -4.2; `ask_yield_ranking_dev_after.json`); it did not add the backward-looking caveat the instruction asks for. 45 dashboard queries run, evaluation 13 of 13 (`p3_eval_results_dev_run8.json`). |

## strategies (design 2026-11-06; change strategy-inputs)

Scripts and results in `references/poc/strategies/`.

| Probe | Question | Result |
|---|---|---|
| P0 | Does Yahoo return full daily history for the bear funds? | Yes, all five (`p0_result.txt`): SQQQ (NGM) from 2010-02-11, PSQ, SH (PCX) from 2006-06-21, SDS from 2006-07-13, SPXU from 2009-06-25; both exchange codes already map. |
| P1 | How would strategy 001 have fired on prd, 2025-10-29 to 2026-11-04? | 54 weeks with a climate row, 51 with a red light, 14 setup weeks (red and the S&P 500 below five weeks earlier); no week fell 2.5% or more and no interim day did, so no entry (`p1_result_prd.txt`). The climate lights start 2025-10-29, so the history is one year. |
| P2 | Which SEC revenue concepts do companies report? | Several, and companies switch (`p2_result.txt`): Apple the contract concept since 2018 (`SalesRevenueNet` before), NVIDIA and Realty Income `Revenues`, Palantir only the contract concept, JPMorgan `RevenuesNetOfInterestExpense` on its latest filings, Berkshire both. Silver picks a concept per filing, so a priority list works. |
| P3 | How often do current members close six straight weeks down? | On prd for the same year: a streak reached six 150 times (125 under a red light), 135 of 500 members (`p3_result_prd.txt`); price-to-sales above 15 is not applied yet (no revenue). |
| P4 | Do the strategy-inputs figures work in dev? | Revenue on 487 of 500 members, price-to-sales on 476; the ratio equals price x shares / revenue by hand; all five funds have prices from 2006-2010 to 2026-11-06; index P/E on 2026-10-30 24.84 / 47.58 / 40.36 in dev against 24.83 / 47.56 / 40.34 in prd (487 against 488 used members, KVUE; the change only adds columns) (`p4_result_dev.txt`). |
| P5 | Why did the dev verification fail on KVUE? | Yahoo returns nothing after 2026-10-30: Kenvue stopped trading when Kimberly-Clark's acquisition closed and it left the S&P 500 on 2026-11-04 (Okta joined). Wikipedia's list was refreshed with `run_wikipedia`, then `run_yahoo` loaded Okta (`p5_kvue_result.txt`). The first dev failure of the same run was the stale-data guard: RBA had not been loaded since 2026-10-30 (older than 7 days), fixed by `run_rba`. |
| P6 | Why is Camden's price-to-sales 666? | Camden books its revenue (1.57 bn) under `OperatingLeaseLeaseIncome`, and the mapped contract concept is a 14.9 million sub-line (`p6_result_dev.txt`, `p7_result.txt`). CPT, MTB, HBAN and IBKR have a revenue below their net income. Guard added: no price-to-sales when revenue is below net income; members above 15 went from 17 to 14. |
| P7 | Which revenue-like concepts does Camden report? | `OperatingLeaseLeaseIncome` 1.57 bn is its total; the only mapped revenue concept it uses is a 12.97 million sub-line (`p7_result.txt`). |
| P8 | Is `revenue` ever the same figure as `net_income`? | No: of 26,488 filings with a revenue none equals net income; 154 are below it (the partial-revenue cases the guard handles), one is negative; Apple, Microsoft, NVIDIA, JPMorgan, Walmart and Exxon look plausible (`p8_result_dev.txt`, sizes only, not compared line by line with the filings). |
| P9 | What does the strategy events query give? | Dev and prd tables (read only, `p9_result_dev.txt`, `p9_result_prd.txt`): strategy 001 six setup periods and one entry (week to 2026-11-06, -2.7%); strategy 002 108 setup starts over 42 symbols, 94 (dev) or 95 (prd) setup ends and 2 entries; key unique. Prd has 73 symbols without the 2026-11-06 price in its first Yahoo run (459 against 532), which explains the one-row difference and 13 members above 15 against 14. The deployed dev table equals the probe. |
| P10 | Does the deployed table equal in dev and prd? | Yes after the prd chain and CI's `investments` run: 6 setup starts, 5 ends, 1 entry (week to 2026-11-06) and 108/94/2, all 19 columns described, 532 symbols with the 2026-11-06 price in prd (`p10_strategy_table_dev_prd.txt`, `p4_result_prd.txt`). Quota 486 in dev and prd before the prd table's two slots show in the count; 488 expected. |
| P11 | What does strategy 002 give when its setup also needs N straight weeks down (story 002 changed 2026-11-07)? | Prd tables, one year (`p11_result_prd.txt`): as built 108 setup starts over 42 symbols and 2 entries; 3 weeks 47 over 23, 4 weeks 17 over 13, 5 weeks 8 over 7; all three keep the two entries (LRCX 2026-07-31, HOOD 2026-10-30); open on 2026-11-06 AMD and TPL (AMD only at 5). Warning before the entry 3, 2 and 1 weeks. User chose 3 (change `strategy-short-selling-setup`). |
| P12 | Does the deployed table equal in dev and prd after the streak setup? | Yes (`p12_strategy_table_dev_prd_3weeks.txt`): strategy 001 6 starts, 5 ends, 1 entry; strategy 002 47 starts, 45 ends, 2 entries (LRCX, HOOD); TSLA's 2026-10-30 start (a rising stock) is gone; no setup start below 3 weeks down; quota unchanged at 488. |
| P13 | Does splitting the weekly states out of the events query change the table? | No: 106 rows before and after, 0 rows in either direction (`p13_result_dev.txt`). |
| P14 | Do the Strategy Monitor dataset queries run? | All 11 on dev (`p14_strategy_queries_dev.txt`): the week to 2026-11-06 is GO with a quarter-of-equity entry, SQQQ +14% on the week, candidates AMD (5 weeks down, price-to-sales 16.2) and TPL (4, 19.4). |
| P15 | Do the agent's examples and benchmarks run? | All 53 on dev (`p15_genie_examples_dev.txt`). |
| P16 | Does the agent pass its benchmark evaluation with the strategies? | 17 of 17 on dev (`p16_genie_eval_dev.txt`). The first deploy failed because the Genie API wants a table's column_configs sorted by column name (400); fixed and the sorting test now covers the column lists. |
| P17 | Does the prd agent pass its benchmark evaluation after the strategy monitor deploy? | 17 of 17 on prd (`p17_genie_eval_prd.txt`); all 11 strategy dashboard queries run on prd. |

## us-yields-and-efficiency-indicators (change us-yields-and-efficiency-indicators)

Folders `references/poc/us-yields/` and `references/poc/efficiency-indicators/`.

| Probe | Question | Answer |
|---|---|---|
| Y1 | Which US Treasury maturities and other countries' short rates does FRED have? | Every US maturity daily and current to 2026-11-05 (`DGS1MO` from 2001, `DGS3MO` and `DGS6MO` from 1981, `DGS2` from 1976, `DGS1`, `DGS3`, `DGS5` from 1962, `DGS30` from 1977); other countries only monthly OECD rates (`p1_fred_maturities.txt`). |
| E1 | Does the efficiency ratio need the range in dollars or in percent of the close? | prd, latest day: as a fraction, 1 of 503 members reaches 15 (90th percentile 5.5, highest 32.9); in dollars 7 do, because of low share prices, a mixed ratio (change in percent over range in dollars), superseded by E3 (`p1_efficiency_units.sql`, `p1_result_prd.txt`). 502 members average more than 200,000 shares a day. |
| E2 | Are Yahoo's reported prices corrected for splits? | Yes: no day-to-day close jump over 45% from a split in prd (`p2_jumps_prd.txt`; the jumps found are real moves); the NVDA query for June 2024 returned no rows (members have about a year of history). |
| E3 | What does the user's ratio (60-day change in dollars over the 60-day average range or true range in dollars) give? | prd, latest day: no member reaches 15 (*r60* 90th percentile 5.2, highest 13.3; *tr60* highest 10.3); a red market (`p3_efficiency_amounts.sql`, `p3_result_prd.txt`). |
| E4 | Does the new price_indicator_daily query give the formula's figures? | On prd's prices (read only): one row per price_daily row (241,178), true range never below the range, highest r60 13.31 and tr60 10.29 on the latest day, as E3 (`p4_indicator_query.py`, `p4_result_prd.txt`). Dev after the run: 13.32 and 10.29. |
| Y2 | Do the four US yields reach dev and do all dashboard queries run? | Full histories (3-month from 1981, 2-year from 1976, 1- and 3-year from 1962, all to 2026-11-05); all 58 dashboard queries succeed (`references/poc/us-yields/p2_dev_after_run.txt`, `p3_dashboard_queries_dev.txt`). |
| Y3 | Does prd match after the merge? | The four yields with full history to 2026-11-05, 196,435 indicator rows with r60, all 58 dashboard queries succeed (`references/poc/us-yields/p4_dashboard_queries_prd.txt`), Genie evaluation 17 of 17 (run 01f1daa524bc18b580b270452f9f3f72). |

## pattern-scd2-history-migration (change pattern-scd2-history-migration)

Folder `references/poc/scd2-history-migration/` (`probe.py` helpers, one script per probe).

| Probe | Question | Answer |
|---|---|---|
| P1 | Can a SQL `AUTO CDC ONCE` flow backfill an SCD2 table from the legacy SCD2 table, legacy dates landing in `__START_AT`/`__END_AT`, and stay idle afterwards? | Not from a batch view: `Source data for the APPLY CHANGES target ... must be a streaming query` (P1a, `p1a_batch_view_*`). Yes from a streaming view over the legacy table (retirement test via a stream-static join): 4 of 4 rows with matching dates, the retired asset closed at its `end_date`; second update `QUEUED` then `IDLE`, table unchanged (P1b, `p1_pipeline.sql`, `p1_result.txt`). |
| P2 | Can a snapshot flow `WITH VERSION` (version = the materialized view's `last_altered`) share the SCD2 target with the once-only backfill flow? | No: `MULTI_QUERY_SNAPSHOT_TARGET_NOT_SUPPORTED ... this API only supports one flow per destination`, on the CURRENT and PREVIEW channels (`p2_pipeline.sql`, `p2_result.txt`, `p2b_preview_channel_result.txt`). Not reached: whether `last_altered` moves on a refresh and works in the version query (it was only read once, right after the view was created: `2026-11-18T09:17:29Z`). A materialized view created from SQL has its own hidden pipeline and event log (3 slots). A pipeline created through the API runs in production mode and retries a failed update until stopped. |
| P2c | Can one snapshot flow `WITH VERSION` do the backfill (one snapshot per legacy date) and then the live loads (one per refresh of the view, version = `last_altered`)? | Yes. `current_snapshot_version()` is not resolved inside a CTE (P2c-a, `UNRESOLVABLE_TABLE_VALUED_FUNCTION`, runtime 18.3); in plain subqueries it works. Update 1: legacy dates exact, retired asset closed at its `end_date`, only the asset the view changed got a new version, at `last_altered`; update 2 after a refresh: `last_altered` moved, change, delete and insert applied at it; update 3 without refresh: no change. About 20 s per version on Free Edition (6 versions in 2 minutes) (`p2c_pipeline.sql`, `p2c_result.txt`, `p2c_a_cte_*`). |
| P3 | Can a once-only backfill and a streaming Auto CDC flow over the change feed of an append-only source without a timestamp share the SCD2 target, sequenced by `_commit_timestamp`? | Yes. `FROM STREAM(t) WITH (readChangeFeed = true)` works in SQL; in update 1 both flows ran together and the result was ordered by sequence (legacy dates exact, the changed asset at its commit time, the unchanged one with no new version); update 2: a re-appended row equal to the open version opened no version, the new rows landed at their commit time, `backfill_history` `IDLE`; update 3: no change (`p3_pipeline.sql`, `p3_result.txt`). |
| P4 | Surrogate key (`asset_sid`) in the snapshot flow: does a live row that reuses the open legacy key for the same row hash (else `xxhash64(row_hash)`) keep the history's keys and open no version when unchanged; what key does a row get when it changes back; can the pipeline read its own target to tell (variant B)? | A (inline rows, 4 updates): legacy keys kept, unchanged rows no version, the duplicate hash took the newest legacy row (303, not 301), a NULL value got a key, changed and new rows got new keys; a row back at its open legacy values got the old key again (103 and 303 each on two versions). The query "legacy key up to the cut-over, `xxhash64(row_hash, __START_AT)` after" gave one key per version (`p4.py`, `p4_pipeline_a.sql`, `p4a_result.txt`). B refused: `Graph is not topologically sorted. There is a cycle between asset_current and ...zz_p4_migrated` (`p4_pipeline_b.sql`, `p4b_result.txt`). |

## pattern-migrate-fact-snapshot (change pattern-migrate-fact-snapshot)

Folder `references/poc/migrate-fact-snapshot/` (`probe.py` helpers, `p1.py`, `p_source.py`; full
source matrix in its README).

| Probe | Question | Answer |
|---|---|---|
| P1, P2 | Can a once-only SCD1 Auto CDC flow (backfill) and a live SCD1 Auto CDC flow fill one target keyed `(snapshot_date, order_id)`? | Yes; backfill `IDLE` from the second update. Both flows' `SEQUENCE BY` need the same type including nullability (`had different sequencing types` until `coalesce(_commit_version, 0)`) (`p1_result*.txt`, `p2_result.txt`). |
| P3, P4 | Does an `INSERT OVERWRITE` of a source with change data feed replace the month (change, add, remove)? | Yes: one commit with a delete per old row and an insert per new row; sequence `STRUCT(_commit_version, event_rank)` applies the delete first; other months unchanged (`p3p4_result.txt`). |
| P5 | New month; new month without a reload; full refresh with `pipelines.reset.allowed = false`? | The new month equals the source; without a reload the month is empty; a full refresh is not refused, runs as a normal update, the table is not reset and the backfill stays `IDLE` (`p5*_result.txt`, `p5full_events.txt`). |
| Source matrix | Which sources work at the backfill end and the live end (first month, same month, new month)? | Backfill: any Delta table or streaming table, not a materialized view. Live, all checks: only a Delta table rewritten by `INSERT OVERWRITE` with change data feed on, or a materialized view with row tracking and `pipelines.externalMetadata.enabled`, read from another pipeline on PREVIEW, refreshed in full at the start of each month (Beta). Every other kind fails or gives an empty new month (`source_*_result.txt`). |
| P6 | Can the view be defined in the snapshot pipeline itself? | No: the update fails, `_change_type` cannot be resolved; the change feed read is not applied to a view of the same pipeline, as documented (`source_s6same_result.txt`). |

## monitor pages heatmaps (design 2026-12-02)

Folder `references/poc/vega-treemap/` (`build_probe.py`, `sector_change.sql`, `probe_dashboard.json`, `result.txt`).

| Probe | Question | Answer |
|---|---|---|
| V1 | Does an AI/BI `custom-vega-viz` widget accept a full Vega spec (`jsonSpec.type: "vega"`) to draw a treemap? | No. The API stores it unchanged, but the dashboard rejects it when opened: `spec/jsonSpec/type must be equal to constant` (only `vega-lite`) and shows the default widget (`result.txt`). |
| V2 | Can Vega-Lite draw a treemap whose layout is computed in SQL? | Yes. The dataset query gives each tile `x0`/`x1`/`y0`/`y1` (rows of tiles: the three largest share the first row, the rest fill rows by their share), `rect` marks with `x2`/`y2` draw it (`build_probe_b.py`, `build_probe_c.py`, `map_layout.sql`). |
| V3 | Period choice, click a sector to see its companies, click a company to open Company Deep Dive? | A string parameter recolours the map; a click on a sector tile (`databricks_mark_selection` on `sector_name`, layered spec with labels) cross-filters the company map on the same dataset. Links: Vega-Lite `href` is refused ("Disallowed feature"); a table `link.templatedURL` is dropped on save; `displayAs: "link"` + `linkUrlTemplate` is kept but neither an absolute nor a relative link opened the page with the company (user). A click on a table row cross-filters its whole dataset (`result.txt`). |
