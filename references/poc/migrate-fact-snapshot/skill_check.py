"""Skill check (task 3.2): the skill's source check and the .sql file it writes.

1. Creates a backfill table (as the client does, CREATE OR REPLACE TABLE ... AS SELECT), a source
   rewritten in full with change data feed on (`zz_src_ok`) and a source loaded by MERGE with the
   feed off (`zz_src_merge`).
2. Runs the skill's read-only queries (`references/source_check.md`) on each and prints the row
   and the action. Expected: backfill S3, `zz_src_ok` S3 feed on (no action), `zz_src_merge` S2
   feed off (action; no file written for it).
3. Fills `assets/template.sql` for `zz_src_ok` only, runs it in a scratch pipeline, reloads the
   source in the same month and runs again; checks as the notebook does. The new month is the
   notebook's check (the template has `current_date()`, no test date).
4. Removes the scratch pipeline and every table in the schema (probe objects only).
Usage: uv run python skill_check.py --profile <PROFILE> --warehouse <ID>
"""

import argparse
from pathlib import Path

from probe import SCHEMA, cli, create_pipeline, find_pipeline, run_update, show, sql, upload

SKILL = Path(__file__).parents[2] / "skills/fact-snapshot-autocdc-backfill-stream-sql"
NAME = "zz-probe-skill-check"
CATALOG, SCH = SCHEMA.split(".")
COLS = "order_id, customer_id, order_amount, order_date, order_status"
TYPED = "order_id STRING, customer_id STRING, order_amount DECIMAL(10,2), order_date DATE, order_status STRING"
ROWS_1 = """('O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  ('O3', 'C3', 300.00, DATE'2026-10-15', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open')"""
ROWS_2 = """('O2', 'C2', 275.00, DATE'2026-09-10', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open'),
  ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')"""


def setup(p: str, w: str) -> None:
    sql(p, w, f"""CREATE OR REPLACE TABLE {SCHEMA}.zz_backfill AS SELECT * FROM VALUES
      (DATE'2026-10-31', 'O1', 'C1', 100.00, DATE'2026-09-05', 'shipped'),
      (DATE'2026-11-30', 'O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
      (DATE'2026-11-30', 'O4', 'C1', 400.00, DATE'2026-11-20', 'open')
      AS t(snapshot_date, {COLS})""")
    sql(p, w, f"CREATE OR REPLACE TABLE {SCHEMA}.zz_src_ok ({TYPED}) TBLPROPERTIES (delta.enableChangeDataFeed = true)")
    sql(p, w, f"INSERT OVERWRITE {SCHEMA}.zz_src_ok VALUES {ROWS_1}")
    sql(p, w, f"CREATE OR REPLACE TABLE {SCHEMA}.zz_src_merge ({TYPED})")
    sql(p, w, f"INSERT INTO {SCHEMA}.zz_src_merge VALUES {ROWS_1}")
    sql(p, w, f"""MERGE INTO {SCHEMA}.zz_src_merge t USING (SELECT * FROM VALUES {ROWS_2} AS s({COLS})) s
      ON t.order_id = s.order_id
      WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT * WHEN NOT MATCHED BY SOURCE THEN DELETE""")


def check_source(p: str, w: str, table: str, end: str) -> tuple[str, str]:
    """The skill's step 1 for one table at one end (backfill or live): its row and the action."""
    kind = show(p, w, f"{table}: query 1", f"""SELECT table_type, data_source_format FROM {CATALOG}.information_schema.tables
        WHERE table_schema = '{SCH}' AND table_name = '{table}'""")[0]
    props = dict(sql(p, w, f"SHOW TBLPROPERTIES {SCHEMA}.{table}"))
    feed = props.get("delta.enableChangeDataFeed") == "true"
    print(f"--- {table}: query 2, delta.enableChangeDataFeed = {feed}")
    history = show(p, w, f"{table}: query 3", f"""SELECT operation, operationParameters.mode AS mode, count(*) AS n
        FROM (DESCRIBE HISTORY {SCHEMA}.{table} LIMIT 100) GROUP BY ALL""")
    ops = {op for op, _, _ in history}
    modes = {mode for _, mode, _ in history}
    if kind[0] not in ("MANAGED", "EXTERNAL"):
        return kind[0], "see the matrix"
    if ops & {"MERGE", "UPDATE", "DELETE"}:
        row = "S2"
    elif "Overwrite" in modes or "CREATE OR REPLACE TABLE AS SELECT" in ops or "TRUNCATE" in ops:
        row = "S3"
    else:
        row = "S1"
    if end == "backfill":
        return row, "none (any Delta table is read once)"
    actions = {
        "S1": "load by INSERT OVERWRITE of all rows and turn the change data feed on",
        "S2": "load by INSERT OVERWRITE of all rows" + ("" if feed else " and turn the change data feed on"),
        "S3": "none" if feed else "turn the change data feed on before the first run",
    }
    return f"{row}, feed {'on' if feed else 'off'}", actions[row]


def fill(target: str, source: str) -> str:
    values = {
        "target": target, "backfill_table": f"{SCHEMA}.zz_backfill", "source_table": f"{SCHEMA}.{source}",
        "snapshot_col": "snapshot_date", "keys": "order_id",
        "columns": "customer_id, order_amount, order_date, order_status",
    }
    text = (SKILL / "assets/template.sql").read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    assert "{{" not in text
    return text


def month_vs_source(month: str) -> str:
    return f"""
(SELECT 'only in target' AS side, {COLS} FROM {SCHEMA}.zz_skill WHERE snapshot_date = {month}
 EXCEPT SELECT 'only in target', {COLS} FROM {SCHEMA}.zz_src_ok)
UNION ALL
(SELECT 'only in source', {COLS} FROM {SCHEMA}.zz_src_ok
 EXCEPT SELECT 'only in source', {COLS} FROM {SCHEMA}.zz_skill WHERE snapshot_date = {month})"""


BACKFILL_DIFF = f"""
(SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_backfill
 EXCEPT SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_skill WHERE snapshot_date <= DATE'2026-11-30')
UNION ALL
(SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_skill WHERE snapshot_date <= DATE'2026-11-30'
 EXCEPT SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_backfill)"""


def teardown(p: str, w: str) -> None:
    found = find_pipeline(p, NAME)
    if found:
        cli(p, "pipelines", "delete", found)
    for name, table_type in sql(p, w, f"""SELECT table_name, table_type FROM {CATALOG}.information_schema.tables
        WHERE table_schema = '{SCH}' ORDER BY table_name LIKE 'zz_%' DESC"""):
        kind_word = "MATERIALIZED VIEW" if table_type == "MATERIALIZED_VIEW" else "TABLE"
        sql(p, w, f"DROP {kind_word} IF EXISTS {SCHEMA}.`{name}`")
        print("dropped", name)
    print("left in schema:", sql(p, w, f"SELECT table_name FROM {CATALOG}.information_schema.tables WHERE table_schema = '{SCH}'"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True)
    parser.add_argument("--warehouse", required=True)
    a = parser.parse_args()
    p, w = a.profile, a.warehouse

    setup(p, w)
    for table, end in (("zz_backfill", "backfill"), ("zz_src_ok", "live"), ("zz_src_merge", "live")):
        row, action = check_source(p, w, table, end)
        print(f"=== {table} ({end} end): row {row}; action: {action}")

    user = cli(p, "current-user", "me")["userName"]
    local = Path(__file__).parent / "skill_check_zz_skill.sql"
    local.write_text(fill("zz_skill", "zz_src_ok"), newline="\n")
    remote = f"/Workspace/Users/{user}/poc/migrate-fact-snapshot/skill_check/zz_skill.sql"
    upload(p, str(local), remote)
    pipeline_id = create_pipeline(p, NAME, [remote])
    print(f"--- pipeline {pipeline_id}")
    month = "last_day(current_date())"
    if run_update(p, pipeline_id) == "COMPLETED":
        show(p, w, "backfill months vs backfill table (expect none)", BACKFILL_DIFF)
        show(p, w, "current month vs source (expect none)", month_vs_source(month))
        sql(p, w, f"INSERT OVERWRITE {SCHEMA}.zz_src_ok VALUES {ROWS_2}")
        if run_update(p, pipeline_id) == "COMPLETED":
            show(p, w, "target", f"SELECT snapshot_date, {COLS} FROM {SCHEMA}.zz_skill ORDER BY 1, 2")
            show(p, w, "same-month reload: current month vs source (expect none)", month_vs_source(month))
            show(p, w, "backfill months unchanged (expect none)", BACKFILL_DIFF)
    teardown(p, w)


if __name__ == "__main__":
    main()
