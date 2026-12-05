-- Probes P1 to P5 (pattern-migrate-fact-snapshot): one target, a once-only backfill flow and a
-- live flow, both Auto CDC SCD type 1 keyed by (snapshot_date, order_id).
-- `as_of_date` (pipeline setting) stands in for current_date() when it holds a date; 'today' uses
-- current_date(). `loaded_at` shows when each row was written.

CREATE OR REFRESH STREAMING TABLE zz_fs_snapshot
TBLPROPERTIES ('pipelines.reset.allowed' = 'false');

CREATE TEMPORARY VIEW zz_fs_history AS
SELECT snapshot_date, order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       false AS is_delete,
       STRUCT(CAST(0 AS BIGINT) AS commit_version, 1 AS event_rank) AS seq
FROM STREAM(mdp_dev.pattern_bronze_publish.zz_fs_backfill);

CREATE FLOW backfill_history AS AUTO CDC ONCE INTO zz_fs_snapshot
FROM STREAM(zz_fs_history)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;

CREATE TEMPORARY VIEW zz_fs_live AS
SELECT last_day(coalesce(try_to_date('${as_of_date}'), current_date())) AS snapshot_date,
       order_id, customer_id, order_amount, order_date, order_status,
       current_timestamp() AS loaded_at,
       _change_type = 'delete' AS is_delete,
       STRUCT(coalesce(_commit_version, CAST(0 AS BIGINT)) AS commit_version,
              CASE WHEN _change_type = 'delete' THEN 0 ELSE 1 END AS event_rank) AS seq
FROM STREAM(mdp_dev.pattern_bronze_publish.zz_fs_source) WITH (readChangeFeed = true)
WHERE _change_type IN ('insert', 'update_postimage', 'delete');

CREATE FLOW live_month AS AUTO CDC INTO zz_fs_snapshot
FROM STREAM(zz_fs_live)
KEYS (snapshot_date, order_id)
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;
