-- card_gateway JSON lines -> canonical text columns (epoch milliseconds, ISO 8583 style response codes)
SELECT trim(id) AS transaction_id, 'card_gateway' AS source_system, 'finbank' AS domain,
       nullif(trim(customer), '') AS customer_id, nullif(trim(merchant), '') AS merchant_id,
       nullif(lower(trim(mcc)), '') AS merchant_category, type AS raw_type, amount AS raw_amount, currency,
       make_timestamp(try_cast(ts_ms AS BIGINT) * 1000) AS event_ts, 'second' AS time_precision, entry_mode AS channel,
       CASE response WHEN '00' THEN 'APPROVED' ELSE 'DECLINED' END AS raw_status,
       balance_before AS raw_before, balance_after AS raw_after, city AS raw_city,
       nullif(trim(country), '') AS country, nullif(trim(device), '') AS device_id, nullif(trim(device_type), '') AS device_type,
       try_cast(chargeback AS BOOLEAN) AS is_fraud,
       NULL::VARCHAR AS customer_age, NULL::VARCHAR AS customer_gender,
       _batch_id, _row_number, _record_hash
FROM bronze_batch
