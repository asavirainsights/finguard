INSERT INTO fact_transactions
SELECT skey(t.transaction_id), t.transaction_id, c.customer_key, skey(t.domain || '|' || coalesce(t.merchant_id, 'UNKNOWN')),
       strftime(t.event_ts, '%Y%m%d%H')::INTEGER, coalesce(l.location_key, 0),
       skey(concat_ws('|', t.transaction_type, coalesce(t.channel, 'UNKNOWN'), coalesce(t.device_type, 'unknown'))),
       t.domain, t.source_system, t.event_ts, t.amount, t.currency, t.status, t.balance_before, t.balance_after,
       t.device_id, t.is_fraud, t.drop_date, t._batch_id
FROM target t
JOIN dim_customer c ON c.domain = t.domain AND c.customer_id = t.customer_id
                   AND t.event_ts >= c.valid_from AND t.event_ts < c.valid_to
LEFT JOIN dim_location l ON l.city = t.city
ORDER BY t.event_ts;
