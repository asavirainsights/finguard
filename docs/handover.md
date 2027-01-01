# Handover

## What it does

FinGuard loads simulated banking transactions every week, rejects bad records, keeps a clean history, builds a warehouse, estimates the fraud risk of each transaction and explains it. A six-page dashboard shows the results.

## How it works

Files arrive in `data/landing`. Bronze keeps them unchanged, Silver holds valid unique transactions, and invalid ones go to quarantine with a reason. Gold is a star schema with features in DuckDB. The model scores new rows inside the same run. See [architecture](architecture.md).

## Technologies

Python, SQL, pandas, NumPy, PyArrow, DuckDB, Delta Lake, Parquet, SQLite, scikit-learn, XGBoost, Streamlit, Plotly, Pytest, GitHub Actions. Not used: PostgreSQL, Spark, Airflow and Docker, mainly because of the laptop's memory.

## Experiments in one line each

| | Finding |
|---|---|
| E1 | XGBoost and gradient boosting are best and about equal |
| E2 | A tuned threshold matters more than resampling |
| E3 | Incremental loading saves 87% at full size, with identical content |
| E4 | 45 of 45 failures recovered exactly |
| E5 | All injected invalid records caught, none rejected by mistake |
| E6 | Z-ordering cut total query time by 61% |
| E7 | Most unseen fraud patterns are missed |
| E8 | Larger amounts hurt detection; a high drift score alone does not predict it |

Numbers: [results](results.md).

## CV lines

These use only measured values.

- Built a Python, DuckDB and Delta Lake pipeline that processed 1.73 million simulated banking transactions, with 189 of 189 reconciliation checks passed and exact recovery in 45 of 45 injected-failure trials.
- Compared five fraud models on later unseen data; XGBoost reached 0.90 precision, 0.77 recall and 0.90 PR-AUC on simulated data with 0.7% fraud.
- Cut total time of eight benchmark queries by 61% and storage by 37% through file compaction, Z-ordering and stronger compression.

## Not done

- Nothing ran on Snowflake or Azure.
- The GitHub Actions workflow has not run, because the repository is not on GitHub.
- No Docker image was built.
- IEEE-CIS was left out: its rules restrict redistribution and its anonymised columns do not fit this schema.

Other limits are in [limitations](limitations.md).

## Everyday use

| Task | How |
|---|---|
| Open the dashboard | Double-click `start-dashboard.cmd` |
| Show it to someone | Follow the [demonstration guide](demo-guide.md) |
| Load new files | Put them in `data/landing/<date>/`, run `finguard run` |
| Run all tests | `.\.venv\Scripts\python -m pytest` |

## Before publishing

1. Choose a licence. None is set, so others currently have no right to reuse the code.
2. Keep `data/` out of the repository except `data/sample`. `.gitignore` already does this.
3. Check that the workflow passes on GitHub after the first push.
