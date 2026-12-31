# Architecture

FinGuard is a local lakehouse: Delta Lake tables for raw and cleaned data, a DuckDB warehouse for analysis, SQLite for operational metadata, and scikit-learn/XGBoost models that score transactions inside the pipeline.

## Data flow

```mermaid
flowchart LR
  subgraph Sources
    A[Core banking<br/>CSV]
    B[Card gateway<br/>JSON lines]
    C[PaySim<br/>CSV]
    D[BankSim<br/>CSV]
    E[Customer master<br/>CSV snapshots]
  end
  A & B & C & D & E --> L[Landing folder<br/>one folder per weekly drop]
  L --> BR[(Bronze<br/>Delta, raw text)]
  BR --> V{Validation<br/>rules}
  V -->|accepted| S[(Silver<br/>Delta, typed, unique)]
  V -->|rejected| Q[(Quarantine<br/>Delta, with reason)]
  S --> G[(Gold<br/>DuckDB star schema<br/>and features)]
  G --> M[Fraud model]
  M --> F[Scores, alerts,<br/>reasons, marts]
  G & F --> W[Streamlit dashboard]
```

## One pipeline run

```mermaid
sequenceDiagram
  participant R as Runner
  participant O as SQLite log
  participant D as Delta Lake
  participant W as DuckDB
  R->>O: start run, mark dead runs ABANDONED
  loop each file not yet finished
    R->>D: replace batch in Bronze (atomic)
    R->>O: state BRONZE
    R->>D: replace batch in quarantine, then Silver
    R->>O: quality score, state SILVER
  end
  R->>W: one transaction: dimensions, facts, features
  R->>W: score new rows, write alerts and marts
  R->>O: state GOLD, seven reconciliation checks
```

## Why it recovers safely

1. **Replace, never append.** Each file is a batch. Writing a batch replaces everything stored under its batch ID in one Delta commit, so repeating the step leaves one copy.
2. **State moves only after a commit.** A crash between the write and the state change only causes a repeat of that step.
3. **Gold changes in one transaction.** A crash in the middle rolls back.
4. **Deterministic keys.** Keys are MD5-based, so a replay creates the same keys.
5. **Reconciliation.** After each run seven checks compare landed, Bronze, Silver, quarantine and fact counts, amounts and uniqueness. A mismatch fails the run.

Transient errors are retried up to three times with exponential backoff. A file without its required columns is rejected and the rest of the run continues.

## Incremental Gold loading

For each data domain the loader finds the earliest event time among the new rows, deletes facts and features from that moment on, and recomputes them from Silver history. On-time data costs little. Late data costs more, because one late transaction can change the features of every later one. The result equals a full rebuild; this is tested and measured in experiment E3.

## Main decisions

| Decision | Reason |
|---|---|
| DuckDB, not PostgreSQL or Spark | Analytical queries run in-process under a 1.2 GB memory cap; the laptop has 8 GB of RAM and 2 cores |
| Delta Lake through `delta-rs` | Atomic batch replacement and schema evolution without a JVM |
| SQLite for run history | The dashboard can read it while DuckDB is being written |
| A small orchestrator, not Airflow | Airflow's services would use most of the available memory. Stages are plain functions, so they can move to another orchestrator |
| No Docker image | Not enough free memory to build and test one here |
| Features in SQL | One definition for training and scoring, so they cannot diverge |

## Code layout

| Path | Content |
|---|---|
| `src/finguard/sources` | Synthetic bank, public dataset adapters, landing files |
| `src/finguard/ingestion`, `transform` | Bronze, Silver, Gold |
| `src/finguard/quality` | Quality checks, score, alerts |
| `src/finguard/orchestration` | Runner, operations log, fault injection |
| `src/finguard/ml` | Data splits, models, evaluation, explanations, scoring |
| `src/finguard/performance` | File inventory, recommendations, layout benchmark |
| `src/finguard/experiments` | E1 to E8 |
| `src/finguard/storage` | Lake and warehouse interfaces, Gold export |
| `sql/transform`, `sql/snowflake` | Transformations; Snowflake scripts |
| `dashboard` | Six Streamlit pages |
