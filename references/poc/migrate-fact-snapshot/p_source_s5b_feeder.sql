CREATE OR REFRESH STREAMING TABLE zz_src TBLPROPERTIES (delta.enableChangeDataFeed = true);
CREATE FLOW feed AS AUTO CDC INTO zz_src FROM STREAM(mdp_dev.pattern_bronze_publish.zz_in)
KEYS (order_id) APPLY AS DELETE WHEN op = 'D' SEQUENCE BY seq
COLUMNS * EXCEPT (op, seq) STORED AS SCD TYPE 1;
