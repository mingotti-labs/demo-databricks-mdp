# Databricks notebook source
# MAGIC %md
# MAGIC # Fact snapshot migration: backfill once, then replace the current month on every load
# MAGIC
# MAGIC Pattern `bronze_publish_fact_snapshot_autocdc_backfill_stream_sql`. Moves a monthly fact
# MAGIC snapshot (`sales_order_snapshot`, one row per order per month end) from notebooks into a
# MAGIC pipeline-owned streaming table. Each load takes **all rows of the live source**, stamps them
# MAGIC with the last day of the current month and replaces that month in the target; earlier
# MAGIC months stay.
# MAGIC
# MAGIC Two Auto CDC SCD type 1 flows, keyed `(snapshot_date, order_id)`, write the target:
# MAGIC 1. **Backfill** (`AUTO CDC ONCE`): streams `sales_order_backfill`, the client's copy of the
# MAGIC    legacy table (`CREATE OR REPLACE TABLE ... AS SELECT * FROM legacy`). It runs in the first
# MAGIC    update only; later updates leave it idle.
# MAGIC 2. **Live**: the temporary view `sales_order_live` streams the change data feed of
# MAGIC    `sales_order_source` and adds `snapshot_date = last_day(current_date())`.
# MAGIC
# MAGIC **The live source must be rewritten in full on every load (`INSERT OVERWRITE`) with its
# MAGIC change data feed on**: the overwrite puts a delete for every old row and an insert for every
# MAGIC new row in the feed, so a new month gets every row and a removed order leaves its month.
# MAGIC Other sources and their fixes: the source matrix in `references/patterns/README.md`.
# MAGIC
# MAGIC The target sets `pipelines.reset.allowed = false`: a full refresh then runs like a normal
# MAGIC update and does not reset the table or run the backfill again.
# MAGIC
# MAGIC Run the steps in order. To copy to another workspace, change the `catalog` and `schema`
# MAGIC widgets. `as_of_date` is **for this test only**: it replaces `current_date()` in the view so
# MAGIC two months run in one sitting (empty = today; keep it after 2026-11-30, the last backfill
# MAGIC month). Step 90 removes everything when `teardown` is `true`.

# COMMAND ----------

dbutils.widgets.text("catalog", "mdp_dev")
dbutils.widgets.text("schema", "pattern_bronze_publish")
dbutils.widgets.text("as_of_date", "")
dbutils.widgets.dropdown("teardown", "false", ["false", "true"])
catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
teardown = dbutils.widgets.get("teardown") == "true"

target = f"{catalog}.{schema}"
backfill = f"{target}.sales_order_backfill"
source = f"{target}.sales_order_source"
snapshot = f"{target}.sales_order_snapshot"
pipeline_name = f"bronze--pattern--publish--fact--snapshot--backfill--stream--sql--{schema}"

notebook_path = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
pipeline_folder = f"/Workspace{notebook_path.rsplit('/', 1)[0]}/transformations/{notebook_path.rsplit('/', 1)[1]}"
pipeline_file = f"{pipeline_folder}/sales_order_snapshot.sql"

base_date = as_of_date or spark.sql("SELECT current_date()").first()[0].isoformat()
month_1, next_as_of, month_2 = [str(v) for v in spark.sql(f"""
SELECT last_day(DATE'{base_date}'), add_months(DATE'{base_date}', 1), last_day(add_months(DATE'{base_date}', 1))
""").first()]
print(target, pipeline_file, f"first month {month_1}, next month {month_2}", sep="\n")

# COMMAND ----------

import io
import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.workspace import ImportFormat

w = WorkspaceClient()


def pipeline_spec(as_of: str) -> dict:
    """Serverless, triggered pipeline over the notebook's transformations folder."""
    return {
        "name": pipeline_name,
        "catalog": catalog,
        "schema": schema,
        "serverless": True,
        "continuous": False,
        "configuration": {"pipelines.numUpdateRetryAttempts": "0", "as_of_date": as_of},
        "libraries": [{"glob": {"include": f"{pipeline_folder}/**"}}],
    }


def run_pipeline(pipeline_id: str) -> str:
    """Start an update, wait for it to finish, print errors, return the update id."""
    update_id = w.pipelines.start_update(pipeline_id).update_id
    while True:
        state = w.pipelines.get_update(pipeline_id, update_id).update.state.value
        if state in ("COMPLETED", "FAILED", "CANCELED"):
            break
        time.sleep(15)
    print(f"update {update_id}: {state}")
    if state != "COMPLETED":
        for e in w.pipelines.list_pipeline_events(pipeline_id, max_results=100):
            if e.level and e.level.value == "ERROR" and e.error:
                for ex in e.error.exceptions or []:
                    print("ERROR:", (ex.message or "")[:800])
        raise RuntimeError(f"pipeline update {state}")
    return update_id


def remove_pipeline() -> None:
    """Delete the pipeline, then drop its target, the hidden twin and its event log."""
    pipeline_ids = [p.pipeline_id for p in w.pipelines.list_pipelines(filter=f"name LIKE '{pipeline_name}'")]
    for pid in pipeline_ids:
        w.pipelines.delete(pid)
    spark.sql(f"DROP TABLE IF EXISTS {snapshot}")
    owners = [pid.replace("-", "_") for pid in pipeline_ids]
    # information_schema, not the tables API: the API does not list twins or event logs.
    for (name,) in spark.sql(f"""
        SELECT table_name FROM {catalog}.information_schema.tables WHERE table_schema = '{schema}'
    """).collect():
        if any(name == f"event_log_{o}" or name.startswith(f"__materialization_mat_{o}_") for o in owners):
            spark.sql(f"DROP TABLE IF EXISTS {target}.`{name}`")
            print("dropped", name)


def month_vs_source(month: str):
    """Rows that differ between the target's month and the live source, both ways (expect none)."""
    cols = "order_id, customer_id, order_amount, order_date, order_status"
    return spark.sql(f"""
    (SELECT 'only in target' AS side, {cols} FROM {snapshot} WHERE snapshot_date = DATE'{month}'
     EXCEPT SELECT 'only in target', {cols} FROM {source})
    UNION ALL
    (SELECT 'only in source', {cols} FROM {source}
     EXCEPT SELECT 'only in source', {cols} FROM {snapshot} WHERE snapshot_date = DATE'{month}')
    """)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 10: the backfill table (the client's copy of the legacy table)
# MAGIC
# MAGIC The client makes it with `CREATE OR REPLACE TABLE sales_order_backfill AS SELECT * FROM
# MAGIC <legacy>`; here the legacy rows are inline. Three month ends; O1 and O2 ship in October.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {backfill} AS
SELECT * FROM VALUES
  (DATE'2026-09-30', 'O1', 'C1', 100.00, DATE'2026-09-05', 'open'),
  (DATE'2026-09-30', 'O2', 'C2', 250.00, DATE'2026-09-10', 'open'),
  (DATE'2026-10-31', 'O1', 'C1', 100.00, DATE'2026-09-05', 'shipped'),
  (DATE'2026-10-31', 'O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  (DATE'2026-10-31', 'O3', 'C3', 300.00, DATE'2026-10-15', 'open'),
  (DATE'2026-11-30', 'O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  (DATE'2026-11-30', 'O3', 'C3', 300.00, DATE'2026-10-15', 'shipped'),
  (DATE'2026-11-30', 'O4', 'C1', 400.00, DATE'2026-11-20', 'open')
  AS t(snapshot_date, order_id, customer_id, order_amount, order_date, order_status)
""")
display(spark.table(backfill).orderBy("snapshot_date", "order_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 15: the live source, change data feed on
# MAGIC
# MAGIC Every load rewrites it in full with `INSERT OVERWRITE`; never `MERGE`, `UPDATE` or `DELETE`
# MAGIC (only the changed rows would reach the stream, and a new month would be incomplete).

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {source} (
  order_id STRING, customer_id STRING, order_amount DECIMAL(10,2), order_date DATE, order_status STRING
)
TBLPROPERTIES (delta.enableChangeDataFeed = true)
""")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 20: first load of the live source

# COMMAND ----------

spark.sql(f"""
INSERT OVERWRITE {source} VALUES
  ('O2', 'C2', 250.00, DATE'2026-09-10', 'shipped'),
  ('O3', 'C3', 300.00, DATE'2026-10-15', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open')
""")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 30: the pipeline file and its target
# MAGIC
# MAGIC The notebook writes `sales_order_snapshot.sql` into `transformations/<notebook name>/` next
# MAGIC to itself; the pipeline (step 55) reads that folder. Steps 40 and 50 add to the file.

# COMMAND ----------

def write_pipeline_file(text: str) -> None:
    w.workspace.mkdirs(pipeline_folder)
    w.workspace.upload(pipeline_file, io.BytesIO(text.encode()), format=ImportFormat.RAW, overwrite=True)


sql_target = """-- Written by the notebook bronze_publish_fact_snapshot_autocdc_backfill_stream_sql (step 30).
CREATE OR REFRESH STREAMING TABLE sales_order_snapshot
TBLPROPERTIES ('pipelines.reset.allowed' = 'false');
"""
write_pipeline_file(sql_target)
print(sql_target)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 40: the backfill (`AUTO CDC ONCE` from `sales_order_history`)
# MAGIC
# MAGIC `ONCE` still needs a streaming source, so the view streams the backfill table. Its sequence
# MAGIC has the same type as the live flow's, nullability included: both flows of one target must
# MAGIC match (`different sequencing types` otherwise).

# COMMAND ----------

sql_backfill = f"""
CREATE TEMPORARY VIEW sales_order_history AS
SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       false AS is_delete,
       STRUCT(CAST(0 AS BIGINT) AS commit_version, 1 AS event_rank) AS seq
FROM STREAM({backfill});

CREATE FLOW backfill_history AS AUTO CDC ONCE INTO sales_order_snapshot
FROM STREAM(sales_order_history)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;
"""
write_pipeline_file(sql_target + sql_backfill)
print(sql_backfill)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 50: the live flow (Auto CDC from the temporary view `sales_order_live`)
# MAGIC
# MAGIC The view stamps every row with the month end of the update's date. It keeps `insert`,
# MAGIC `update_postimage` and `delete` from the change feed; `delete` becomes `APPLY AS DELETE`.
# MAGIC Sequence `(commit version, delete 0 / insert 1)`: an overwrite deletes and re-inserts the
# MAGIC same key in one commit, and the delete must apply first. `${as_of_date}` is the test-only
# MAGIC setting; in production the view uses `last_day(current_date())`.

# COMMAND ----------

sql_live = f"""
CREATE TEMPORARY VIEW sales_order_live AS
SELECT last_day(coalesce(try_to_date('${{as_of_date}}'), current_date())) AS snapshot_date,
       order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       _change_type = 'delete' AS is_delete,
       STRUCT(coalesce(_commit_version, CAST(0 AS BIGINT)) AS commit_version,
              CASE WHEN _change_type = 'delete' THEN 0 ELSE 1 END AS event_rank) AS seq
FROM STREAM({source}) WITH (readChangeFeed = true)
WHERE _change_type IN ('insert', 'update_postimage', 'delete');

CREATE FLOW live_month AS AUTO CDC INTO sales_order_snapshot
FROM STREAM(sales_order_live)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;
"""
write_pipeline_file(sql_target + sql_backfill + sql_live)
print(sql_live)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 55: create the pipeline and run it
# MAGIC
# MAGIC Steps 10 to 20 recreate the tables. A full refresh would not reset the target
# MAGIC (`pipelines.reset.allowed = false`), so a pipeline left by an earlier run is removed with
# MAGIC its target first.

# COMMAND ----------

remove_pipeline()
# REST call: the SDK on serverless notebooks may predate folder (glob) libraries.
pipeline_id = w.api_client.do("POST", "/api/2.0/pipelines", body=pipeline_spec(as_of_date))["pipeline_id"]
print("created pipeline", pipeline_id)

first_update = run_pipeline(pipeline_id)
spark.sql(f"ALTER STREAMING TABLE {snapshot} SET TAGS ('design_pattern' = 'bronze_publish_fact_snapshot_autocdc_backfill_stream_sql')")

HISTORY_HASH = f"""
SELECT count(*) AS n, sum(hash(snapshot_date, order_id, customer_id, order_amount, order_date, order_status, loaded_at)) AS h
FROM {snapshot} WHERE snapshot_date <= DATE'2026-11-30'
"""
history_after_first = spark.sql(HISTORY_HASH).first()
display(spark.sql(f"SELECT * FROM {snapshot} ORDER BY snapshot_date, order_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 60: reload in the same month (O2 amount changed, O3 gone, O5 new), run again

# COMMAND ----------

ROWS_60 = """
  ('O2', 'C2', 275.00, DATE'2026-09-10', 'shipped'),
  ('O4', 'C1', 400.00, DATE'2026-11-20', 'open'),
  ('O5', 'C4', 500.00, DATE'2026-12-03', 'open')
"""
spark.sql(f"INSERT OVERWRITE {source} VALUES {ROWS_60}")
second_update = run_pipeline(pipeline_id)
same_month_ok = month_vs_source(month_1).count() == 0
display(spark.sql(f"SELECT * FROM {snapshot} ORDER BY snapshot_date, order_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 70: the next month's load (test only: `as_of_date` one month later), run again
# MAGIC
# MAGIC The routine load rewrites the source in full even when nothing changed: that is what puts
# MAGIC every row into the new month.

# COMMAND ----------

w.api_client.do("PUT", f"/api/2.0/pipelines/{pipeline_id}", body=pipeline_spec(next_as_of))
spark.sql(f"INSERT OVERWRITE {source} VALUES {ROWS_60}")
third_update = run_pipeline(pipeline_id)
display(spark.sql(f"SELECT * FROM {snapshot} ORDER BY snapshot_date, order_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 80: checks

# COMMAND ----------

results = []

backfill_diff = spark.sql(f"""
(SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status FROM {backfill}
 EXCEPT SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status
 FROM {snapshot} WHERE snapshot_date <= DATE'2026-11-30')
UNION ALL
(SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status
 FROM {snapshot} WHERE snapshot_date <= DATE'2026-11-30'
 EXCEPT SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status FROM {backfill})
""")
results.append(("backfill months equal the backfill table", backfill_diff.count() == 0))

backfill_ran_again = spark.sql(f"""
SELECT count(*) FROM event_log('{pipeline_id}')
WHERE event_type = 'flow_progress' AND origin.update_id IN ('{second_update}', '{third_update}')
  AND origin.flow_name LIKE '%backfill_history' AND details:flow_progress.status = 'RUNNING'
""").first()[0]
results.append((
    "backfill months untouched by later updates (backfill_history idle)",
    spark.sql(HISTORY_HASH).first() == history_after_first and backfill_ran_again == 0,
))

results.append((f"same-month reload replaced {month_1} (O2 changed, O3 removed, O5 added)", same_month_ok))
results.append((f"{month_1} unchanged by the next month's load", month_vs_source(month_1).count() == 0))
results.append((f"new month {month_2} holds every source row", month_vs_source(month_2).count() == 0))

for diff in (backfill_diff, month_vs_source(month_1), month_vs_source(month_2)):
    if diff.count():
        display(diff)

display(spark.sql(f"""
SELECT origin.update_id, origin.flow_name, details:flow_progress.status AS status, timestamp
FROM event_log('{pipeline_id}')
WHERE event_type = 'flow_progress'
ORDER BY timestamp
"""))

for name, ok in results:
    print("PASS" if ok else "FAIL", name)
assert all(ok for _, ok in results), "a check failed"

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 90: remove everything (only when `teardown` is `true`)
# MAGIC
# MAGIC Deletes the pipeline, then drops the tables, the hidden `__materialization_mat_*` twin and
# MAGIC the pipeline's event log.

# COMMAND ----------

if teardown:
    remove_pipeline()
    for table in (source, backfill):
        spark.sql(f"DROP TABLE IF EXISTS {table}")
    w.workspace.delete(pipeline_folder, recursive=True)
    print("teardown done")
else:
    print("teardown skipped (set the widget to true)")
