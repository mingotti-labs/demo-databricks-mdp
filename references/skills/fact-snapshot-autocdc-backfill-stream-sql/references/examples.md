# Examples

## Sample prompts

- "Migrate the monthly sales order snapshot: backfill `main.dw.sales_order_backfill`
  (`snapshot_date`), live source `main.dw.sales_order_source`, key `order_id`, columns
  `customer_id, order_amount, order_date, order_status`, target `sales_order_snapshot`."
- "Fact snapshot pattern for `fin.dw.balance_backfill` (month end `as_of_month`), live
  `fin.raw.balance_current`, key `account_id, currency`, columns `balance_amount`."

## Filled inputs for the first prompt

`{{target}}` = `sales_order_snapshot`, `{{backfill_table}}` = `main.dw.sales_order_backfill`,
`{{source_table}}` = `main.dw.sales_order_source`, `{{snapshot_col}}` = `snapshot_date`,
`{{keys}}` = `order_id`, `{{columns}}` = `customer_id, order_amount, order_date, order_status`.

## Source check results and what to tell the user

- Backfill S3 (made once by `CREATE OR REPLACE TABLE ... AS SELECT`), live S3 with change data
  feed on: no action; write the file.
- Live S2 (`MERGE` in the history), change data feed off: "Turn the change data feed on and
  change the load to `INSERT OVERWRITE` of all rows; without the feed the stream fails at the
  first merge, and with a merge a new month gets only the changed rows." Write nothing yet.
- Live S6 (materialized view) without row tracking: "Add the two table properties, refresh the
  view in full at the start of each month, run this pipeline on PREVIEW; the view must belong to
  another pipeline." Write nothing yet.
