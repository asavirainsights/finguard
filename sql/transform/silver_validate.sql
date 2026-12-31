-- Typing, standardisation and record rules shared by every source.
-- rejection_reason is NULL for accepted records. The first failing rule is reported.
WITH typed AS (
  SELECT *,
         CASE upper(trim(raw_type))
              WHEN 'CASH_OUT' THEN 'WITHDRAWAL' WHEN 'CASH_IN' THEN 'DEPOSIT' WHEN 'PAYMENT' THEN 'PURCHASE'
              WHEN 'DEBIT' THEN 'BILL_PAYMENT' ELSE upper(trim(raw_type)) END AS transaction_type,
         try_cast(replace(trim(raw_amount), ',', '') AS DECIMAL(18,2)) AS amount,
         upper(trim(raw_status)) AS status,
         try_cast(raw_before AS DECIMAL(18,2)) AS balance_before,
         try_cast(raw_after AS DECIMAL(18,2)) AS balance_after,
         nullif(trim(raw_city), '') AS city
  FROM canonical
), ranked AS (
  SELECT *, row_number() OVER (PARTITION BY transaction_id ORDER BY _row_number) AS copy_number FROM typed
)
SELECT *,
       CASE WHEN transaction_id IS NULL OR transaction_id = '' THEN 'MISSING_TRANSACTION_ID'
            WHEN customer_id IS NULL THEN 'MISSING_CUSTOMER'
            WHEN raw_amount IS NULL OR trim(raw_amount) = '' THEN 'MISSING_AMOUNT'
            WHEN amount IS NULL THEN 'INVALID_AMOUNT'
            WHEN amount < 0 THEN 'NEGATIVE_AMOUNT'
            WHEN event_ts IS NULL THEN 'INVALID_TIMESTAMP'
            WHEN event_ts >= TIMESTAMP '{drop_date}' THEN 'FUTURE_TIMESTAMP'
            WHEN transaction_type NOT IN ('PURCHASE','TRANSFER','WITHDRAWAL','DEPOSIT','BILL_PAYMENT') THEN 'UNKNOWN_TYPE'
            WHEN copy_number > 1 THEN 'DUPLICATE_IN_BATCH'
            WHEN transaction_id IN (SELECT transaction_id FROM already_loaded) THEN 'DUPLICATE_OF_EARLIER_BATCH'
       END AS rejection_reason
FROM ranked
