## 1. Probes

- [ ] 1.1 Re-read the table quota (`databricks resource-quotas get-quota metastore ... table-quota`);
      stop line 488, agree a clean-up with the user before running if a run would pass it
- [ ] 1.2 P0: a flow streams the change feed of a private materialized view of the same
      pipeline; a new month gives every row; record the result and, if refused, switch D3 to
      the fallback with the user
- [ ] 1.3 P1 and P2: two SCD1 Auto CDC flows (one `ONCE`) into one target; the once-only flow
      is idle in the second update; record the result
- [ ] 1.4 P3: a removed order arrives as a delete event and the sequence of design D3
      applies it before an insert of the same key; record the result (fallback: no deletes)
- [ ] 1.5 P4: same-month reload changes, adds and removes rows, earlier months unchanged
- [ ] 1.6 P5: `current_date()` per update, a new month adds a full snapshot, full refresh is
      refused with `pipelines.reset.allowed = false`
- [ ] 1.7 Source matrix (design D6): one small source per row S1, S2, S3, S5, S6 (the backfill
      end with `CREATE OR REPLACE TABLE ... AS SELECT`), in batches (re-read the quota before
      each, drop each batch with approval); run backfill and live (and live fallback if P0
      failed) against each and fill the cells; mark S4, S7 to S10 "not tested, out of scope"
- [ ] 1.8 Fill the two-flow table of design D6 (target and flow kinds against "once plus live
      into one target") from P1 to P5 and the earlier SCD2 probes
- [ ] 1.9 Save scripts, data and results in `references/poc/migrate-fact-snapshot/` and add the
      rows to `references/docs/registers/probes.md`; drop probe tables and twins with approval;
      update design D6 with what was proven and stop to agree with the user if a fallback applies

## 2. Notebook (`bronze_publish_fact_snapshot_autocdc_backfill_stream_sql.py`)

- [ ] 2.1 Widgets, helpers, steps 10 to 25 (tables, seed, change feed on); run the cells
- [ ] 2.2 Steps 30 to 50: write the pipeline file (target, `backfill_history`, `sales_order_current`,
      `sales_order_live`, `live_month`) and show the SQL
- [ ] 2.3 Step 55: create or reuse the pipeline and run it; first update checked by hand
- [ ] 2.4 Steps 60 and 70: same-month reload and a later-month reload, run again
- [ ] 2.5 Step 80 checks and step 90 teardown
- [ ] 2.6 Run top to bottom in dev, then once more (pipeline reused); save the output in
      `references/poc/migrate-fact-snapshot/`; run step 90 with approval

## 3. Skill

- [ ] 3.1 `references/skills/bronze-publish-fact-snapshot-autocdc-backfill-stream-sql/` in the
      format of the SCD2 skills, with step 1 the source check of design D7 and the matrix
- [ ] 3.2 Run the skill against an S1 source (no action) and an S6 source in the fallback, or another
      source whose row needs an action (action reported, no file written); its file for S1 runs in a scratch pipeline and passes the notebook's
      checks

## 4. Docs

- [ ] 4.1 `references/patterns/README.md`: section for the notebook (steps, slots, removal)
      and the source matrix with its evidence
- [ ] 4.2 `references/docs/registers/design-patterns.md` entry and the `tag_patterns` mapping
      for `sales_order_snapshot`

## 5. Verify

- [ ] 5.1 `openspec validate pattern-migrate-fact-snapshot --strict`; patterns bundle
      `databricks bundle validate`; quota re-read shows the slots back
