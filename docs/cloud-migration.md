# Snowflake and Azure migration guide

**Status: prepared, not deployed.** FinGuard has only run locally. No Snowflake or Azure account was used, so everything below is a design plus scripts that were checked offline.

| Item | Checked how |
|---|---|
| Snowflake table definitions | Parsed; columns compared with the local warehouse |
| Snowflake daily mart | Translated to DuckDB, executed, result equal to the local mart |
| Snowflake load script (`COPY`, `MERGE`) | Parsed only |
| Gold export as Parquet | Executed, row counts compared |
| Delta Lake on Azure storage (`abfss://`) | Path handling tested; no connection was ever made |

## Target architecture

```mermaid
flowchart LR
  S[Source systems] --> ADF[Azure Data Factory<br/>schedule and copy]
  ADF --> LA[ADLS Gen2<br/>landing]
  LA --> J[Container job<br/>finguard run]
  J --> LK[ADLS Gen2<br/>Bronze and Silver Delta]
  J --> EX[Gold Parquet]
  EX --> SF[(Snowflake<br/>star schema)]
  SF --> BI[Dashboard]
  KV[Key Vault] -.-> J
  MON[Azure Monitor] -.-> J
```

## Steps

1. Create an ADLS Gen2 account and a container. Give the job a managed identity with the *Storage Blob Data Contributor* role.
2. Set the environment variables:
   `FINGUARD__ENVIRONMENT=azure`, `FINGUARD__STORAGE__ROOT=abfss://<container>@<account>.dfs.core.windows.net/finguard`, `AZURE_STORAGE_ACCOUNT_NAME=<account>`.
3. Run `finguard export` and upload the files to a Snowflake stage.
4. Run `sql/snowflake/01_setup.sql`, `02_load.sql` and `03_marts.sql`.
5. Compare row counts and amounts with the local reconciliation table before switching the dashboard over.

## Work that remains

- Landing files, the operations log, models and the warehouse file still use local paths. In Azure they need a mounted volume, a managed database and a model store.
- `LakeStorage` and `Warehouse` are the interfaces to implement. Only the DuckDB warehouse exists.
- `02_load.sql` shows one fact table; the other tables follow the same pattern.
- The feature SQL uses DuckDB functions and has not been ported. Interval range windows need checking on Snowflake.
- Cost, networking, access control and disaster recovery were not evaluated.
