-- Point-in-time features. Every window ends one microsecond before the current event, so a row
-- never sees itself, simultaneous events, or the future. Labels are never used as features.
INSERT INTO transaction_features
WITH customer_history AS (
  SELECT s.transaction_id, s.domain, s.customer_id, s.merchant_id, s.merchant_category, s.device_id, s.city, s.event_ts,
         s.amount::DOUBLE AS amount, (s.status = 'DECLINED')::INT AS declined, l.latitude, l.longitude
  FROM history s LEFT JOIN dim_location l ON l.city = s.city
  WHERE (s.domain, s.customer_id) IN (SELECT DISTINCT domain, customer_id FROM target)
), customer_windows AS (
  SELECT transaction_id,
    count(*) OVER past AS cust_tx_count, avg(amount) OVER past AS cust_mean, stddev_samp(amount) OVER past AS cust_std,
    max(event_ts) OVER past AS last_ts,
    count(*) OVER h1 AS tx_1h, count(*) OVER h24 AS tx_24h, count(*) OVER d7 AS tx_7d,
    coalesce(sum(amount) OVER h24, 0) AS amount_24h, coalesce(sum(amount) OVER d7, 0) AS amount_7d,
    coalesce(sum(declined) OVER h1, 0) AS declined_1h, coalesce(sum(declined) OVER h24, 0) AS declined_24h,
    count(*) OVER (PARTITION BY domain, customer_id, device_id ORDER BY event_ts
                   RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING) AS device_seen,
    count(*) OVER (PARTITION BY domain, customer_id, merchant_id ORDER BY event_ts
                   RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING) AS merchant_seen,
    count(*) OVER (PARTITION BY domain, customer_id, merchant_category ORDER BY event_ts
                   RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING) AS category_seen,
    count(*) OVER (PARTITION BY domain, customer_id, city ORDER BY event_ts
                   RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING) AS city_seen,
    latitude, longitude,
    lag(latitude) OVER seq AS prev_lat, lag(longitude) OVER seq AS prev_lon, lag(event_ts) OVER seq AS prev_ts
  FROM customer_history
  WINDOW past AS (PARTITION BY domain, customer_id ORDER BY event_ts RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         h1  AS (PARTITION BY domain, customer_id ORDER BY event_ts RANGE BETWEEN INTERVAL 1 HOUR PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         h24 AS (PARTITION BY domain, customer_id ORDER BY event_ts RANGE BETWEEN INTERVAL 24 HOUR PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         d7  AS (PARTITION BY domain, customer_id ORDER BY event_ts RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         seq AS (PARTITION BY domain, customer_id ORDER BY event_ts, transaction_id)
), merchant_windows AS (
  SELECT transaction_id, count(*) OVER past AS merchant_tx_count, avg(amount::DOUBLE) OVER past AS merchant_mean,
         min(event_ts) OVER past AS merchant_first,
         count(*) OVER h24 AS merchant_tx_24h, count(*) OVER d7 AS merchant_tx_7d
  FROM history
  WHERE (domain, merchant_id) IN (SELECT DISTINCT domain, merchant_id FROM target)
  WINDOW past AS (PARTITION BY domain, merchant_id ORDER BY event_ts RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         h24 AS (PARTITION BY domain, merchant_id ORDER BY event_ts RANGE BETWEEN INTERVAL 24 HOUR PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING),
         d7  AS (PARTITION BY domain, merchant_id ORDER BY event_ts RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING)
)
SELECT skey(t.transaction_id), t.domain, t.event_ts,
  t.amount, ln(t.amount::DOUBLE + 1), (t.amount % 10 = 0)::INT,
  least(1000, t.amount::DOUBLE / nullif(t.balance_before::DOUBLE, 0)), t.balance_before,
  CASE WHEN t.time_precision <> 'day' THEN hour(t.event_ts) END, dayofweek(t.event_ts),
  CASE WHEN t.time_precision <> 'day' THEN (hour(t.event_ts) < 6)::INT END,
  (t.transaction_type = 'TRANSFER')::INT, (t.transaction_type = 'WITHDRAWAL')::INT, (t.channel = 'ONLINE')::INT,
  (t.channel = 'MOBILE_APP')::INT, (t.status = 'DECLINED')::INT,
  w.cust_tx_count, w.tx_1h, w.tx_24h, w.tx_7d, w.amount_24h, w.amount_7d, w.declined_1h, w.declined_24h,
  least(1000, t.amount::DOUBLE / nullif(w.cust_mean, 0)),
  CASE WHEN w.cust_tx_count >= 3 THEN greatest(-50, least(50, (t.amount::DOUBLE - w.cust_mean) / nullif(w.cust_std, 0))) END,
  epoch(t.event_ts - w.last_ts) / 3600.0,
  CASE WHEN t.device_id IS NOT NULL AND w.cust_tx_count > 0 THEN (w.device_seen = 0)::INT END,
  CASE WHEN w.cust_tx_count > 0 THEN (w.merchant_seen = 0)::INT END,
  CASE WHEN w.cust_tx_count > 0 THEN (w.category_seen = 0)::INT END,
  CASE WHEN t.city IS NOT NULL AND w.cust_tx_count > 0 THEN (w.city_seen = 0)::INT END,
  haversine_km(h.latitude, h.longitude, w.latitude, w.longitude),
  haversine_km(w.prev_lat, w.prev_lon, w.latitude, w.longitude),
  least(20000, haversine_km(w.prev_lat, w.prev_lon, w.latitude, w.longitude) / greatest(epoch(t.event_ts - w.prev_ts) / 3600.0, 0.05)),
  m.merchant_tx_count, m.merchant_tx_24h, m.merchant_tx_7d,
  least(1000, t.amount::DOUBLE / nullif(m.merchant_mean, 0)), epoch(t.event_ts - m.merchant_first) / 86400.0,
  (t.domain = 'paysim')::INT, (t.domain = 'banksim')::INT
FROM target t
JOIN customer_windows w USING (transaction_id)
LEFT JOIN merchant_windows m USING (transaction_id)
LEFT JOIN dim_customer c ON c.domain = t.domain AND c.customer_id = t.customer_id
                        AND t.event_ts >= c.valid_from AND t.event_ts < c.valid_to
LEFT JOIN dim_location h ON h.city = c.home_city
ORDER BY t.event_ts;
