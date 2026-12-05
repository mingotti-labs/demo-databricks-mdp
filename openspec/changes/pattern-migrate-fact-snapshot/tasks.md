## 1. Probes

- [x] 1.1 Re-read the table quota (`databricks resource-quotas get-quota metastore ... table-quota`);
      stop line 488, agree a clean-up with the user before running if a run would pass it
- [x] 1.2 P1 and P2: two SCD1 Auto CDC flows (one `ONCE`) into one target; the once-only flow
      is idle in the second update; record the result
- [x] 1.3 P3: a removed order arrives as a delete event and the sequence of design D3
      applies it before an insert of the same key; record the result (fallback: no deletes)
- [x] 1.4 P4: same-month reload changes, adds and removes rows, earlier months unchanged
- [x] 1.5 P5: `current_date()` per update, a new month adds a full snapshot, a full refresh with
      `pipelines.reset.allowed = false` leaves the table as it is (not refused; no reset, backfill idle)
- [x] 1.6 Source matrix (design D6): one small source per row S1, S2, S3, S5, S6 (the backfill
      end with `CREATE OR REPLACE TABLE ... AS SELECT`), in batches (re-read the quota before
      each, drop each batch with approval); run backfill and live against each and fill
      the cells; mark S4, S7 to S10 "not tested, out of scope"
- [x] 1.7 Fill the two-flow table of design D6 (target and flow kinds against "once plus live
      into one target") from P1 to P5 and the earlier SCD2 probes
- [x] 1.8 P6, only if a probed source needs it (design D8)
- [x] 1.9 Save scripts, data and results in `references/poc/migrate-fact-snapshot/` and add the
      rows to `references/docs/registers/probes.md`; drop probe tables and twins with approval;
      update design D6 with what was proven and stop to agree with the user if a fallback applies

## 2. Notebook (`bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`)

- [x] 2.1 Widgets, helpers, steps 10 to 25 (tables, seed, change feed on); run the cells
- [x] 2.2 Steps 30 to 50: write the pipeline file (target, `backfill_history`, `sales_order_live`,
      `live_month`) and show the SQL
- [x] 2.3 Step 55: create the pipeline (an earlier one is removed with its target) and run it; first update checked by hand
- [x] 2.4 Steps 60 and 70: same-month reload and a later-month reload, run again
- [x] 2.5 Step 80 checks and step 90 teardown
- [x] 2.6 Run top to bottom in dev, then once more (the earlier pipeline removed and recreated); save the output in
      `references/poc/migrate-fact-snapshot/`; run step 90 with approval

## 3. Skill

- [ ] 3.1 `references/skills/fact-snapshot-autocdc-backfill-stream-sql/` in the
      format of the SCD2 skills, with step 1 the source check of design D7 and the matrix
- [ ] 3.2 Run the skill against an S3 source with change data feed on (no action) and a source whose row needs an action (action reported, no file written); its file for that source runs in a scratch pipeline and passes the notebook's
      checks

## 4. Docs

- [ ] 4.1 `references/patterns/README.md`: section for the notebook (steps, slots, removal)
      and the source matrix with its evidence
- [ ] 4.2 `references/docs/registers/design-patterns.md` entry and the `tag_patterns` mapping
      for `sales_order_snapshot`

## 5. Verify

- [ ] 5.1 `openspec validate pattern-migrate-fact-snapshot --strict`; patterns bundle
      `databricks bundle validate`; quota re-read shows the slots back
