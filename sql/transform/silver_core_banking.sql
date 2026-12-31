-- core_banking CSV -> canonical text columns
SELECT trim(txn_ref) AS transaction_id, 'core_banking' AS source_system, 'finbank' AS domain,
       nullif(trim(cust_no), '') AS customer_id, nullif(trim(counterparty), '') AS merchant_id,
       nullif(lower(trim(category)), '') AS merchant_category, txn_type AS raw_type, amt AS raw_amount, ccy AS currency,
       try_strptime(txn_time, '%Y-%m-%d %H:%M:%S') AS event_ts, 'second' AS time_precision, channel,
       status AS raw_status, bal_before AS raw_before, bal_after AS raw_after, city AS raw_city,
       nullif(trim(country), '') AS country, nullif(trim(device_id), '') AS device_id, nullif(trim(device_type), '') AS device_type,
       CASE fraud_flag WHEN 'Y' THEN true WHEN 'N' THEN false END AS is_fraud,
       NULL::VARCHAR AS customer_age, NULL::VARCHAR AS customer_gender,
       _batch_id, _row_number, _record_hash
FROM bronze_batch
