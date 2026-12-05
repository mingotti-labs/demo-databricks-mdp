-- Pattern bronze_publish_fact_snapshot_autocdc_backfill_stream_sql: past months once from the
-- backfill table, then every load replaces the current month with all rows of the live source.
CREATE OR REFRESH STREAMING TABLE zz_skill
TBLPROPERTIES ('pipelines.reset.allowed' = 'false');

CREATE TEMPORARY VIEW zz_skill_history AS
SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       false AS is_delete,
       STRUCT(CAST(0 AS BIGINT) AS commit_version, 1 AS event_rank) AS seq
FROM STREAM(mdp_dev.pattern_bronze_publish.zz_backfill);

CREATE FLOW zz_skill_backfill_history AS AUTO CDC ONCE INTO zz_skill
FROM STREAM(zz_skill_history)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;

-- Every row of the source, stamped with this month's last day; an overwrite gives a delete per
-- old row and an insert per new row in one commit, and the delete applies first.
CREATE TEMPORARY VIEW zz_skill_live AS
SELECT last_day(current_date()) AS snapshot_date, order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       _change_type = 'delete' AS is_delete,
       STRUCT(coalesce(_commit_version, CAST(0 AS BIGINT)) AS commit_version,
              CASE WHEN _change_type = 'delete' THEN 0 ELSE 1 END AS event_rank) AS seq
FROM STREAM(mdp_dev.pattern_bronze_publish.zz_src_ok) WITH (readChangeFeed = true)
WHERE _change_type IN ('insert', 'update_postimage', 'delete');

CREATE FLOW zz_skill_live_month AS AUTO CDC INTO zz_skill
FROM STREAM(zz_skill_live)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;
