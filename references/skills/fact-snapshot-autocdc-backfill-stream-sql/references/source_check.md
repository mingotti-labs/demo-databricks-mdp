# Source check (step 1)

Read-only. Run each query for `{{backfill_table}}` and for `{{source_table}}` (`<catalog>`,
`<schema>`, `<table>` are its parts).

## Queries

1. Kind of object:
   ```sql
   SELECT table_type, data_source_format FROM <catalog>.information_schema.tables
   WHERE table_schema = '<schema>' AND table_name = '<table>';
   ```
   No row and catalog `hive_metastore`: S10.
2. Properties (Delta tables, streaming tables, materialized views):
   `SHOW TBLPROPERTIES <catalog>.<schema>.<table>;` and read `delta.enableChangeDataFeed`,
   `delta.enableRowTracking`, `pipelines.externalMetadata.enabled`, `pipelines.pipelineId`.
3. How it is written (Delta tables, `MANAGED` or `EXTERNAL`):
   ```sql
   SELECT operation, operationParameters.mode AS mode, count(*) AS n
   FROM (DESCRIBE HISTORY <catalog>.<schema>.<table> LIMIT 100) GROUP BY ALL;
   ```
   Only `WRITE` / `STREAMING UPDATE` with mode `Append`: S1. Any `MERGE`, `UPDATE` or `DELETE`:
   S2. `WRITE` with mode `Overwrite`, `CREATE OR REPLACE TABLE AS SELECT` or `TRUNCATE`: S3.
   Ignore `CREATE TABLE`, `CREATE OR REPLACE TABLE` without `AS SELECT`, `OPTIMIZE`, `VACUUM`
   and property changes. Ask the user how the load is written when the history is short or mixed.
   The backfill end needs only the row (query 1 and 3); the change data feed matters at the live
   end only.

## Rows

| # | Source | Recognised by |
|---|---|---|
| S1 | Delta table, rows only added | `MANAGED`/`EXTERNAL`, `DELTA`; history only appends |
| S2 | Delta table, rows changed or deleted in place | history has `MERGE`, `UPDATE` or `DELETE` |
| S3 | Delta table, rewritten in full | history has an overwrite, `CREATE OR REPLACE` or `TRUNCATE` |
| S4 | Shallow clone | `MANAGED_SHALLOW_CLONE` or `EXTERNAL_SHALLOW_CLONE` |
| S5 | Streaming table of another pipeline | `STREAMING_TABLE` |
| S6 | Materialized view | `MATERIALIZED_VIEW` |
| S7 | View (including a metric view) | `VIEW` |
| S8 | Non-Delta table | `data_source_format` other than `DELTA` |
| S9 | Federated table | `FOREIGN` |
| S10 | Outside Unity Catalog | catalog `hive_metastore` |

## Backfill end (read once by `AUTO CDC ONCE`)

| # | Cell | Action |
|---|---|---|
| S1, S2, S3, S5 | works as is | none (the client's `CREATE OR REPLACE TABLE ... AS SELECT` copy is S3) |
| S6 | does not work: a materialized view cannot be streamed (`STREAMING_FROM_MATERIALIZED_VIEW`) | copy it into a Delta table: `CREATE OR REPLACE TABLE <backfill> AS SELECT * FROM <view>` |
| S4, S7 to S10 | not tested, out of scope | copy into a Delta table as above, then it is S3 |

## Live end (read at every update through the temporary view)

Three checks: first month, a reload in the same month (changed, new and removed rows), a new
month.

| # | Cell | Action |
|---|---|---|
| S1 | same month gets added rows only; new month empty | load by `INSERT OVERWRITE` of all rows and turn the change data feed on (then S3) |
| S2, feed off | fails at the first merge (`DELTA_SOURCE_TABLE_IGNORE_CHANGES`) and stays failed | turn the feed on and load by `INSERT OVERWRITE` (then S3) |
| S2, feed on | same month works; new month empty (only changed rows reach the feed) | load by `INSERT OVERWRITE` of all rows (then S3) |
| S3, feed off | fails at the first overwrite (`DELTA_SOURCE_TABLE_IGNORE_CHANGES`) | `ALTER TABLE ... SET TBLPROPERTIES (delta.enableChangeDataFeed = true)` before the first run |
| **S3, feed on** | **works: all three checks** | **none** |
| S5 append-only | same month gets added rows only; new month empty | the pipeline that owns it cannot rewrite it in full: replace with an S3 table or an S6 view |
| S5 Auto CDC, feed on | same month works; new month empty | as above |
| S6 plain | fails (`STREAMING_FROM_MATERIALIZED_VIEW`, or `MATERIALIZED_VIEW_CDF_REQUIRES_EXTERNAL_METADATA` when read through its feed) | the three actions of the next row |
| S6 with row tracking and `pipelines.externalMetadata.enabled`, owned by another pipeline, this pipeline on PREVIEW with the same setting | works if the view is refreshed in full at the start of each month (otherwise the new month is empty); Beta | refresh the view in full at month start (`REFRESH MATERIALIZED VIEW <v> FULL`, or its pipeline's update with `full_refresh_selection`) |
| S6 owned by this same pipeline | does not work: the change feed read is not applied inside one pipeline (`_change_type` cannot be resolved) | move the view to another pipeline (then the row above) |
| S4, S7 to S10 | not tested, out of scope | copy into an S3 table with the feed on, rewritten in full on every load |

Evidence: `references/poc/migrate-fact-snapshot/README.md`.
