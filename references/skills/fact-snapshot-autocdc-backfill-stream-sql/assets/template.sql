-- Pattern bronze_publish_fact_snapshot_autocdc_backfill_stream_sql: past months once from the
-- backfill table, then every load replaces the current month with all rows of the live source.
CREATE OR REFRESH STREAMING TABLE {{target}}
TBLPROPERTIES ('pipelines.reset.allowed' = 'false');

CREATE TEMPORARY VIEW {{target}}_history AS
SELECT {{snapshot_col}}, {{keys}}, {{columns}},
       current_timestamp() AS loaded_at,
       false AS is_delete,
       STRUCT(CAST(0 AS BIGINT) AS commit_version, 1 AS event_rank) AS seq
FROM STREAM({{backfill_table}});

CREATE FLOW {{target}}_backfill_history AS AUTO CDC ONCE INTO {{target}}
FROM STREAM({{target}}_history)
KEYS ({{snapshot_col}}, {{keys}})
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;

-- Every row of the source, stamped with this month's last day; an overwrite gives a delete per
-- old row and an insert per new row in one commit, and the delete applies first.
CREATE TEMPORARY VIEW {{target}}_live AS
SELECT last_day(current_date()) AS {{snapshot_col}}, {{keys}}, {{columns}},
       current_timestamp() AS loaded_at,
       _change_type = 'delete' AS is_delete,
       STRUCT(coalesce(_commit_version, CAST(0 AS BIGINT)) AS commit_version,
              CASE WHEN _change_type = 'delete' THEN 0 ELSE 1 END AS event_rank) AS seq
FROM STREAM({{source_table}}) WITH (readChangeFeed = true)
WHERE _change_type IN ('insert', 'update_postimage', 'delete');

CREATE FLOW {{target}}_live_month AS AUTO CDC INTO {{target}}
FROM STREAM({{target}}_live)
KEYS ({{snapshot_col}}, {{keys}})
APPLY AS DELETE WHEN is_delete
SEQUENCE BY seq
COLUMNS * EXCEPT (is_delete, seq)
STORED AS SCD TYPE 1;
