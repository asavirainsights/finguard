-- Aggregates for the dashboard. An alert is a transaction scored High.
CREATE OR REPLACE TEMP TABLE scored AS
  SELECT f.source_system, coalesce(s.data_split, 'unscored') AS data_split, f.event_ts::DATE AS date, f.amount,
         coalesce(f.is_fraud_label, false) AS fraud, coalesce(s.risk_category = 'High', false) AS alert,
         f.merchant_key, f.location_key, f.payment_method_key, s.risk_score, s.risk_category
  FROM fact_transactions f LEFT JOIN transaction_scores s USING (transaction_key);
DELETE FROM mart_daily;
INSERT INTO mart_daily SELECT date, source_system, data_split, count(*), sum(amount), count_if(fraud),
  coalesce(sum(amount) FILTER (fraud), 0), count_if(alert), count_if(alert AND fraud) FROM scored GROUP BY ALL;
DELETE FROM mart_breakdown;
INSERT INTO mart_breakdown
  SELECT 'transaction_type', p.transaction_type, source_system, data_split, count(*), sum(amount), count_if(fraud), count_if(alert), count_if(alert AND fraud)
  FROM scored JOIN dim_payment_method p USING (payment_method_key) GROUP BY ALL
  UNION ALL
  SELECT 'channel', p.channel, source_system, data_split, count(*), sum(amount), count_if(fraud), count_if(alert), count_if(alert AND fraud)
  FROM scored JOIN dim_payment_method p USING (payment_method_key) GROUP BY ALL
  UNION ALL
  SELECT 'merchant_category', coalesce(m.category, 'unknown'), source_system, data_split, count(*), sum(amount), count_if(fraud), count_if(alert), count_if(alert AND fraud)
  FROM scored JOIN dim_merchant m USING (merchant_key) GROUP BY ALL
  UNION ALL
  SELECT 'location', l.city, source_system, data_split, count(*), sum(amount), count_if(fraud), count_if(alert), count_if(alert AND fraud)
  FROM scored JOIN dim_location l USING (location_key) GROUP BY ALL;
DELETE FROM mart_risk_distribution;
INSERT INTO mart_risk_distribution SELECT source_system, data_split, least(9, risk_score // 10), risk_category, count(*), count_if(fraud)
  FROM scored WHERE risk_score IS NOT NULL GROUP BY ALL;
DELETE FROM fact_customer_risk;
INSERT INTO fact_customer_risk
  -- Heuristic: 70% worst transaction, 30% number of alerts (saturating at three).
  SELECT customer_key, month_start, n, total, declined, alerts, p,
         round(100 * (0.7 * p + 0.3 * least(1, alerts / 3.0)))::INT AS score,
         CASE WHEN alerts > 0 THEN 'High' WHEN medium > 0 THEN 'Medium' ELSE 'Low' END
  FROM (SELECT f.customer_key, date_trunc('month', f.event_ts)::DATE AS month_start, count(*) AS n, sum(f.amount) AS total,
               count_if(f.status = 'DECLINED') AS declined, count_if(s.risk_category = 'High') AS alerts,
               count_if(s.risk_category = 'Medium') AS medium, max(s.fraud_probability) AS p
        FROM fact_transactions f JOIN transaction_scores s USING (transaction_key) GROUP BY ALL);
