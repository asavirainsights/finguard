-- Star schema. Keys are derived from business keys with MD5, so rebuilding gives the same keys.
-- DuckDB cannot delete and re-insert the same primary key inside one transaction, so uniqueness is
-- enforced by the load logic and verified by reconciliation and tests instead of by constraints.
CREATE OR REPLACE MACRO skey(x) AS ('0x' || substr(md5(x), 1, 15))::BIGINT;
CREATE OR REPLACE MACRO haversine_km(lat1, lon1, lat2, lon2) AS
  2 * 6371 * asin(sqrt(least(1.0, pow(sin(radians(lat2 - lat1) / 2), 2)
    + cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lon2 - lon1) / 2), 2))));

CREATE TABLE IF NOT EXISTS dim_customer(
  customer_key BIGINT, customer_id VARCHAR, domain VARCHAR, segment VARCHAR, age_band VARCHAR, gender VARCHAR,
  home_city VARCHAR, valid_from TIMESTAMP, valid_to TIMESTAMP, is_current BOOLEAN);
CREATE TABLE IF NOT EXISTS dim_merchant(
  merchant_key BIGINT, merchant_id VARCHAR, domain VARCHAR, category VARCHAR, merchant_type VARCHAR);
CREATE TABLE IF NOT EXISTS dim_time(
  time_key INTEGER, date DATE, hour INTEGER, day_of_week INTEGER, day_name VARCHAR, week_start DATE, month_start DATE,
  is_weekend BOOLEAN, is_night BOOLEAN);
CREATE TABLE IF NOT EXISTS dim_location(
  location_key BIGINT, city VARCHAR, country VARCHAR, latitude DOUBLE, longitude DOUBLE);
CREATE TABLE IF NOT EXISTS dim_payment_method(
  payment_method_key BIGINT, transaction_type VARCHAR, channel VARCHAR, device_type VARCHAR);

CREATE TABLE IF NOT EXISTS fact_transactions(
  transaction_key BIGINT, transaction_id VARCHAR, customer_key BIGINT, merchant_key BIGINT, time_key INTEGER,
  location_key BIGINT, payment_method_key BIGINT, domain VARCHAR, source_system VARCHAR, event_ts TIMESTAMP,
  amount DECIMAL(18,2), currency VARCHAR, status VARCHAR, balance_before DECIMAL(18,2), balance_after DECIMAL(18,2),
  device_id VARCHAR, is_fraud_label BOOLEAN, drop_date DATE, batch_id VARCHAR);

CREATE TABLE IF NOT EXISTS transaction_features(
  transaction_key BIGINT, domain VARCHAR, event_ts TIMESTAMP,
  amount FLOAT, log_amount FLOAT, is_round_amount FLOAT, amount_to_balance FLOAT, balance_before FLOAT,
  hour FLOAT, day_of_week FLOAT, is_night FLOAT,
  is_transfer FLOAT, is_withdrawal FLOAT, is_online FLOAT, is_mobile_app FLOAT, is_declined FLOAT,
  cust_tx_count FLOAT, cust_tx_1h FLOAT, cust_tx_24h FLOAT, cust_tx_7d FLOAT, cust_amount_24h FLOAT, cust_amount_7d FLOAT,
  cust_declined_1h FLOAT, cust_declined_24h FLOAT, amount_to_cust_mean FLOAT, amount_zscore FLOAT, hours_since_last FLOAT,
  is_new_device FLOAT, is_new_merchant FLOAT, is_new_category FLOAT, is_new_city FLOAT,
  km_from_home FLOAT, km_from_previous FLOAT, speed_kmh FLOAT,
  merchant_tx_count FLOAT, merchant_tx_24h FLOAT, merchant_tx_7d FLOAT, amount_to_merchant_mean FLOAT, merchant_age_days FLOAT,
  src_paysim FLOAT, src_banksim FLOAT);

CREATE TABLE IF NOT EXISTS transaction_scores(
  transaction_key BIGINT, model_version VARCHAR, data_split VARCHAR, fraud_probability FLOAT, risk_score INTEGER,
  risk_category VARCHAR);
CREATE TABLE IF NOT EXISTS fact_fraud_alerts(
  alert_key BIGINT, transaction_key BIGINT, customer_key BIGINT, merchant_key BIGINT, time_key INTEGER, event_ts TIMESTAMP,
  amount DECIMAL(18,2), fraud_probability FLOAT, risk_score INTEGER, risk_category VARCHAR, reason_1 VARCHAR,
  reason_2 VARCHAR, reason_3 VARCHAR, model_version VARCHAR, data_split VARCHAR);
CREATE TABLE IF NOT EXISTS fact_customer_risk(
  customer_key BIGINT, month_start DATE, transactions INTEGER, total_amount DECIMAL(18,2), declined INTEGER,
  alerts INTEGER, max_probability FLOAT, risk_score INTEGER, risk_category VARCHAR);
CREATE TABLE IF NOT EXISTS mart_daily(
  date DATE, source_system VARCHAR, data_split VARCHAR, transactions BIGINT, amount DECIMAL(38,2), labelled_fraud BIGINT,
  labelled_fraud_amount DECIMAL(38,2), alerts BIGINT, true_alerts BIGINT);
CREATE TABLE IF NOT EXISTS mart_breakdown(
  dimension VARCHAR, member VARCHAR, source_system VARCHAR, data_split VARCHAR, transactions BIGINT, amount DECIMAL(38,2),
  labelled_fraud BIGINT, alerts BIGINT, true_alerts BIGINT);
CREATE TABLE IF NOT EXISTS mart_risk_distribution(
  source_system VARCHAR, data_split VARCHAR, risk_band INTEGER, risk_category VARCHAR, transactions BIGINT, labelled_fraud BIGINT);
