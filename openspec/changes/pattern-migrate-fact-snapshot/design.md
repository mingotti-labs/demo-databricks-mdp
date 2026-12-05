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
fallback only (D6). Flow `backfill_history` is `AUTO CDC ONCE` from `STREAM(sales_order_backfill)`,
sequenced by `snapshot_date`; flow `live_month` is `AUTO CDC` from the temporary view
`sales_order_live`. Rejected: a materialized view over backfill plus live (recomputes from
the live source and loses past months).

### D3. All source rows every update: a private materialized view, streamed through its change feed
The requirement is all rows of the source on every run. A flow into a streaming table reads
a stream, and a stream delivers only rows it has not delivered before, so a temporary view
over the source would give a new month only the changed rows. The private materialized view
`sales_order_current` (`SELECT *, last_day(current_date()) AS snapshot_date FROM
sales_order_source`) holds all rows after every update. Its change feed, streamed by
`sales_order_live`, carries what moved since the last update: in a new month every row
(its `snapshot_date` changed), in the same month the changed, new and removed rows. The view
keeps `insert`, `update_postimage` and `delete` (never `update_preimage`, which carries the
old month), and `delete` becomes `APPLY AS DELETE`. The source can be any table.
P0 proves that SDP streams the change feed of a materialized view of the same pipeline.
Fallback if it refuses: the live source is rewritten in full on every load (`INSERT
OVERWRITE`, change feed on) and `sales_order_live` streams its change feed with the date
stamped in the view; the load rule then belongs to the client's job.
Sequence: `STRUCT(_commit_version, is_insert)`, so that inside one commit a delete is
applied before an insert of the same key.
Rejected: the materialized view as the target (rebuilds all and loses past months); a
snapshot flow (deletes keys missing from today's read, and its target takes no second flow).

### D4. `snapshot_date` is computed in the pipeline file, never taken from data
`sales_order_current` adds `last_day(current_date()) AS snapshot_date` (in the fallback,
`sales_order_live` does). The requirement is "the rows of the live source as of today, stamped with the
month end", so neither the commit time nor an order column is used. The target sets
`pipelines.reset.allowed = false`: a full refresh would replay every change feed event with
today's month end and run the backfill again. P5 proves that `current_date()` is evaluated at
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

Columns: **backfill** (read once as a stream by `AUTO CDC ONCE`), **live** (read as a batch
by `sales_order_current`, D3) and **live fallback** (change feed streamed, only if P0
fails). Each cell holds: works as is / works after an action (named, e.g. "turn on change
data feed", "copy into a Delta table") / does not work, plus the evidence: probe id or
documentation link. Delta properties recorded with S1 to S3: change data feed, column
mapping, schema changes in the history. Probed (user, 2026-12-05): S1, S2, S3, S5, S6. The
client's backfill is created by `CREATE OR REPLACE TABLE ... AS SELECT * FROM <legacy>`, so
the backfill end is probed with exactly that command (an S3 table written once). S4 and S7
to S10 stay in the matrix so it covers every source, marked "not tested, out of scope". The
matrix goes in the README section and in the skill.

**Second outcome: where a once flow and a separate live flow can share a target.** One
table, filled from the probes and the earlier SCD2 probes: target and flow kinds (Auto CDC
SCD1, Auto CDC SCD2, plain append, snapshot flow, materialized view target) against "once
flow plus live flow into one target": yes / no, with the evidence. Known before this
change: Auto CDC SCD2 yes; snapshot flow no (`MULTI_QUERY_SNAPSHOT_TARGET_NOT_SUPPORTED`);
a materialized view as the target: no, it is filled by its own single query only, so
history and live would have to be one `UNION` (and it rebuilds, losing past months).

### D7. The skill checks the source first
Step 1 of the skill runs read-only queries on the client's backfill table and live source
(`information_schema.tables`, `DESCRIBE DETAIL`, `SHOW TBLPROPERTIES`, `DESCRIBE HISTORY`),
places each in its row of D6, and lists the actions from its cells. It writes the pipeline
file only when both sources need no action, or after the user confirms the actions are done.

### D8. Probes decide; fallbacks are written down
Recorded in `references/poc/migrate-fact-snapshot/` and `probes.md`:
- P0 a flow streams the change feed of a private materialized view of the same pipeline, and
  a new month gives every row as a change. Fallback: the overwrite source of D3.
- P1 two `AUTO CDC ... STORED AS SCD TYPE 1` flows, one `ONCE`, into one target in one
  pipeline. Fallback: append flows (`INSERT INTO`, once-only plus live), no replace, with a
  documented duplicate risk.
- P2 the once-only flow is idle in the second update (event log, as in the SCD2 notebook).
- P3 the change feed (of the view, or of the overwritten source) gives a removed order as a
  delete event and the sequence of D3 applies a delete before an insert of the same key. Fallback: no deletes (an order that vanished
  stays in its month), documented.
- P4 a same-month reload replaces changed rows, adds new ones and removes vanished ones.
- P5 `current_date()` follows the update's date; a new month adds a full snapshot; a full
  refresh is refused.
Each probe runs alone and its result is written down before the next one.

## Risks / Trade-offs

- **The fallback moves a rule onto the source** (rewrite in full every load, or a month gets
  no snapshot) → used only if P0 fails; stated in the notebook and the skill then.
- **The month is the update's date, not the load's** → a load on the 31st picked up by an
  update on the 1st is stamped with the new month; run the pipeline right after the load.
- **Event ordering inside a commit is tie-prone** → P3 tests the sequence of D3 before
  anything else depends on it.
- **No separate schedule for the backfill** → it costs nothing after its first update, and
  its file is separate; a different schedule would need a second table.
- **Slots** → about 8 while the notebook's tables exist; the notebook's teardown drops them.
- **The source matrix needs many probe objects** (about 15 to 20 slots) → run it in batches,
  dropping each batch before the next; re-read the quota before each batch.

## Migration Plan

Dev patterns bundle only; nothing to roll back. Teardown (step 90) removes the pipeline,
tables, hidden twins and event log, with approval.
