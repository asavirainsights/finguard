-- PaySim -> canonical text columns. One step is one hour; the calendar date is assigned by configuration.
-- Merchants are the destination accounts. PaySim has no location, device or merchant category.
SELECT 'PS' || lpad(record_id, 9, '0') AS transaction_id, 'paysim' AS source_system, 'paysim' AS domain,
       'PS-' || nameOrig AS customer_id, 'PS-' || nameDest AS merchant_id,
       CASE WHEN nameDest LIKE 'M%' THEN 'merchant_payment' ELSE 'account_transfer' END AS merchant_category,
       type AS raw_type, amount AS raw_amount, 'XXX' AS currency,
       TIMESTAMP '{paysim_start}' + to_hours(try_cast(step AS INTEGER) - 1) AS event_ts, 'hour' AS time_precision,
       'MOBILE_APP' AS channel, 'APPROVED' AS raw_status, oldbalanceOrg AS raw_before, newbalanceOrig AS raw_after,
       NULL::VARCHAR AS raw_city, NULL::VARCHAR AS country, NULL::VARCHAR AS device_id, NULL::VARCHAR AS device_type,
       CASE isFraud WHEN '1' THEN true WHEN '0' THEN false END AS is_fraud,
       NULL::VARCHAR AS customer_age, NULL::VARCHAR AS customer_gender,
       _batch_id, _row_number, _record_hash
FROM bronze_batch
