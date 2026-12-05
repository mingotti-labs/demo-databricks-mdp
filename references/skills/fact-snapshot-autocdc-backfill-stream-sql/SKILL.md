---
name: fact-snapshot-autocdc-backfill-stream-sql
description: Checks a client's backfill table and live source, lists the fixes they need, then writes the Lakeflow pipeline .sql file that moves a monthly fact snapshot (one row per key per month end) into a pipeline-owned streaming table - a once-only backfill of past months plus a live flow that replaces the current month on every load with all rows of the source, stamped last_day(current_date()). Use when migrating a fact snapshot from notebooks to a pipeline.
---

# Fact snapshot migration: backfill once, replace the current month on every load

Two Auto CDC SCD type 1 flows into one target keyed `({{snapshot_col}}, {{keys}})`: a once-only
`AUTO CDC ONCE` streaming the backfill table, and a live `AUTO CDC` over the source's change feed
through a temporary view that stamps `last_day(current_date())`. Earlier months stay. Tested in dev
by the notebook
`references/patterns/src/bronze_publish/bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`.

## Inputs (ask for any that are missing; never guess)

| Placeholder | Meaning | Example |
|---|---|---|
| `{{target}}` | new fact snapshot table, unqualified (the pipeline's catalog and schema) | `sales_order_snapshot` |
| `{{backfill_table}}` | the client's copy of the legacy table, 3-part name | `main.dw.sales_order_backfill` |
| `{{source_table}}` | live source, 3-part name | `main.dw.sales_order_source` |
| `{{snapshot_col}}` | month-end date column of the backfill table | `snapshot_date` |
| `{{keys}}` | key within a month, comma-separated | `order_id` |
| `{{columns}}` | every other column, comma-separated, same names in both tables | `customer_id, order_amount, order_date, order_status` |

## Steps

1. **Check both sources first** (`references/source_check.md`): run its read-only queries on
   `{{backfill_table}}` and `{{source_table}}`, place each in its row of the matrix and list the
   actions its cells name. Show the user the rows found and the actions.
2. Write nothing while an action is open. Write the file only when both sources need no action,
   or after the user confirms the actions are done.
3. Read `assets/template.sql`; replace every placeholder; change nothing else.
4. Write the file as `{{target}}.sql` (or where the user says) and print the "Before you run"
   notes. Only for an unclear request, read `references/examples.md`.

## Before you run (print these)

- The live source must be rewritten in full on every load (`INSERT OVERWRITE`, or a full refresh
  of a materialized view at month start) with its change feed on. A month whose load is skipped
  gets no rows; a load that only merges changes gives an incomplete new month.
- The backfill months must be earlier than the first live month: the same key in the same month
  is overwritten by the live flow.
- `pipelines.reset.allowed = false`: a full refresh does not reset the table and does not run the
  backfill again. To reload from scratch, drop the table and the pipeline's state deliberately.
- Both flows' `SEQUENCE BY` must have exactly the same type, nullability included; keep the
  template's `coalesce` and casts.
- Live source is a materialized view: the pipeline runs on the PREVIEW channel with
  `pipelines.externalMetadata.enabled = true` in its configuration (Beta).
