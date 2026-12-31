-- Bank customer master as a type 2 slowly changing dimension, rebuilt from all snapshots.
DELETE FROM dim_customer WHERE domain = 'finbank';
INSERT INTO dim_customer
WITH snapshots AS (
  SELECT DISTINCT customer_id, segment, age_band, home_city, snapshot_date::TIMESTAMP AS snapshot_ts FROM bronze_customers
), changes AS (
  SELECT *, lag(home_city || '|' || segment || '|' || age_band) OVER w AS previous,
         row_number() OVER w AS n FROM snapshots WINDOW w AS (PARTITION BY customer_id ORDER BY snapshot_ts)
), versions AS (
  SELECT *, CASE WHEN n = 1 THEN TIMESTAMP '1900-01-01' ELSE snapshot_ts END AS valid_from
  FROM changes WHERE n = 1 OR previous <> home_city || '|' || segment || '|' || age_band
)
SELECT skey(customer_id || '|' || strftime(valid_from, '%Y-%m-%d')), customer_id, 'finbank', segment, age_band, NULL, home_city, valid_from,
       coalesce(lead(valid_from) OVER (PARTITION BY customer_id ORDER BY valid_from), TIMESTAMP '9999-12-31'),
       lead(valid_from) OVER (PARTITION BY customer_id ORDER BY valid_from) IS NULL
FROM versions;
