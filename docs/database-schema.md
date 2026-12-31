# Database schema

```mermaid
erDiagram
  DIM_CUSTOMER ||--o{ FACT_TRANSACTIONS : customer_key
  DIM_MERCHANT ||--o{ FACT_TRANSACTIONS : merchant_key
  DIM_TIME ||--o{ FACT_TRANSACTIONS : time_key
  DIM_LOCATION ||--o{ FACT_TRANSACTIONS : location_key
  DIM_PAYMENT_METHOD ||--o{ FACT_TRANSACTIONS : payment_method_key
  FACT_TRANSACTIONS ||--|| TRANSACTION_FEATURES : transaction_key
  FACT_TRANSACTIONS ||--o| TRANSACTION_SCORES : transaction_key
  FACT_TRANSACTIONS ||--o| FACT_FRAUD_ALERTS : transaction_key
  DIM_CUSTOMER ||--o{ FACT_CUSTOMER_RISK : customer_key
```

| Table | One row is | Notes |
|---|---|---|
| `fact_transactions` | one valid transaction | `is_fraud_label` is the simulator's label, never a prediction |
| `fact_fraud_alerts` | one transaction scored High | probability, score, up to three reasons, model version |
| `fact_customer_risk` | one customer in one month | heuristic: 70% highest probability, 30% alert count |
| `dim_customer` | one version of a customer | type 2 history for the generated bank; facts join the version valid at the event time |
| `dim_merchant` | one merchant, payee or biller | |
| `dim_time` | one hour | |
| `dim_location` | one city | key 0 is "Unknown" (PaySim and BankSim have no usable location) |
| `dim_payment_method` | one combination of type, channel and device type | |
| `transaction_features` | one transaction | 38 point-in-time model inputs |
| `transaction_scores` | one transaction | probability, 0-100 score, category, and which data split it belongs to |
| `mart_daily`, `mart_breakdown`, `mart_risk_distribution` | aggregates | used by the dashboard |

**Labels and predictions are kept apart.** Labels exist only in `fact_transactions.is_fraud_label`. Predictions exist only in `transaction_scores` and `fact_fraud_alerts`.

DuckDB cannot delete and re-insert the same primary key within one transaction, so key uniqueness is enforced by the load logic and verified after each run instead of being declared. Definitions: [`sql/warehouse_schema.sql`](../sql/warehouse_schema.sql).
