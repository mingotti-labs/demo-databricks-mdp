CREATE OR REFRESH STREAMING TABLE zz_src AS SELECT * FROM STREAM(mdp_dev.pattern_bronze_publish.zz_in);
