"""Probes P1 to P5 (pattern-migrate-fact-snapshot), one step per call.

Source S3 (Delta table, change feed on, every load an INSERT OVERWRITE); backfill made as the
client does it (CREATE OR REPLACE TABLE ... AS SELECT * FROM legacy). Creates zz_fs_legacy,
zz_fs_backfill, zz_fs_source, the scratch pipeline zz-probe-fact-snapshot, zz_fs_snapshot and
its event log (about 6 slots).

Steps:
  setup     tables, first load of the source, pipeline
  p1        update 1: backfill and live flows into one target (expect 3 past months + Dec)
  p2        update 2, nothing changed: backfill flow idle, table unchanged
  p3p4      same-month reload (O2 amount changed, O5 new, O3 removed), update 3
  p5month   as_of_date 2027-01-15, reload unchanged, update 4 (expect January = source)
  p5noload  as_of_date 2027-02-15, no reload, update 5 (expect no February rows)
  p5full    full refresh (expect refused)
  teardown  delete the pipeline, drop tables, twin and event log
Usage: uv run python p1.py <step> --profile <PROFILE> --warehouse <WAREHOUSE_ID>
"""

import argparse
from pathlib import Path

from probe import SCHEMA, cli, create_pipeline, find_pipeline, run_update, show, sql, update_pipeline, upload

NAME = "zz-probe-fact-snapshot"
COLUMNS = "order_id STRING, customer_id STRING, order_amount DECIMAL(10,2), order_date DATE, order_status STRING"
LEGACY = f"""
CREATE OR REPLACE TABLE {SCHEMA}.zz_fs_legacy AS
SELECT * FROM VALUES
  (DATE'2026-09-30', 'O1', 'C1', 100.00, DATE'2026-09-02', 'open'),
  (DATE'2026-09-30', 'O2', 'C2', 200.00, DATE'2026-09-10', 'open'),
  (DATE'2026-10-31', 'O1', 'C1', 100.00, DATE'2026-09-02', 'shipped'),
  (DATE'2026-10-31', 'O2', 'C2', 200.00, DATE'2026-09-10', 'open'),
  (DATE'2026-10-31', 'O3', 'C3', 300.00, DATE'2026-10-15', 'open'),
  (DATE'2026-11-30', 'O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  (DATE'2026-11-30', 'O3', 'C3', 300.00, DATE'2026-10-15', 'open'),
  (DATE'2026-11-30', 'O4', 'C1', 400.00, DATE'2026-11-20', 'open')
  AS t(snapshot_date, order_id, customer_id, order_amount, order_date, order_status)
"""
BACKFILL = f"CREATE OR REPLACE TABLE {SCHEMA}.zz_fs_backfill AS SELECT * FROM {SCHEMA}.zz_fs_legacy"
SOURCE = f"CREATE OR REPLACE TABLE {SCHEMA}.zz_fs_source ({COLUMNS}) TBLPROPERTIES (delta.enableChangeDataFeed = true)"
LOAD_1 = f"""
INSERT OVERWRITE {SCHEMA}.zz_fs_source VALUES
  ('O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  ('O3', 'C3', 300.00, DATE'2026-10-15', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open')
"""
LOAD_2 = f"""
INSERT OVERWRITE {SCHEMA}.zz_fs_source VALUES
  ('O2', 'C2', 275.00, DATE'2026-09-10', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open'),
  ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')
"""
TARGET = f"SELECT * FROM {SCHEMA}.zz_fs_snapshot ORDER BY snapshot_date, order_id"
CHANGES = f"""
SELECT _commit_version, _change_type, order_id, order_amount
FROM table_changes('{SCHEMA}.zz_fs_source', 0) ORDER BY 1, 2, 3
"""


def month_vs_source(month: str) -> str:
    """Rows that differ between the target's month and the source, both ways (expect none)."""
    cols = "order_id, customer_id, order_amount, order_date, order_status"
    return f"""
(SELECT 'only in target' AS side, {cols} FROM {SCHEMA}.zz_fs_snapshot WHERE snapshot_date = DATE'{month}'
 EXCEPT SELECT 'only in target', {cols} FROM {SCHEMA}.zz_fs_source)
UNION ALL
(SELECT 'only in source', {cols} FROM {SCHEMA}.zz_fs_source
 EXCEPT SELECT 'only in source', {cols} FROM {SCHEMA}.zz_fs_snapshot WHERE snapshot_date = DATE'{month}')
"""


HISTORY_VS_BACKFILL = f"""
(SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status
 FROM {SCHEMA}.zz_fs_snapshot WHERE snapshot_date <= DATE'2026-11-30'
 EXCEPT SELECT * FROM {SCHEMA}.zz_fs_backfill)
UNION ALL
(SELECT * FROM {SCHEMA}.zz_fs_backfill
 EXCEPT SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status
 FROM {SCHEMA}.zz_fs_snapshot WHERE snapshot_date <= DATE'2026-11-30')
"""


def flows(pipeline_id: str) -> str:
    return f"""
SELECT origin.update_id, origin.flow_name, details:flow_progress.status AS status,
       details:flow_progress.metrics.num_output_rows AS rows, timestamp
FROM event_log('{pipeline_id}')
WHERE event_type = 'flow_progress' AND details:flow_progress.status IS NOT NULL
ORDER BY timestamp
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("step")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--warehouse", required=True)
    a = parser.parse_args()
    p, w = a.profile, a.warehouse
    user = cli(p, "current-user", "me")["userName"]
    remote = f"/Workspace/Users/{user}/poc/migrate-fact-snapshot/p1_pipeline.sql"
    pipeline_id = find_pipeline(p, NAME)

    def set_as_of(value: str) -> None:
        update_pipeline(p, pipeline_id, NAME, [remote], {"as_of_date": value})

    if a.step == "setup":
        for statement in (LEGACY, BACKFILL, SOURCE, LOAD_1):
            sql(p, w, statement)
        show(p, w, "backfill history (operation that made it)", f"DESCRIBE HISTORY {SCHEMA}.zz_fs_backfill")
        upload(p, str(Path(__file__).parent / "p1_pipeline.sql"), remote)
        pipeline_id = create_pipeline(p, NAME, [remote], {"as_of_date": "today"})
        print("--- pipeline", pipeline_id)
    elif a.step == "p1":
        upload(p, str(Path(__file__).parent / "p1_pipeline.sql"), remote)
        run_update(p, pipeline_id)
        show(p, w, "target", TARGET)
        show(p, w, "history vs backfill (expect none)", HISTORY_VS_BACKFILL)
        show(p, w, "Dec vs source (expect none)", month_vs_source("2026-12-31"))
    elif a.step == "p2":
        run_update(p, pipeline_id)
        show(p, w, "target", TARGET)
        show(p, w, "flow progress", flows(pipeline_id))
    elif a.step == "p3p4":
        sql(p, w, LOAD_2)
        show(p, w, "source change feed", CHANGES)
        run_update(p, pipeline_id)
        show(p, w, "target", TARGET)
        show(p, w, "Dec vs source (expect none)", month_vs_source("2026-12-31"))
        show(p, w, "history vs backfill (expect none)", HISTORY_VS_BACKFILL)
    elif a.step == "p5month":
        set_as_of("2027-01-15")
        sql(p, w, LOAD_2)
        run_update(p, pipeline_id)
        show(p, w, "target", TARGET)
        show(p, w, "Jan vs source (expect none)", month_vs_source("2027-01-31"))
        show(p, w, "Dec vs source (expect none, Dec unchanged)", month_vs_source("2026-12-31"))
    elif a.step == "p5noload":
        set_as_of("2027-02-15")
        run_update(p, pipeline_id)
        show(p, w, "February rows (expect none: no reload, no stream rows)",
             f"SELECT count(*) FROM {SCHEMA}.zz_fs_snapshot WHERE snapshot_date = DATE'2027-02-28'")
        show(p, w, "flow progress", flows(pipeline_id))
    elif a.step == "p5full":
        run_update(p, pipeline_id, full_refresh=True)
        show(p, w, "target (expect unchanged)", TARGET)
    elif a.step == "teardown":
        owner = pipeline_id.replace("-", "_") if pipeline_id else None
        if pipeline_id:
            cli(p, "pipelines", "delete", pipeline_id)
        for name in ("zz_fs_snapshot", "zz_fs_source", "zz_fs_backfill", "zz_fs_legacy"):
            sql(p, w, f"DROP TABLE IF EXISTS {SCHEMA}.{name}")
        if owner:
            for (name,) in sql(p, w, f"""
                SELECT table_name FROM mdp_dev.information_schema.tables
                WHERE table_schema = 'pattern_bronze_publish'
                  AND (table_name = 'event_log_{owner}' OR table_name LIKE '__materialization_mat_{owner}%')"""):
                sql(p, w, f"DROP TABLE IF EXISTS {SCHEMA}.`{name}`")
                print("dropped", name)


if __name__ == "__main__":
    main()
