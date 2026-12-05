# pattern-migrate-fact-snapshot Specification

## Purpose
A reference notebook and skill that move a monthly fact snapshot table into a Lakeflow
pipeline-owned streaming table: a one-time flow copies the history, a second flow loads the
live source each month and replaces that month's rows, and the two live in separate flows of
one pipeline file.

## ADDED Requirements

### Requirement: One replicable notebook
The patterns bundle SHALL hold `bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`
in `references/patterns/src/bronze_publish/`. It SHALL carry out its steps in order, take
the catalog and schema from widgets, write its own pipeline file, create or reuse its own
pipeline, and create no table other than `sales_order_backfill`, `sales_order_source` and
`sales_order_snapshot` (and the pipeline's own private views).

#### Scenario: Run in a new schema
- **WHEN** the notebook runs with an empty schema named in the `schema` widget
- **THEN** every check of its checks step passes

#### Scenario: Re-run
- **WHEN** the notebook runs again in the same schema
- **THEN** it reuses the existing pipeline instead of creating a second one

### Requirement: History copied once by its own flow
`sales_order_snapshot` SHALL be a streaming table keyed by `(snapshot_date, order_id)`.
A once-only flow SHALL copy every row of `sales_order_backfill` into it, keeping the
backfill row's `snapshot_date`. The flow SHALL be defined apart from the live flow.

#### Scenario: First update
- **WHEN** the pipeline runs for the first time
- **THEN** every backfill row is a row of `sales_order_snapshot` with the same values

#### Scenario: Later update
- **WHEN** the pipeline runs again without a full refresh
- **THEN** the backfill flow does not run and the backfilled rows are unchanged

### Requirement: Live load stamps and replaces the current month
The live flow SHALL take every row of the live source at each update, whatever way the
source is loaded, stamp `snapshot_date` with the last day of the month of the update's date,
computed in the pipeline file, and write them to `sales_order_snapshot`
so that, for that `snapshot_date`, the table holds exactly the rows of the last load.

#### Scenario: New month
- **WHEN** the source is reloaded in a month that has no snapshot yet and the pipeline runs
- **THEN** that month's rows equal the source and every earlier month is unchanged

#### Scenario: Same month loaded again
- **WHEN** the source is reloaded in the same month with one changed amount, one new order
  and one order missing, and the pipeline runs
- **THEN** that month's changed row holds the new amount, the new order is present and the
  missing order is gone, and every earlier month is unchanged

### Requirement: Full refresh does not reset the table
`sales_order_snapshot` SHALL carry `pipelines.reset.allowed = false`.

#### Scenario: Full refresh requested
- **WHEN** a full refresh of the pipeline is started
- **THEN** the update runs like a normal update: the table is not reset, earlier months are
  unchanged and the once-only backfill flow does not run again

### Requirement: Results checked in the notebook
The checks step SHALL verify the three scenarios above against the table and the pipeline's
event log, print one pass or fail line per check and fail the cell when a check fails.

#### Scenario: Checks pass
- **WHEN** the notebook's steps ran as written
- **THEN** every check prints a pass line

### Requirement: Source requirements documented for both ends
The pattern SHALL document, for every kind of source Unity Catalog can hold (every table
type and format, and for Delta tables every way of writing them), whether it can be the
backfill table and whether it can be the live source, as is or after a named action, with
the evidence for each answer. The kinds SHALL not overlap and SHALL together cover every
source; a kind not tested SHALL say so. It SHALL also state, for each kind of target and
flow, whether a once-only flow and a separate live flow can write the same target.

#### Scenario: Any source is classified
- **WHEN** a source table, view or foreign table is looked up in the documentation
- **THEN** it matches exactly one row, which says for each end whether it works and which
  action, if any, is needed first

### Requirement: Skill for a real table
`references/skills/bronze-publish-fact-snapshot-autocdc-backfill-stream-sql/` SHALL hold a
skill in the same format as the SCD2 migration skills. It SHALL first check the given
backfill table and live source read-only, name the row each belongs to and the actions
needed, and write the pipeline file for the key columns and target only when no action is
left open.

#### Scenario: Source needs an action
- **WHEN** the skill is given a source whose row needs an action
- **THEN** it reports the row and the action and does not write the pipeline file until the
  user confirms the action is done

#### Scenario: Skill output
- **WHEN** the skill's output is run in a scratch pipeline against the notebook's tables
- **THEN** it passes the same checks as the notebook's own file
