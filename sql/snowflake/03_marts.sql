-- Daily mart in Snowflake SQL. Tests translate it to DuckDB, run it and compare it with the local mart.
-- Never executed on Snowflake.
CREATE OR REPLACE TABLE mart_daily AS
SELECT CAST(f.event_ts AS DATE) AS date, f.source_system, COALESCE(s.data_split, 'unscored') AS data_split,
       COUNT(*) AS transactions, SUM(f.amount) AS amount,
       COUNT_IF(f.is_fraud_label) AS labelled_fraud,
       SUM(IFF(f.is_fraud_label, f.amount, 0)) AS labelled_fraud_amount,
       COUNT_IF(s.risk_category = 'High') AS alerts,
       COUNT_IF(s.risk_category = 'High' AND f.is_fraud_label) AS true_alerts
FROM fact_transactions AS f
LEFT JOIN transaction_scores AS s ON s.transaction_key = f.transaction_key
GROUP BY 1, 2, 3;
