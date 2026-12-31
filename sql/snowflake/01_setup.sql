-- FinGuard star schema for Snowflake.
-- Status: parsed and compared with the local schema by tests/test_cloud.py. Never executed on Snowflake.
CREATE DATABASE IF NOT EXISTS FINGUARD;
CREATE SCHEMA IF NOT EXISTS FINGUARD.GOLD;
USE SCHEMA FINGUARD.GOLD;

CREATE TABLE IF NOT EXISTS dim_customer(
  customer_key NUMBER(19,0) NOT NULL, customer_id VARCHAR, domain VARCHAR, segment VARCHAR, age_band VARCHAR, gender VARCHAR,
  home_city VARCHAR, valid_from TIMESTAMP_NTZ, valid_to TIMESTAMP_NTZ, is_current BOOLEAN);
CREATE TABLE IF NOT EXISTS dim_merchant(
  merchant_key NUMBER(19,0) NOT NULL, merchant_id VARCHAR, domain VARCHAR, category VARCHAR, merchant_type VARCHAR);
CREATE TABLE IF NOT EXISTS dim_time(
  time_key NUMBER(10,0) NOT NULL, date DATE, hour NUMBER(2,0), day_of_week NUMBER(1,0), day_name VARCHAR, week_start DATE,
  month_start DATE, is_weekend BOOLEAN, is_night BOOLEAN);
CREATE TABLE IF NOT EXISTS dim_location(
  location_key NUMBER(19,0) NOT NULL, city VARCHAR, country VARCHAR, latitude FLOAT, longitude FLOAT);
CREATE TABLE IF NOT EXISTS dim_payment_method(
  payment_method_key NUMBER(19,0) NOT NULL, transaction_type VARCHAR, channel VARCHAR, device_type VARCHAR);
CREATE TABLE IF NOT EXISTS fact_transactions(
  transaction_key NUMBER(19,0) NOT NULL, transaction_id VARCHAR, customer_key NUMBER(19,0), merchant_key NUMBER(19,0),
  time_key NUMBER(10,0), location_key NUMBER(19,0), payment_method_key NUMBER(19,0), domain VARCHAR, source_system VARCHAR,
  event_ts TIMESTAMP_NTZ, amount NUMBER(18,2), currency VARCHAR, status VARCHAR, balance_before NUMBER(18,2),
  balance_after NUMBER(18,2), device_id VARCHAR, is_fraud_label BOOLEAN, drop_date DATE, batch_id VARCHAR)
  CLUSTER BY (event_ts);
CREATE TABLE IF NOT EXISTS transaction_scores(
  transaction_key NUMBER(19,0) NOT NULL, model_version VARCHAR, data_split VARCHAR, fraud_probability FLOAT,
  risk_score NUMBER(3,0), risk_category VARCHAR);
CREATE TABLE IF NOT EXISTS fact_fraud_alerts(
  alert_key NUMBER(19,0) NOT NULL, transaction_key NUMBER(19,0), customer_key NUMBER(19,0), merchant_key NUMBER(19,0),
  time_key NUMBER(10,0), event_ts TIMESTAMP_NTZ, amount NUMBER(18,2), fraud_probability FLOAT, risk_score NUMBER(3,0),
  risk_category VARCHAR, reason_1 VARCHAR, reason_2 VARCHAR, reason_3 VARCHAR, model_version VARCHAR, data_split VARCHAR);
CREATE TABLE IF NOT EXISTS fact_customer_risk(
  customer_key NUMBER(19,0) NOT NULL, month_start DATE, transactions NUMBER(10,0), total_amount NUMBER(18,2),
  declined NUMBER(10,0), alerts NUMBER(10,0), max_probability FLOAT, risk_score NUMBER(3,0), risk_category VARCHAR);
