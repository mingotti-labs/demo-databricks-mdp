"""Source matrix probes (pattern-migrate-fact-snapshot, design D6), one source kind per run.

Each kind creates the source `zz_src` and a scratch pipeline whose one target `zz_tgt` has
both flows reading that same source: the backfill end (`AUTO CDC ONCE`, stamped 2026-11-30)
and the live end (stamped with `as_of_date`). Each kind is written the way such a source is
normally written: same-month load (O2 changed, O3 removed, O5 new) and a routine load next
month with no data change.

Kinds:
  s1      Delta table, rows only added, change feed off
  s2      Delta table, MERGE of changed rows only, change feed off
  s2cdf   as s2, change feed on
  s3      Delta table, INSERT OVERWRITE, change feed off (s3 with change feed on: p1.py)
  s5a     streaming table of another pipeline (`zz-probe-feeder`), append-only, from zz_in
  s5b     streaming table of another pipeline, Auto CDC SCD1 target of change events in zz_in,
          change feed on, read through its change feed
  s6      materialized view created in SQL over zz_in (MERGE), read as a plain stream
  s6cdf   as s6, change feed on, read through its change feed
  s6x     as s6cdf with the documented settings: view with row tracking and
          `pipelines.externalMetadata.enabled`, reader pipeline on PREVIEW; live flow only
          (a materialized view cannot be streamed plainly, so no backfill flow)
  s6full  as s6x, the new month starts with REFRESH MATERIALIZED VIEW ... FULL
  s6same  as s6full, the view defined in the snapshot pipeline itself (P6); the new month
          is an update with a full refresh of the view only (full_refresh_selection)
Steps: setup, u1, reload, month, teardown
Usage: uv run python p_source.py <kind> <step> --profile <PROFILE> --warehouse <WAREHOUSE_ID>
"""

import argparse
from pathlib import Path

from probe import SCHEMA, cli, create_pipeline, find_pipeline, run_update, show, sql, update_pipeline, upload

NAME = "zz-probe-source"
FEEDER = "zz-probe-feeder"
SRC = f"{SCHEMA}.zz_src"
IN = f"{SCHEMA}.zz_in"
COLUMNS = "order_id STRING, customer_id STRING, order_amount DECIMAL(10,2), order_date DATE, order_status STRING"
COLS = "order_id, customer_id, order_amount, order_date, order_status"
ROWS_1 = """('O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  ('O3', 'C3', 300.00, DATE'2026-10-15', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open')"""
ROWS_2 = """('O2', 'C2', 275.00, DATE'2026-09-10', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open'),
  ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')"""


def merge(rows: str, table: str = SRC) -> str:
    """Incremental MERGE: update changed rows, insert new ones, delete missing ones."""
    return f"""
MERGE INTO {table} t USING (SELECT * FROM VALUES {rows} AS s({COLS})) s ON t.order_id = s.order_id
WHEN MATCHED AND (t.order_amount <> s.order_amount OR t.order_status <> s.order_status) THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
WHEN NOT MATCHED BY SOURCE THEN DELETE
"""


def create(cdf: bool) -> str:
    props = " TBLPROPERTIES (delta.enableChangeDataFeed = true)" if cdf else ""
    return f"CREATE OR REPLACE TABLE {SRC} ({COLUMNS}){props}"


KINDS = {
    "s1": {
        "cdf": False,
        "setup": [create(False), f"INSERT INTO {SRC} VALUES {ROWS_1}"],
        "reload": [f"INSERT INTO {SRC} VALUES ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')"],
        "month": [],
        "note": "append-only: O2 cannot change and O3 cannot be removed; next month nothing new arrives",
    },
    "s2": {
        "cdf": False,
        "setup": [create(False), f"INSERT INTO {SRC} VALUES {ROWS_1}"],
        "reload": [merge(ROWS_2)],
        "month": [merge(ROWS_2)],
        "note": "MERGE without change feed",
    },
    "s2cdf": {
        "cdf": True,
        "setup": [create(True), f"INSERT INTO {SRC} VALUES {ROWS_1}"],
        "reload": [merge(ROWS_2)],
        "month": [merge(ROWS_2)],
        "note": "MERGE with change feed: only changed rows in the feed",
    },
    "s3": {
        "cdf": False,
        "setup": [create(False), f"INSERT OVERWRITE {SRC} VALUES {ROWS_1}"],
        "reload": [f"INSERT OVERWRITE {SRC} VALUES {ROWS_2}"],
        "month": [f"INSERT OVERWRITE {SRC} VALUES {ROWS_2}"],
        "note": "INSERT OVERWRITE without change feed",
    },
    "s5a": {
        "cdf": False,
        "setup": [f"CREATE OR REPLACE TABLE {IN} ({COLUMNS})", f"INSERT INTO {IN} VALUES {ROWS_1}"],
        "feeder": f"CREATE OR REFRESH STREAMING TABLE zz_src AS SELECT * FROM STREAM({IN});",
        "reload": [f"INSERT INTO {IN} VALUES ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')"],
        "month": [],
        "note": "append-only streaming table of another pipeline",
    },
    "s5b": {
        "cdf": True,
        "setup": [
            f"CREATE OR REPLACE TABLE {IN} ({COLUMNS}, op STRING, seq BIGINT)",
            f"INSERT INTO {IN} SELECT *, 'U', 1 FROM VALUES {ROWS_1} AS s({COLS})",
        ],
        "feeder": f"""CREATE OR REFRESH STREAMING TABLE zz_src TBLPROPERTIES (delta.enableChangeDataFeed = true);
CREATE FLOW feed AS AUTO CDC INTO zz_src FROM STREAM({IN})
KEYS (order_id) APPLY AS DELETE WHEN op = 'D' SEQUENCE BY seq
COLUMNS * EXCEPT (op, seq) STORED AS SCD TYPE 1;""",
        "reload": [f"""INSERT INTO {IN} VALUES
  ('O2', 'C2', 275.00, DATE'2026-09-10', 'shipped', 'U', 2),
  ('O3', 'C3', 300.00, DATE'2026-10-15', 'shipped', 'D', 2),
  ('O5', 'C4', 500.00, DATE'2026-12-03', 'open', 'U', 2)"""],
        "month": [],
        "note": "Auto CDC SCD1 streaming table of another pipeline, change feed on; no events next month",
    },
    "s6": {
        "cdf": False,
        "setup": [
            f"CREATE OR REPLACE TABLE {IN} ({COLUMNS})",
            f"INSERT INTO {IN} VALUES {ROWS_1}",
            f"CREATE OR REPLACE MATERIALIZED VIEW {SRC} AS SELECT * FROM {IN}",
        ],
        "reload": [merge(ROWS_2, IN), f"REFRESH MATERIALIZED VIEW {SRC}"],
        "month": [f"REFRESH MATERIALIZED VIEW {SRC}"],
        "note": "materialized view (SQL), plain stream",
    },
    "s6cdf": {
        "cdf": True,
        "setup": [
            f"CREATE OR REPLACE TABLE {IN} ({COLUMNS})",
            f"INSERT INTO {IN} VALUES {ROWS_1}",
            f"""CREATE OR REPLACE MATERIALIZED VIEW {SRC}
TBLPROPERTIES (delta.enableChangeDataFeed = true) AS SELECT * FROM {IN}""",
        ],
        "reload": [merge(ROWS_2, IN), f"REFRESH MATERIALIZED VIEW {SRC}"],
        "month": [f"REFRESH MATERIALIZED VIEW {SRC}"],
        "note": "materialized view (SQL), change feed on, read through its change feed",
    },
    "s6x": {
        "cdf": True,
        "backfill": False,
        "channel": "PREVIEW",
        "config": {"pipelines.externalMetadata.enabled": "true"},
        "setup": [
            f"CREATE OR REPLACE TABLE {IN} ({COLUMNS})",
            f"INSERT INTO {IN} VALUES {ROWS_1}",
            f"""CREATE OR REPLACE MATERIALIZED VIEW {SRC}
TBLPROPERTIES ('delta.enableRowTracking' = 'true', 'pipelines.externalMetadata.enabled' = 'true')
AS SELECT * FROM {IN}""",
        ],
        "reload": [merge(ROWS_2, IN), f"REFRESH MATERIALIZED VIEW {SRC}"],
        "month": [f"REFRESH MATERIALIZED VIEW {SRC}"],
        "note": "materialized view, documented change feed settings, reader on PREVIEW",
    },
}
KINDS["s6full"] = {
    **KINDS["s6x"],
    "month": [f"REFRESH MATERIALIZED VIEW {SRC} FULL"],
    "note": "as s6x, the new month starts with a full refresh of the view",
}
KINDS["s6same"] = {
    **KINDS["s6x"],
    "setup": [f"CREATE OR REPLACE TABLE {IN} ({COLUMNS})", f"INSERT INTO {IN} VALUES {ROWS_1}"],
    "inline": f"""CREATE OR REFRESH MATERIALIZED VIEW zz_src
TBLPROPERTIES ('delta.enableRowTracking' = 'true', 'pipelines.externalMetadata.enabled' = 'true')
AS SELECT * FROM {IN};
""",
    "reload": [merge(ROWS_2, IN)],
    "month": [],
    "month_refresh": ["zz_src"],
    "note": "as s6full, but the view is defined in the snapshot pipeline itself",
}


def pipeline_sql(cdf: bool, backfill: bool = True) -> str:
    """Backfill and live flows, both from zz_src; the live view reads the change feed when on."""
    live_from = f"STREAM({SRC}) WITH (readChangeFeed = true)" if cdf else f"STREAM({SRC})"
    live_delete = "_change_type = 'delete'" if cdf else "false"
    live_seq = "coalesce(_commit_version, CAST(0 AS BIGINT))" if cdf else "CAST(0 AS BIGINT)"
    live_rank = "CASE WHEN _change_type = 'delete' THEN 0 ELSE 1 END" if cdf else "1"
    live_where = "WHERE _change_type IN ('insert', 'update_postimage', 'delete')" if cdf else ""
    flow = """KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;"""
    text = f"""-- Generated by p_source.py (change feed {'on' if cdf else 'off'}).
CREATE OR REFRESH STREAMING TABLE zz_tgt TBLPROPERTIES ('pipelines.reset.allowed' = 'false');

{{BACKFILL_START}}CREATE TEMPORARY VIEW zz_backfill AS
SELECT DATE'2026-11-30' AS snapshot_date, {COLS}, false AS is_delete,
       STRUCT(CAST(0 AS BIGINT) AS commit_version, 1 AS event_rank) AS seq
FROM STREAM({SRC});

CREATE FLOW backfill_history AS AUTO CDC ONCE INTO zz_tgt FROM STREAM(zz_backfill)
{flow}
{{BACKFILL_END}}
CREATE TEMPORARY VIEW zz_live AS
SELECT last_day(coalesce(try_to_date('${{as_of_date}}'), current_date())) AS snapshot_date, {COLS},
       {live_delete} AS is_delete,
       STRUCT({live_seq} AS commit_version, {live_rank} AS event_rank) AS seq
FROM {live_from}
{live_where};

CREATE FLOW live_month AS AUTO CDC INTO zz_tgt FROM STREAM(zz_live)
{flow}
"""
    if backfill:
        return text.replace("{BACKFILL_START}", "").replace("{BACKFILL_END}", "")
    start, end = text.index("{BACKFILL_START}"), text.index("{BACKFILL_END}") + len("{BACKFILL_END}")
    return text[:start] + "-- no backfill flow: this source cannot be streamed plainly\n" + text[end:]


def month_vs_source(month: str) -> str:
    """Rows that differ between the target's month and the source, both ways (expect none)."""
    return f"""
(SELECT 'only in target' AS side, {COLS} FROM {SCHEMA}.zz_tgt WHERE snapshot_date = DATE'{month}'
 EXCEPT SELECT 'only in target', {COLS} FROM {SRC})
UNION ALL
(SELECT 'only in source', {COLS} FROM {SRC}
 EXCEPT SELECT 'only in source', {COLS} FROM {SCHEMA}.zz_tgt WHERE snapshot_date = DATE'{month}')
"""


TARGET = f"SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_tgt ORDER BY snapshot_date, order_id"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("step", choices=["setup", "u1", "reload", "month", "teardown"])
    parser.add_argument("--profile", required=True)
    parser.add_argument("--warehouse", required=True)
    a = parser.parse_args()
    p, w, kind = a.profile, a.warehouse, KINDS[a.kind]
    user = cli(p, "current-user", "me")["userName"]
    remote = f"/Workspace/Users/{user}/poc/migrate-fact-snapshot/p_source_{a.kind}.sql"
    pipeline_id = find_pipeline(p, NAME)
    print(f"=== kind {a.kind}: {kind['note']}; step {a.step}")

    def load(statements: list[str]) -> None:
        """Write the source; a streaming table source is then refreshed by its own pipeline."""
        for statement in statements:
            sql(p, w, statement)
        if "feeder" in kind:
            run_update(p, find_pipeline(p, FEEDER))

    if a.step == "setup":
        if "feeder" in kind:
            feeder_local = Path(__file__).parent / f"p_source_{a.kind}_feeder.sql"
            feeder_local.write_text(kind["feeder"] + "\n")
            feeder_remote = remote.replace(".sql", "_feeder.sql")
            upload(p, str(feeder_local), feeder_remote)
            create_pipeline(p, FEEDER, [feeder_remote])
        load(kind["setup"])
        local = Path(__file__).parent / f"p_source_{a.kind}_pipeline.sql"
        local.write_text(kind.get("inline", "") + pipeline_sql(kind["cdf"], kind.get("backfill", True)))
        upload(p, str(local), remote)
        pipeline_id = create_pipeline(p, NAME, [remote], {"as_of_date": "2026-12-15", **kind.get("config", {})},
                                      kind.get("channel", "CURRENT"))
        print("--- pipeline", pipeline_id)
    elif a.step == "u1":
        if run_update(p, pipeline_id) == "COMPLETED":
            show(p, w, "target", TARGET)
            show(p, w, "backfill end: Nov vs source (expect none)", month_vs_source("2026-11-30"))
            show(p, w, "live end: Dec vs source (expect none)", month_vs_source("2026-12-31"))
    elif a.step == "reload":
        load(kind["reload"])
        if run_update(p, pipeline_id) == "COMPLETED":
            show(p, w, "target", TARGET)
            show(p, w, "same month: Dec vs source (expect none)", month_vs_source("2026-12-31"))
    elif a.step == "month":
        update_pipeline(p, pipeline_id, NAME, [remote], {"as_of_date": "2027-01-15", **kind.get("config", {})},
                        kind.get("channel", "CURRENT"))
        load(kind["month"])
        if run_update(p, pipeline_id, refresh_selection=kind.get("month_refresh")) == "COMPLETED":
            show(p, w, "target", TARGET)
            show(p, w, "new month: Jan vs source (expect none)", month_vs_source("2027-01-31"))
    elif a.step == "teardown":
        for name in (NAME, FEEDER):
            found = find_pipeline(p, name)
            if found:
                cli(p, "pipelines", "delete", found)
        # The schema holds only probe objects: drop every zz_ table, twin and event log in it.
        for name, table_type in sql(p, w, """
            SELECT table_name, table_type FROM mdp_dev.information_schema.tables
            WHERE table_schema = 'pattern_bronze_publish'
            ORDER BY table_name LIKE 'zz_%' DESC"""):
            kind_word = "MATERIALIZED VIEW" if table_type == "MATERIALIZED_VIEW" else "TABLE"
            sql(p, w, f"DROP {kind_word} IF EXISTS {SCHEMA}.`{name}`")
            print("dropped", name)
        print("left in schema:", sql(p, w, """
            SELECT table_name FROM mdp_dev.information_schema.tables WHERE table_schema = 'pattern_bronze_publish'"""))

if __name__ == "__main__":
    main()
