-- Loads the output of `python -m finguard export`. Never executed on Snowflake.
-- Upload first (SnowSQL):  PUT file://data/export/fact_transactions/*.parquet @gold_stage/fact_transactions/;
-- The other tables follow the same COPY pattern.
CREATE FILE FORMAT IF NOT EXISTS parquet_format TYPE = PARQUET;
CREATE STAGE IF NOT EXISTS gold_stage FILE_FORMAT = parquet_format;
CREATE OR REPLACE TEMPORARY TABLE staged_transactions LIKE fact_transactions;
COPY INTO staged_transactions FROM @gold_stage/fact_transactions/ MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE;
-- MERGE keeps the load idempotent: repeating it updates rows instead of adding copies.
MERGE INTO fact_transactions AS t USING staged_transactions AS s ON t.transaction_key = s.transaction_key
WHEN MATCHED THEN UPDATE SET t.amount = s.amount, t.status = s.status, t.is_fraud_label = s.is_fraud_label, t.batch_id = s.batch_id
WHEN NOT MATCHED THEN INSERT
  (transaction_key, transaction_id, customer_key, merchant_key, time_key, location_key, payment_method_key, domain, source_system,
   event_ts, amount, currency, status, balance_before, balance_after, device_id, is_fraud_label, drop_date, batch_id)
VALUES
  (s.transaction_key, s.transaction_id, s.customer_key, s.merchant_key, s.time_key, s.location_key, s.payment_method_key, s.domain,
   s.source_system, s.event_ts, s.amount, s.currency, s.status, s.balance_before, s.balance_after, s.device_id, s.is_fraud_label,
   s.drop_date, s.batch_id);
