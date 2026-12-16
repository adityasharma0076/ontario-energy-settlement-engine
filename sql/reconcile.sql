-- Independent recomputation from raw validated meter and price values.
-- All amounts are integer Canadian cents; CAST truncates nonnegative magnitudes.
WITH quantities AS (
  SELECT m.site_id, m.delivery_date, m.hour, m.import_kwh, m.export_kwh,
         p.price_cents_mwh*m.import_kwh AS import_n,
         p.price_cents_mwh*m.export_kwh AS export_n,
         c.fee_cents_mwh*m.import_kwh AS fee_n
  FROM meter m
  JOIN price p ON m.delivery_date=p.delivery_date AND m.hour=p.hour
  CROSS JOIN contract c
), amounts AS (
  SELECT site_id, import_kwh, export_kwh,
    (CASE WHEN import_n<0 THEN -1 ELSE 1 END)*CAST((ABS(import_n)+500)/1000 AS BIGINT) AS import_cost_cents,
    (CASE WHEN export_n<0 THEN -1 ELSE 1 END)*CAST((ABS(export_n)+500)/1000 AS BIGINT) AS export_credit_cents,
    (CASE WHEN fee_n<0 THEN -1 ELSE 1 END)*CAST((ABS(fee_n)+500)/1000 AS BIGINT) AS service_fee_cents
  FROM quantities
)
SELECT site_id, COUNT(*) AS intervals,
       SUM(import_kwh) AS import_kwh, SUM(export_kwh) AS export_kwh,
       SUM(import_cost_cents) AS import_cost_cents,
       SUM(export_credit_cents) AS export_credit_cents,
       SUM(service_fee_cents) AS service_fee_cents,
       SUM(import_cost_cents-export_credit_cents+service_fee_cents) AS net_due_cents
FROM amounts GROUP BY site_id ORDER BY site_id;
