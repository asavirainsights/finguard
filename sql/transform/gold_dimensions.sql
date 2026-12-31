-- Dimensions touched by the rows in `target`. Attributes use min() over all known values, so the
-- result does not depend on the order in which batches arrive.
CREATE OR REPLACE TEMP TABLE seen_customer AS
  SELECT domain, customer_id, min(nullif(customer_age, 'U')) AS age, min(nullif(customer_gender, 'U')) AS gender
  FROM target WHERE domain <> 'finbank' OR customer_id NOT IN (SELECT customer_id FROM dim_customer WHERE domain = 'finbank')
  GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE merged_customer AS
  SELECT s.domain, s.customer_id, least(s.age, d.age_band) AS age, least(s.gender, d.gender) AS gender
  FROM seen_customer s LEFT JOIN dim_customer d USING (domain, customer_id);
DELETE FROM dim_customer WHERE domain <> 'finbank' AND customer_id IN (SELECT customer_id FROM merged_customer);
INSERT INTO dim_customer
  SELECT skey(customer_id || '|1900-01-01'), customer_id, domain, NULL, age, gender, NULL,
         TIMESTAMP '1900-01-01', TIMESTAMP '9999-12-31', true FROM merged_customer;

CREATE OR REPLACE TEMP TABLE merged_merchant AS
  SELECT t.domain, coalesce(t.merchant_id, 'UNKNOWN') AS merchant_id, least(min(t.merchant_category), min(d.category)) AS category
  FROM target t LEFT JOIN dim_merchant d ON d.domain = t.domain AND d.merchant_id = coalesce(t.merchant_id, 'UNKNOWN')
  GROUP BY ALL;
DELETE FROM dim_merchant USING merged_merchant m WHERE dim_merchant.domain = m.domain AND dim_merchant.merchant_id = m.merchant_id;
INSERT INTO dim_merchant
  SELECT skey(domain || '|' || merchant_id), merchant_id, domain, category,
         CASE WHEN category IN ('transfer', 'account_transfer') THEN 'account'
              WHEN category = 'banking' THEN 'bank' WHEN category = 'bills' THEN 'biller' ELSE 'merchant' END
  FROM merged_merchant;

INSERT INTO dim_payment_method
  SELECT DISTINCT skey(concat_ws('|', transaction_type, coalesce(channel, 'UNKNOWN'), coalesce(device_type, 'unknown'))),
         transaction_type, coalesce(channel, 'UNKNOWN'), coalesce(device_type, 'unknown')
  FROM target
  WHERE skey(concat_ws('|', transaction_type, coalesce(channel, 'UNKNOWN'), coalesce(device_type, 'unknown')))
        NOT IN (SELECT payment_method_key FROM dim_payment_method);
