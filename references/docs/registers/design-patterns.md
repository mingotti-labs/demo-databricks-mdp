# Design Patterns Register

Every design pattern implemented in this repo, one entry each. Update it when a
pattern is introduced, split or retired. [data-sources.md](data-sources.md)
links each source to the patterns it uses.

**ID**: `<layer>_<technology>_<variant>_<language>`, language last and omitted
when the pattern is language-agnostic.
**Evidence**: where it was actually run — `prd`, `dev`, or `documented only`
(deployable reference material that was never run; its behaviour comes from
Databricks' docs, not from this repo).

**Finding a pattern from a table**: every table that uses a pattern carries the
Unity Catalog tag `design_pattern = <ID>`, set after each run by
`src/common/tag_design_patterns.py` (mapping: `src/common/design_patterns.yml`)
and, for the pattern-only tables, by the `tag--pattern` job in
`references/patterns/`. One value per table: the pattern that decides its shape.

## Ingestion (Bronze)

Entries marked `documented only` with no code come from Databricks' ingestion
overview (<https://docs.databricks.com/aws/en/ingestion/overview>, read
2026-10-21), which recommends starting with the most managed option and moving
down only if it does not fit. Release stages change; check the docs before
relying on one.

### bronze_lakeflow_query_postgresql
Lakeflow Connect, query-based (gateway-free), reading a Postgres source through
a Unity Catalog Connection. Pick it for a relational source when CDC (which
needs classic compute) is unavailable. Hard deletes are not propagated; new
tables must be added explicitly. Code: `references/patterns/resources/pipelines/pattern_bronze_lakeflow_query_postgresql.pipeline.yml`
(no source file; deploy steps in `references/patterns/README.md`; tables `pattern_bronze.lakeflow_query_postgresql_<table>`).
Used by: none (reference; formerly neon). Evidence: `dev`.

### bronze_lakeflow_saas
Lakeflow Connect managed connector pulling from a SaaS application (Salesforce,
Workday Reports, ServiceNow, Google Analytics 4, HubSpot, Confluence and others)
through a UC Connection, into governed Delta tables on a serverless ingestion
pipeline. Pick it for a SaaS source with a managed connector. Pipelines carry an
`ingestion_definition` (never `libraries`) and run triggered only; connector
availability varies by release stage, so check Databricks' connector reference.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_lakeflow_cdc
Lakeflow Connect database connector with change data capture: an ingestion
gateway in the customer's network stages change events to a UC Volume and a
serverless ingestion pipeline applies them as CDC. Pick it for a database that
exposes a change feed (SQL Server, PostgreSQL, MySQL, Oracle; release stage
varies by connector). The gateway
needs classic compute, which Free Edition does not have, which is why Neon uses
`bronze_lakeflow_query_postgresql` instead.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_lakeflow_community
Community connectors: template-based connectors outside Databricks' managed
catalog (Databricks Labs' separate "Community Connectors" repo and CLI),
open source and not backed by Databricks SLAs. For a source with no managed
connector. Considered and not chosen for CKAN (see
`phase3d-acnc-charity-register-ingestion`'s design.md), which uses
`bronze_custom_ckan_python` instead.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_lakeflow_file
Lakeflow Connect file connectors: ingest files from services such as SharePoint
and Google Drive (managed connectors) into Delta tables. Pick it when files live
in an application, not on cloud object storage; for object storage use the
Auto Loader entries below. SFTP is listed among the standard connectors, where
you build the pipeline yourself.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_streaming_kafka_python
Continuous ingestion from a message bus (Apache Kafka, and per the docs also
Kinesis, Pub/Sub and Pulsar) with Structured Streaming, a Lakeflow pipeline or
Databricks SQL, at increasing levels of managed behaviour. Pick it when the
source is an event stream you can subscribe to. Distinct from Zerobus, where the
producer pushes.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_zerobus_direct_write
Zerobus Ingest: a push-based service where the producing application writes
records straight into a Unity Catalog Delta table over gRPC, REST or OTLP, with
no message bus. The table schema is the contract and is never auto-evolved;
records that no longer fit go to a fallback location. Pick it when you control
the producer. Release stage differs by feature (core managed and streaming
tables generally available; some options in preview or beta).
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_federation_foreign_catalog
Lakehouse Federation: register the source as a foreign catalog and query it in
place, with no copy. Pick it for occasional or exploratory reads, not for
history or heavy workloads. The iac repo's Neon connectivity check used a
temporary foreign catalog this way (see `demo-databricks-iac`'s
`phase3a-neon-uc-connection`).
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_delta_sharing
Receive a partner's data as a share, with no pipeline of your own. The docs'
ingestion overview lists this as OpenSharing. Pick it when the provider already
publishes a share.
Code: none. Used by: none (reference). Evidence: `documented only`.

### bronze_autoloader_add_new_columns_python
Auto Loader streaming table over files in a UC Volume, schema evolution mode
`addNewColumns`. A new column restarts the flow once and Databricks starts the
update again on its own. Pair with `rescuedDataColumn` as a safety net.
Code: `references/patterns/src/bronze/autoloader_add_new_columns_python.py` (table `pattern_bronze.autoloader_add_new_columns_python`).
Used by: none (reference; formerly clickstream). Evidence: `dev`.

### bronze_autoloader_{rescue,fail_on_new_columns,none}_python, bronze_autoloader_{add_new_columns,rescue,fail_on_new_columns,none}_sql
The other seven schema-evolution variants, each its own deployable pipeline with
an in-code write-up of its behaviour and recovery workflow.
Code: `references/patterns/src/bronze/autoloader_<mode>_<language>.{py,sql}` (a separate dev-only bundle).
Used by: none (reference). Evidence: `documented only`.

### bronze_custom_ckan_python
Reusable PySpark custom data source over any CKAN `datastore_search` API: schema
from CKAN field metadata, offset-range partitions, `row_limit` for non-prd
volume. The classes stay inline in the pipeline file because they are pickled to
a worker process that does not inherit `sys.path`.
Code: `src/layers/bronze/acnc/charity_register_raw.py`.
Used by: [acnc](data-sources.md#acnc). Evidence: `prd`.

### bronze_custom_arcgis_python
Reusable PySpark custom data source over an Esri ArcGIS REST FeatureServer
layer: schema from layer metadata, partitions by `resultOffset`, page size
capped to the server's own `maxRecordCount`.
Code: `src/layers/bronze/nsw_spatial/property_raw.py`.
Used by: [nsw_spatial](data-sources.md#nsw_spatial). Evidence: `prd`.

### bronze_rest_api_materialized_view_python
A Materialized View that re-fetches a REST API in full on each run through a
small source-scoped helper in `src/common/` (driver-side, `requests` with an
explicit User-Agent). Pick it when the source has no pagination or incremental
cursor. Code: `src/layers/bronze/ungm/`, `src/layers/bronze/airroi/`,
`src/common/ungm.py`, `src/common/airroi.py`.
Used by: [ungm](data-sources.md#ungm), [airroi](data-sources.md#airroi) (paid
API). Evidence: `prd`.

### bronze_file_materialized_view_python
A Materialized View over a static public CSV or text dump fetched by a helper in
`src/common/`, with a licence note as a table comment. Code:
`src/layers/bronze/iso/`, `src/layers/bronze/geonames/`,
`src/common/iso3166.py`, `src/common/geonames.py`.
Used by: [iso](data-sources.md#iso), [geonames](data-sources.md#geonames),
[wikipedia](data-sources.md#wikipedia) (an HTML table parsed by a helper).
Evidence: `prd`.

## Publish modelling (Bronze Publish)

### bronze_volume_csv_materialized_view_python
A CSV committed in the repo (`data/<source>/`), copied into a Unity Catalog
volume by the run job's first task, and read by a Materialized View with every
column as text. The repo is the master; the volume is overwritten on every run.
Code: `src/common/copy_repo_files.py`, `src/layers/bronze/portfolio/`.
Used by: [portfolio](data-sources.md#portfolio). Evidence: `dev`.

### bronze_volume_append_autoloader_python
Append-only, replayable raw. The run job's first task calls the source and
writes each fetch as a dated JSON Lines file into the source's volume, never
overwriting one; `ingested_timestamp` is that fetch time, written into every row,
so a replay keeps it. Auto Loader appends every new file into a streaming table
with an explicit all-text schema, warn expectations and the file path. A full
refresh of raw rebuilds it from the files without calling the source. The SCD2
snapshot is the latest file per group (`max(ingested_timestamp)`). Bronze
verification compares that latest file, not the whole table
(`compare_latest_file_per`). Code: `src/common/fetch_sec.py`,
`src/layers/bronze/sec/`. Used by: [sec](data-sources.md#sec), [yahoo](data-sources.md#yahoo), [rba](data-sources.md#rba), [fred](data-sources.md#fred)
(Bronze Publish by streaming Auto CDC, since each file holds only part of the
data; `fetch_state` tracks progress per symbol). Evidence: `dev`.

### bronze_publish_scd2_autocdc_snapshot_python
`create_auto_cdc_from_snapshot_flow` against a `_raw` source that is the full
current state per run (an upserted table or a Materialized View). Platform
timestamps are excluded from history tracking, but are still rewritten in place
on every current row each run (openspec `correct-platform-timestamps`), so it is
being replaced by `bronze_publish_scd2_autocdc_full_load_python` source by
source. Reference only: code in the patterns bundle,
`references/patterns/src/bronze_publish/bronze_publish_scd2_autocdc_snapshot_python.py`
(table `pattern_bronze_publish.bronze_publish_scd2_autocdc_snapshot_python`, never run).
Findings from Neon, kept in that file: streaming `create_auto_cdc_flow` against an
upserted source fails with `DELTA_SOURCE_TABLE_IGNORE_CHANGES`; `skipChangeCommits`
is not a fix, it silently drops updated rows; changing the `source` of a flow that
has already run can insert duplicate no-op versions (a full refresh fixes it and
discards history).
Evidence: `dev` (Neon until 2026-11; its code is backed up in `references/backups/neon/`).

### bronze_publish_scd2_autocdc_full_load_python
The bronze full pattern: `_raw` is a full load, so its `ingested_timestamp`
changes on every row at every load and is never part of the snapshot. Standard
`create_auto_cdc_from_snapshot_flow` from a temporary view that drops that
column; Auto CDC versions each snapshot with the pipeline update's time, written
as `__START_AT` on inserted versions and `__END_AT` on closed ones; unchanged
rows are not written; the SCD2 table has no platform timestamp columns. Change
data feed on, for Silver Landing. Not possible: streaming Auto CDC (a
materialized view cannot be streamed) and a function source carrying raw's
exact fetch time (it cannot read a dataset of its own pipeline). Code:
`src/layers/bronze/acnc_publish/charity_register_scd2.py`,
`src/layers/bronze/{ungm,iso,geonames,nsw_spatial,wikipedia,portfolio,sec}_publish/`.
Used by: [acnc](data-sources.md#acnc), [ungm](data-sources.md#ungm),
[iso](data-sources.md#iso), [geonames](data-sources.md#geonames),
[nsw_spatial](data-sources.md#nsw_spatial), [wikipedia](data-sources.md#wikipedia),
[portfolio](data-sources.md#portfolio), [sec](data-sources.md#sec) and [abs](data-sources.md#abs) (snapshot from
the latest file of an append-only raw table). Evidence: `prd` (acnc), `dev`.

### bronze_publish_scd1_autocdc_snapshot_python
The same snapshot flow, keeping only the latest version per key. Used where a
source also needs a "latest value" table. Reference only: code in the patterns
bundle, `references/patterns/src/bronze_publish/bronze_publish_scd1_autocdc_snapshot_python.py`
(table `pattern_bronze_publish.bronze_publish_scd1_autocdc_snapshot_python`).
Evidence: `prd` (earlier use), `dev` (Neon's `orders_scd1` and `order_items_scd1` were the
same flow until 2026-11; backup in `references/backups/neon/`).

### bronze_publish_scd1_autocdc_stream_python
Streaming `create_auto_cdc_flow`. Valid only against an append-only source:
against an upserted source it fails with `DELTA_SOURCE_TABLE_IGNORE_CHANGES`.
Code: `src/layers/bronze/yahoo_publish/`.
Used by: [yahoo](data-sources.md#yahoo),
[rba](data-sources.md#rba), [fred](data-sources.md#fred) (SCD1 prices, events, options, observations; `calendar_scd2` is the same flow as SCD2, its
platform columns left out of the target). Evidence: `dev`.

### bronze_publish_scd1_autocdc_stream_sql
The same streaming pattern in SQL (`AUTO CDC INTO`), same append-only
restriction. Reference only: code in the patterns bundle,
`references/patterns/src/bronze_publish/bronze_publish_scd1_autocdc_stream_sql.sql`.
Evidence: `dev`.

### bronze_publish_scd1_materialized_view_sql
A plain passthrough Materialized View: an upserted `_raw` table already is the
latest value per key. Reference only: code in the patterns bundle,
`references/patterns/src/bronze_publish/bronze_publish_scd1_materialized_view_sql.sql`.
Evidence: `dev`.

### bronze_publish_scd2_merge_sql
A hand-rolled two-phase `MERGE` (expire the old version, insert the new one) run
as a job, because SQL has no snapshot Auto CDC and `MERGE` is invalid inside a
pipeline. Reference only: code in the patterns bundle,
`references/patterns/src/bronze_publish/bronze_publish_scd2_merge_sql.py` (job
`bronze--pattern--publish--scd2--merge--sql--<target>`). Evidence: `dev`.

### bronze_publish_scd2_autocdc_backfill_snapshot_sql
Migrates a legacy SCD2 dimension (`start_date`/`end_date`) with its history into a
pipeline-owned SCD2 table without a stage table, then keeps it current from a
materialized view with no change timestamp. One SQL snapshot flow `WITH VERSION`: the
versions are first every distinct legacy date (the snapshot is the legacy rows valid on
that date, so the dates land exactly in `__START_AT`/`__END_AT`), then each refresh of
the view (`information_schema.tables.last_altered`). The history is read once: versions
only move forward. One flow because a snapshot target takes no other flow
(`MULTI_QUERY_SNAPSHOT_TARGET_NOT_SUPPORTED`). The first update costs one full
comparison per distinct legacy date (about 20 s each on Free Edition). One notebook does
every step: `references/patterns/src/bronze_publish/bronze_publish_scd2_autocdc_backfill_snapshot_sql.py`
(tables `asset_dim_legacy`, `asset_source_base`, `asset_source`, `asset_dim_migrated`;
guide in `references/patterns/README.md`). Used by: none (engagement reference).
Evidence: `dev` (probes P2, P2c and notebook runs, `references/poc/scd2-history-migration/`).

### bronze_publish_scd2_autocdc_backfill_stream_sql
The same migration when the live source is an append-only table without a timestamp: a
once-only Auto CDC flow (`AUTO CDC ONCE`) replays the legacy versions as change events
(`start_date`, plus a delete event at the `end_date` of a retired asset) from a streaming
view over the legacy table, and a streaming Auto CDC flow reads the source's change data
feed, sequenced by `_commit_timestamp`. `ONCE` still needs a streaming source. One
notebook does every step:
`references/patterns/src/bronze_publish/bronze_publish_scd2_autocdc_backfill_stream_sql.py`
(tables `asset_dim_legacy`, `asset_source`, `asset_dim_migrated`). Used by: none
(engagement reference). Evidence: `dev` (probes P1, P3 and notebook runs).

### bronze_publish_scd2_autocdc_backfill_snapshot_sid_sql
The snapshot migration for a legacy table with a surrogate key per version (`asset_sid`,
BIGINT). Both sides hash the row's own values (`row_hash`, SHA-256 text; an empty value
hashes as `<null>`). The history keeps its keys; a live row reuses the key of the newest
legacy row with the same hash when that row is still open, otherwise its key is
`xxhash64(row_hash)`. An unchanged row keeps the open legacy key, so it opens no version.
Accepted risk: a row that changes back to earlier values gets that earlier key again (one
key, two versions); the pipeline cannot read its own target to tell (probe P4). Notebook:
`references/patterns/src/bronze_publish/bronze_publish_scd2_autocdc_backfill_snapshot_sid_sql.py`.
Used by: none (engagement reference). Evidence: `dev` (probe P4 and notebook run).

### bronze_publish_scd2_autocdc_backfill_snapshot_sid_unique_sql
The same pipeline plus the view `asset_dim_unique`, one key per version: the stored
(legacy) key up to the cut-over (the last legacy date), `xxhash64(row_hash, __START_AT)`
after it. Consumers read the view. Notebook:
`references/patterns/src/bronze_publish/bronze_publish_scd2_autocdc_backfill_snapshot_sid_unique_sql.py`.
Used by: none (engagement reference). Evidence: `dev` (probe P4 and notebook run).

### bronze_publish_fact_snapshot_autocdc_backfill_stream_sql
Migrates a monthly fact snapshot (one row per key per month end) from notebooks into a
pipeline-owned streaming table: a once-only Auto CDC SCD1 flow streams the backfill table
(the client's copy of the legacy table), and a live Auto CDC SCD1 flow reads the source's
change data feed through a temporary view that stamps `last_day(current_date())`, keyed
`(snapshot_date, order_id)`, so every load replaces the current month and earlier months
stay. The live source must be rewritten in full on every load with its change data feed on
(or be a materialized view with the change feed settings, owned by another pipeline and
refreshed in full at month start, Beta). `pipelines.reset.allowed = false`: a full refresh
leaves the table as it is. Notebook:
`references/patterns/src/bronze_publish/bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`
(tables `sales_order_backfill`, `sales_order_source`, `sales_order_snapshot`); skill
`references/skills/fact-snapshot-autocdc-backfill-stream-sql/`. Used by: none (engagement
reference). Evidence: `dev` (probes P1 to P6, source matrix, notebook runs, skill check,
`references/poc/migrate-fact-snapshot/`).

## Data quality

### bronze_quarantine_null_key_python
Two datasets read the same `_raw` table with complementary `expect_or_drop`
conditions: rows with a NULL SCD key go to a public `_quarantine` table, the rest
to a private view that feeds the SCD flow. Code:
`src/layers/bronze/acnc/charity_register_quarantine.py`,
`src/layers/bronze/acnc_publish/charity_register_valid.py`.
Used by: [acnc](data-sources.md#acnc). Evidence: `prd`.

### bronze_quarantine_duplicate_key_python
The same split, driven by a `row_number()` window over the SCD key: rank 1 feeds
the SCD flow, rank above 1 goes to quarantine. Code:
`src/layers/bronze/iso/subdivision_codes_quarantine.py`,
`src/layers/bronze/iso_publish/subdivision_codes_deduped.py`.
Used by: [iso](data-sources.md#iso). Evidence: `prd`.

## Silver

### silver_landing_materialized_view_python
One Materialized View per Bronze Publish table, applying the shared mechanical
conventions of Silver Landing. Code: `src/layers/silver/landing/`,
`src/common/silver_landing.py`. Contract: [silver.md](../medallion/silver.md).
Used by: no source since airroi moved to `silver_landing_change_feed_python`; candidate for the patterns bundle.

### silver_landing_change_feed_python
A streaming table that reads only the rows changed in its Bronze Publish SCD2
table (`readChangeFeed`) and applies them by version key with
`create_auto_cdc_flow`, so `transformed_timestamp` is stamped only on changed
rows, and sets `ingested_timestamp` to the version's `__START_AT`. Code:
`src/layers/silver/landing/{acnc,ungm,iso,geonames,nsw_spatial,airroi,wikipedia,portfolio,sec,yahoo,rba,fred}/`,
shared helper `land_changes` in `src/common/silver_landing.py`. Used by: acnc,
ungm, iso, geonames, nsw_spatial, airroi, wikipedia, portfolio, sec, yahoo, rba, fred. Evidence: `prd`
(acnc), `dev`.

### silver_normalised_spec_driven_python
Shared builders driven by a per-source YAML spec validated against a JSON
schema; extracted entities, bridges, quarantine and value lineage are generated,
not hand-written. Code: `src/layers/silver/normalised/`,
`src/common/normalised_spec.py`. Contract:
[normalised-spec](../normalised-spec/README.md).
Used by: [acnc](data-sources.md#acnc) (`prd`). airroi used it until 2026-11
(backup: `references/backups/airroi-normalised/`). Tables are built by `silver_rebuild_keep_timestamps_python`; the
pipeline entry point was retired.

### silver_rebuild_keep_timestamps_python
A job task that rebuilds every table of a normalised spec in full and compares
each row with the previous table (every column but `transformed_timestamp`):
unchanged rows keep their stamp, new or changed rows get `current_timestamp()`,
rows that are gone are removed. Code: `src/common/keep_timestamps.py`,
`src/layers/silver/normalised/rebuild.py`. Used by:
[acnc](data-sources.md#acnc). Evidence: `dev`.

### silver_domain_materialized_view_sql
One serverless pipeline of materialized views that reads `silver_landing` by
qualified name and joins several sources into typed domain entities. A full
recompute each run (the inputs are small), so entity ids are hashes of the
business key (`sha2` of the joined key parts) and rows carry `ingested_timestamp`
only. Point in time history (`company_fundamentals`) is a `valid_from_date` and a
`lead` over each company's rows. Code: `src/layers/silver/domain/investments/`,
shared SQL snippets in `src/common/investments.py`. Used by: investments
(`silver_domain_investments`). Evidence: `dev`.

## Gold

### gold_materialized_view_sql
One serverless pipeline of materialized views that reads `silver_domain_*` tables by qualified name
and turns them into figures and decisions for a reader: a daily valuation of an index, and a long
signals table (one row per day, monitor, lens and signal) that every monitoring story adds rows to.
Thresholds are constants in `src/common/market_climate.py`; the queries are plain strings in
`src/common/market_climate_sql.py` and `market_climate_signals_sql.py`, so a probe can run the
exact text. Each view declares its full schema with a description per column (a view must list
every column to describe any), the types taken from the query. Gold runs inside the silver domain's
run job, after silver. Code: `src/layers/gold/analytics_gateway/`. Used by: investments
(`gold_analytics_gateway`). Evidence: `dev`.

## Operations

### bronze_silver_pipeline_per_layer
One bronze pipeline and one silver pipeline per source, building the publish and
landing tables by qualified name, instead of one pipeline per pattern. Used by
acnc, ungm, iso, geonames, nsw_spatial, airroi, wikipedia, portfolio, sec, yahoo, rba, fred.
Evidence: `prd`.

### cicd_run_unit
A bundle job named `run_<unit>` chains everything a source produces; after a
`tst`/`prd` deploy CI runs only the units a change affects
(`cicd/affected_units.py`). Tag `ci_auto_run: "false"` keeps a unit out of CI.
Code: `resources/jobs/run_*.job.yml`, `cicd/affected_units.py`. Evidence: `prd`.

### ops_verification_job
A Databricks notebook that checks a deployed feature against real data
(connection liveness, row-count parity, referential integrity), chained into a
job per pattern. Code: `verification/`. Distinct from `tests/` (pytest) and from
`bundle validate`. Evidence: `dev` and `prd`.
