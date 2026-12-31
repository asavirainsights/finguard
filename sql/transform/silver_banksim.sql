-- BankSim -> canonical text columns. One step is one day, so the hour of day is unknown.
SELECT 'BS' || lpad(record_id, 9, '0') AS transaction_id, 'banksim' AS source_system, 'banksim' AS domain,
       'BS-' || replace(customer, '''', '') AS customer_id, 'BS-' || replace(merchant, '''', '') AS merchant_id,
       replace(replace(category, '''', ''), 'es_', '') AS merchant_category,
       'PURCHASE' AS raw_type, amount AS raw_amount, 'EUR' AS currency,
       TIMESTAMP '{calendar_start}' + to_days(try_cast(step AS INTEGER)) AS event_ts, 'day' AS time_precision,
       'POS' AS channel, 'APPROVED' AS raw_status, NULL::VARCHAR AS raw_before, NULL::VARCHAR AS raw_after,
       NULL::VARCHAR AS raw_city, NULL::VARCHAR AS country, NULL::VARCHAR AS device_id, NULL::VARCHAR AS device_type,
       CASE fraud WHEN '1' THEN true WHEN '0' THEN false END AS is_fraud,
       replace(age, '''', '') AS customer_age, replace(gender, '''', '') AS customer_gender,
       _batch_id, _row_number, _record_hash
FROM bronze_batch
