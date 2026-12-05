## Why

A client keeps a fact snapshot table in notebooks: each month the whole source is copied into
the table with the month's last day as `snapshot_date`, and earlier months stay. The notebook
migration to Lakeflow Spark Declarative Pipelines (SDP) must not put the history and the live
load in one SQL file, because that is hard to maintain. This pattern keeps them apart: the
history is copied once into a streaming table by a one-time flow, and a second flow loads the
live source each month into the same table, replacing that month's rows. The history copy
itself (legacy table to backfill table) is done elsewhere and is not part of this change.

## What Changes

- **One notebook** in `references/patterns/src/bronze_publish/`,
  `bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`, widgets `catalog`
  (default `mdp_dev`), `schema` (default `pattern_bronze_publish`) and `teardown`. It follows
  the steps of the SCD2 migration notebooks (10 create and seed, 30 to 50 write the pipeline
  file, 55 create or reuse the pipeline and run it, 60 and 70 change and run again, 80 checks,
  90 teardown).
- **Example data**: sales orders, a transactional source with `order_id`, `customer_id`,
  `order_amount`, `order_date`, `order_status`. Tables: `sales_order_backfill` (copy of the
  legacy snapshot table, with `snapshot_date`), the live source `sales_order_source`, and the
  target `sales_order_snapshot`.
- **Target**: one streaming table fed by two Auto CDC flows `STORED AS SCD TYPE 1`, keyed by
  `(snapshot_date, order_id)`:
  - `backfill_history`: `ONCE`, reads `sales_order_backfill`, runs in the first update only;
  - `live_month`: reads the live source through the temporary view `sales_order_live` in
    `sales_order_snapshot.sql`, which stamps `snapshot_date = last_day(current_date())`, and
    replaces that month's rows (upserts, and deletes for orders that vanished). What the
    live source must be for this to work (kind of object, how it is written, change data
    feed) is found by the probes; the example uses a source that meets it.
- **No full refresh**: the target sets `pipelines.reset.allowed = false` (it would run the
  backfill again and stamp every live row with today's month end). A full refresh started
  anyway is not refused: it runs as a normal update and leaves the table as it is (P5).
- **Probes first** (P1 to P6 and the source matrix, `design.md`); if the replace-a-month
  behavior cannot be reached, the notebook documents what is reached and what is not.
- **Skill** `references/skills/bronze-publish-fact-snapshot-autocdc-backfill-stream-sql`,
  same template as the four SCD2 skills, which writes the pipeline file for a real table.
- **Docs**: an entry in `references/docs/registers/design-patterns.md`, a section in
  `references/patterns/README.md`, the `design_pattern` tag mapping for `tag_patterns`, the
  probes in `references/poc/migrate-fact-snapshot/` and `references/docs/registers/probes.md`.

## Capabilities

### New Capabilities
- `pattern-migrate-fact-snapshot`: migrate a monthly fact snapshot table into a pipeline-owned
  streaming table with a one-time history flow and a live flow that replaces the current
  month, as one replicable notebook and one skill.

### Modified Capabilities
None.

## Impact

- Dev only, `mdp_dev.pattern_bronze_publish`. No main-bundle change, no CI unit, no prd.
- Table slots: three plain tables, the streaming table (2) and the pipeline's event log,
  about 6 while it exists (more if the source is a materialized view or streaming table); re-read the quota before running (stop line 488).

## Model

Opus: the design rests on probes whose result may change it. Sonnet for the skill and docs
once the probes are recorded.
