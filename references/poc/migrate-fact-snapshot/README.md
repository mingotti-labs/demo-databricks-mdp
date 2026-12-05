# Probes: pattern-migrate-fact-snapshot

Dev, `mdp_dev.pattern_bronze_publish`, profile DEFAULT, 2026-12-05. Helpers in `probe.py`.
Every probe target is a streaming table with two Auto CDC SCD1 flows keyed by
`(snapshot_date, order_id)`: `backfill_history` (`ONCE`) and `live_month`, the date stamped as
`last_day(...)` in a temporary view (`as_of_date` pipeline setting stands in for `current_date()`).

## P1 to P5 (`p1.py`, `p1_pipeline.sql`)

Backfill made as the client does it (`CREATE OR REPLACE TABLE ... AS SELECT * FROM legacy`);
live source a Delta table loaded by `INSERT OVERWRITE`, change data feed on.

| Probe | Result | File |
|---|---|---|
| P1 two SCD1 flows, one `ONCE`, into one target | works; history equals the backfill, the month equals the source. Both flows' `SEQUENCE BY` must have the same type including nullability (`had different sequencing types`) | `p1_result_attempt1_sequence_types.txt`, `p1_result.txt` |
| P2 backfill in later updates | `IDLE`, no row rewritten | `p2_result.txt` |
| P3 overwrite in the change feed | one commit: a delete per old row, an insert per new row; `STRUCT(_commit_version, event_rank)` applies the delete before the insert of the same key | `p3p4_result.txt` |
| P4 same-month reload | changed row updated, new row added, removed row deleted, other months unchanged | `p3p4_result.txt` |
| P5 new month with a reload | the new month equals the source; earlier month unchanged; `loaded_at` new in each update | `p5month_result.txt` |
| P5 new month without a reload | no rows for that month (nothing in the stream) | `p5noload_result.txt` |
| P5 full refresh, `pipelines.reset.allowed = false` | not refused: the update runs as a normal one, table not reset, backfill stays `IDLE` | `p5full_result.txt`, `p5full_events.txt` |

## Source matrix (`p_source.py`)

One source per run; the backfill end and the live end both read it. Steps: first load and
update; same-month load (O2 changed, O3 removed, O5 new) done the way the kind is written;
next month's routine load with no data change.

| Kind | Backfill end | Live: first month | Live: same month | Live: new month | File |
|---|---|---|---|---|---|
| S1 Delta, rows only added | works | works | added rows only (cannot change or remove) | empty | `source_s1_result.txt` |
| S2 Delta, MERGE, change feed off | works | works | fails, `DELTA_SOURCE_TABLE_IGNORE_CHANGES`, every later update too | fails | `source_s2_result.txt` |
| S2 Delta, MERGE, change feed on | works | works | works (update, insert, delete) | empty | `source_s2cdf_result.txt` |
| S3 Delta, overwrite, change feed off | works | works | fails, `DELTA_SOURCE_TABLE_IGNORE_CHANGES` | fails | `source_s3_result.txt` |
| S3 Delta, overwrite, change feed on | works (P1) | works | works | works | P1 to P5 |
| S5a streaming table, append-only | works | works | added rows only | empty | `source_s5a_result.txt` |
