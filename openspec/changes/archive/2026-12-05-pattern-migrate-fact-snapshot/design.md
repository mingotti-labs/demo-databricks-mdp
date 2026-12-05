## Context

A client's fact snapshot table is loaded by notebooks: each month the whole source is copied
in with the month's last day as `snapshot_date`, earlier months stay. The migrated pipeline
must keep the one-off history and the live load in separate flows (maintenance, and a
backfill that costs nothing after its first run). The history copy into a backfill table is
done elsewhere. The sibling change `pattern-scd2-history-migration` proved the shape this
reuses: an empty streaming table, a once-only Auto CDC flow from a streamed table, a live
Auto CDC flow over a change data feed, a notebook that writes its own pipeline file. Proven
there: the once-only flow needs a streaming source, stays idle in later updates, and two
Auto CDC flows can share one target. Not proven: the same with `STORED AS SCD TYPE 1`, and
anything about replacing a month.

## Goals / Non-Goals

**Goals:** two separate flows into one target; each month's rows replaced as a whole on every
load of that month; earlier months untouched; the month date computed in the pipeline file;
one notebook and one skill.

**Non-Goals:** the one-off copy of the legacy table into the backfill table; full refresh
support; separate schedules for the two flows (one pipeline owns one table, and the
once-only flow lives in it); the main bundle, CI, prd.

## Decisions

### D1. Same notebook shape as the SCD2 migration notebooks
Steps 10 to 90, the notebook writes `sales_order_snapshot.sql` and creates or reuses the
pipeline through the REST API (serverless, triggered, `max_retries: 0` for a job run),
`run_pipeline` and teardown helpers as in
`bronze_publish_scd2_autocdc_backfill_stream_sql.py`. Rejected: a bundle pipeline resource
(three files to copy).

### D2. Target: streaming table, two Auto CDC flows, SCD type 1, key `(snapshot_date, order_id)`
SCD1 upserts by key, so a row of a month that is loaded again overwrites the old row, and
the key never touches another month. Plain append flows cannot replace anything and are the
fallback only (D8). Flow `backfill_history` is `AUTO CDC ONCE` from `STREAM(sales_order_backfill)`,
sequenced by `snapshot_date`; flow `live_month` is `AUTO CDC` from the temporary view
`sales_order_live`. Rejected: a materialized view over backfill plus live (recomputes from
the live source and loses past months).

### D3. The live flow reads the source through a temporary view; the source carries the requirement
`sales_order_snapshot.sql` holds the temporary view `sales_order_live`: it reads the live
source as a stream (a flow into a streaming table reads a stream), adds
`last_day(current_date()) AS snapshot_date`, and `live_month` applies it. A stream delivers
only what it has not delivered before, so the source must be one whose stream gives, at each
update, every current row (or a new month would hold only the changed rows) and a delete for
every removed row (or a vanished order would stay in its month). Which sources do that, as is
or after an action, is the source matrix (D6). Expected, to be proven: a Delta table rewritten
in full with its change data feed on (an overwrite emits a delete for each old row and an
insert for each new row); not a table changed in place (only the changed rows arrive). When
the stream is a change feed, the view keeps `insert`, `update_postimage` and `delete` (never
`update_preimage`), and `delete` becomes `APPLY AS DELETE`; sequence `STRUCT(_commit_version,
is_insert)`, so that inside one commit a delete is applied before an insert of the same key.
Candidate action for a source that does not meet it: a private materialized view in the same
pipeline over the source, streamed through its change feed (P6: does not work, the view must
belong to another pipeline); the actions (rewrite in full, turn on change data feed, a full
refresh of a view at month start) belong to the client's load.
Rejected: the materialized view as the target (rebuilds all and loses past months); a
snapshot flow (deletes keys missing from today's read, and its target takes no second flow).

### D4. `snapshot_date` is computed in the pipeline file, never taken from data
`sales_order_live` adds `last_day(current_date()) AS snapshot_date`. The requirement is "the rows of the live source as of today, stamped with the
month end", so neither the commit time nor an order column is used. The target sets
`pipelines.reset.allowed = false`: without it a full refresh would replay every change feed
event with today's month end and run the backfill again. With it, a full refresh is not
refused: it runs like a normal update, the table is not reset and the backfill stays idle
(P5: the event log shows the update RESETTING, yet every row and month stayed). P5 also proves that `current_date()` is evaluated at
each update, not frozen with the stream's checkpoint.

### D5. Example data: sales orders
`sales_order_backfill` (`snapshot_date`, `order_id`, `customer_id`, `order_amount`,
`order_date`, `order_status`): three past month ends, a few orders each, one order changing
between months. `sales_order_source`: the current orders. Step 60 reloads it in the same month
(one amount changed, one order new, one order removed); the checks step also reloads it with a
later month's date by running with a widget `as_of_date` that replaces `current_date()` in the
view only for the test (default empty = today); this is the notebook's way to run two
months in one sitting and is documented as test-only.

### D6. Source requirements: one MECE matrix, proven per cell
The client's sources may be of any kind, so the pattern states what a source must be on each
end and the skill checks it first. Rows come from Unity Catalog, which gives every object
exactly one `table_type` and one `data_source_format` (`information_schema.tables`); only
Delta tables are split further, by how they are written (`DESCRIBE HISTORY` operations):

| # | Source | Recognised by |
|---|---|---|
| S1 | Delta table, rows only added | MANAGED or EXTERNAL, DELTA; history has only appends |
| S2 | Delta table, rows changed or deleted in place | history has MERGE, UPDATE or DELETE |
| S3 | Delta table, rewritten in full | history has an overwrite, CREATE OR REPLACE or TRUNCATE |
| S4 | Shallow clone | MANAGED_SHALLOW_CLONE or EXTERNAL_SHALLOW_CLONE |
| S5 | Streaming table of another pipeline (append-only, or an Auto CDC target) | STREAMING_TABLE |
| S6 | Materialized view | MATERIALIZED_VIEW |
| S7 | View (including a metric view) | VIEW |
| S8 | Non-Delta table (Iceberg, Parquet, CSV, ...) | `data_source_format` other than DELTA |
| S9 | Federated table | FOREIGN |
| S10 | Outside Unity Catalog | catalog `hive_metastore` |

Columns: **backfill** (read once as a stream by `AUTO CDC ONCE`) and **live** (read as a
stream through `sales_order_live` at every update, D3). Each cell holds: works as is / works after an action (named, e.g. "turn on change
data feed", "copy into a Delta table") / does not work, plus the evidence: probe id or
documentation link. Delta properties recorded with S1 to S3: change data feed, column
mapping, schema changes in the history. Probed (user, 2026-12-05): S1, S2, S3, S5, S6. The
client's backfill is created by `CREATE OR REPLACE TABLE ... AS SELECT * FROM <legacy>`, so
the backfill end is probed with exactly that command (an S3 table written once). S4 and S7
to S10 stay in the matrix so it covers every source, marked "not tested, out of scope". The
matrix goes in the README section and in the skill.

**Filled (2026-12-05)**: cells with evidence in `references/poc/migrate-fact-snapshot/README.md`,
cells with actions in the skill's `references/source_check.md`. Backfill end: S1, S2, S3, S5
work; S6 does not (copy it into a Delta table). Live end, all three checks (first month, same
month, new month): only S3 with change data feed on, or S6 with row tracking and
`pipelines.externalMetadata.enabled`, owned by another pipeline, read on PREVIEW and refreshed
in full at month start (Beta). S1 and S5 append-only lose changes and removals; S2 and S5 Auto
CDC with the feed on give an empty new month; S2 and S3 without the feed fail.

**Second outcome: where a once flow and a separate live flow can share a target.**

| Target and flow kind | Once flow plus a separate live flow into one target | Evidence |
|---|---|---|
| Streaming table, Auto CDC SCD1 (this pattern) | Yes | P1, P2 (backfill `IDLE` from the second update) |
| Streaming table, Auto CDC SCD2 | Yes | `pattern-scd2-history-migration` P1 (stream notebook) |
| Streaming table, Auto CDC from snapshot | No: a snapshot target takes one flow only (`MULTI_QUERY_SNAPSHOT_TARGET_NOT_SUPPORTED`, CURRENT and PREVIEW) | `pattern-scd2-history-migration` P2 |
| Streaming table, plain append flows (`INSERT INTO ... ONCE` plus an append flow) | Yes, documented backfill pattern; not probed. It cannot replace a month: append only adds rows | Databricks docs (append flows, backfill) |
| Materialized view | No: built by its own single query, takes no flows; history and live would be one `UNION`, rebuilt on every refresh | Databricks docs |

Both flows of one Auto CDC target need sequence columns of exactly the same type, nullability
included (P1, first attempt: `different sequencing types`; fixed with `coalesce`).

**Fix for an S6 source: keep the materialized view, with the change feed settings and a full
refresh at the start of each month** (probe `s6full`). The client's view is usually
`CREATE OR REFRESH MATERIALIZED VIEW v AS SELECT * FROM t`, owned by their own pipeline. It
stays in that pipeline, so the orchestration stays in pipelines:
```sql
CREATE OR REFRESH MATERIALIZED VIEW v
TBLPROPERTIES ('delta.enableRowTracking' = 'true', 'pipelines.externalMetadata.enabled' = 'true')
AS SELECT * FROM t;
```
```python
@dp.materialized_view(
    name="v",
    table_properties={"delta.enableRowTracking": "true", "pipelines.externalMetadata.enabled": "true"},
)
def v():
    return spark.read.table("t")
```
Within a month the view refreshes as usual and its change feed carries the real changes. At
the start of each month it is refreshed in full, and the full refresh puts every row in the
change feed, so the new month is complete. The snapshot pipeline (a different pipeline, D3) runs
on the PREVIEW channel with `pipelines.externalMetadata.enabled = true` in its configuration.
Limits: the change feed read is Beta; a materialized view cannot be the backfill source (the
backfill is a Delta table copy anyway). Probed with `REFRESH MATERIALIZED VIEW v FULL` on a SQL
view; for a view owned by a pipeline the same step is that pipeline's update with a full
refresh of `v` only (`full_refresh_selection`), not probed. A full refresh on every run was not
probed either.

**Fallback, when the Beta settings are not acceptable: replace the view with a Delta table that
a job task rewrites** (the S3 row with change data feed on, P1 to P5). A pipeline cannot own a
plain Delta table, so this moves the write out of pipelines into a job task (a SQL task or a
notebook) run before the snapshot pipeline. First check `t` itself: if `t` already meets the
requirement, the live view reads `t` and no copy is needed.

Once, at the cut-over (dropping the view is the client's decision; anything reading it keeps
the same name):
```sql
DROP MATERIALIZED VIEW IF EXISTS cat.sch.v;
CREATE TABLE cat.sch.v TBLPROPERTIES (delta.enableChangeDataFeed = true)
AS SELECT * FROM cat.sch.t;
```
Every load, in place of the view's refresh:
```sql
INSERT OVERWRITE cat.sch.v SELECT * FROM cat.sch.t;
```
The same in Python, for a notebook task:
```python
spark.table("cat.sch.t").write.mode("overwrite").saveAsTable("cat.sch.v")
```
Not `CREATE OR REPLACE TABLE` on every load and not `overwriteSchema`: both replace the table
rather than rewrite its rows, which was not probed as a live source. A column added to `t`
makes the overwrite fail until it is added to `v` (`ALTER TABLE ... ADD COLUMN`). Evidence:
the SQL form is P1 to P5. The Python form is not probed yet: the probes run SQL on a warehouse,
and a DataFrame write needs a notebook or job run. Until it is probed, `spark.sql("INSERT
OVERWRITE ...")` in the notebook is the proven Python option.

### D7. The skill checks the source first
Step 1 of the skill runs read-only queries on the client's backfill table and live source
(`information_schema.tables`, `DESCRIBE DETAIL`, `SHOW TBLPROPERTIES`, `DESCRIBE HISTORY`),
places each in its row of D6, and lists the actions from its cells. It writes the pipeline
file only when both sources need no action, or after the user confirms the actions are done.

### D8. Probes decide; fallbacks are written down
Recorded in `references/poc/migrate-fact-snapshot/` and `probes.md`:
- P1 two `AUTO CDC ... STORED AS SCD TYPE 1` flows, one `ONCE`, into one target in one
  pipeline. Fallback: append flows (`INSERT INTO`, once-only plus live), no replace, with a
  documented duplicate risk.
- P2 the once-only flow is idle in the second update (event log, as in the SCD2 notebook).
- P3 the change feed of the live source gives a removed order as a delete event and the sequence of D3 applies a delete before an insert of the same key. Fallback: no deletes (an order that vanished
  stays in its month), documented.
- P4 a same-month reload replaces changed rows, adds new ones and removes vanished ones.
- P5 `current_date()` follows the update's date; a new month adds a full snapshot; a full
  refresh leaves the table as it is (result: not refused, the table is not reset and the
  backfill does not run again).
- P6 (only if a probed source needs it) a private materialized view in the same pipeline
  over the source, streamed through its change feed, gives every row in a new month and the
  removed rows within a month. Result: no, the change feed read is not applied inside the
  same pipeline (`_change_type` cannot be resolved); the view must belong to another pipeline.
Each probe runs alone and its result is written down before the next one.

## Risks / Trade-offs

- **A source that does not meet D3 needs an action, possibly in the client's load job**
  (rewrite in full, change data feed on) → the skill names it before writing anything; a
  month whose source is not reloaded gets no snapshot.
- **The month is the update's date, not the load's** → a load on the 31st picked up by an
  update on the 1st is stamped with the new month; run the pipeline right after the load.
- **Event ordering inside a commit is tie-prone** → P3 tests the sequence of D3 before
  anything else depends on it.
- **No separate schedule for the backfill** → it costs nothing after its first update, and
  its file is separate; a different schedule would need a second table.
- **Slots** → about 6 while the notebook's tables exist; the notebook's teardown drops them.
- **The source matrix needs many probe objects** (about 15 to 20 slots) → run it in batches,
  dropping each batch before the next; re-read the quota before each batch.

## Migration Plan

Dev patterns bundle only; nothing to roll back. Teardown (step 90) removes the pipeline,
tables, hidden twins and event log, with approval.
