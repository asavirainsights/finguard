# FinGuard

[![tests](https://github.com/asavirainsights/finguard/actions/workflows/ci.yml/badge.svg)](https://github.com/asavirainsights/finguard/actions/workflows/ci.yml)

A banking fraud detection and data engineering platform that runs on one laptop. It loads simulated transactions from four feeds, checks their quality, builds an analytical warehouse, scores every transaction for fraud risk and shows the results in a dashboard.

**All data is simulated.** No real customer or bank data is used.

![Executive overview](docs/images/overview.png)

## Measured results

| Area | Result |
|---|---|
| Volume | 1,728,421 records loaded from 85 transaction files (plus 2 customer files) in 27 weekly runs; 1,721,626 valid unique transactions |
| Reconciliation | 189 of 189 checks passed |
| Fraud model (XGBoost, later unseen data) | Precision 0.896, recall 0.774, PR-AUC 0.902 (guessing: 0.007) |
| Held-back final week | 126 of 165 frauds found, 19 false alerts |
| Recovery from injected failures | 45 of 45 runs ended with exactly the expected data; an append-only design managed 11 of 15 |
| Injected invalid records | 3,755 of 3,755 caught, no valid record rejected |
| Incremental loading, full-size warehouse | 9.5 s instead of 71.8 s (87% less), identical content |
| File layout | Total time of eight queries 997 ms to 386 ms (61% less); storage 37% smaller |

The main weakness is fraud of a kind the model has not seen. Recall for "suspicious merchant" fraud falls from 98% to 0% when that pattern is left out of training.

Methods, tables and limits: [results](docs/results.md), [research report](docs/research-report.md), [limitations](docs/limitations.md).

## How it works

```mermaid
flowchart LR
  A[Core banking CSV<br/>Card gateway JSON<br/>PaySim, BankSim] --> B[(Bronze<br/>as delivered)]
  B --> C{Validation}
  C -->|valid| D[(Silver<br/>typed, unique)]
  C -->|invalid| Q[(Quarantine<br/>with reason)]
  D --> E[(Gold<br/>star schema, features)]
  E --> F[Fraud model<br/>probability, reasons]
  F --> G[Dashboard]
```

- **Bronze, Silver:** Delta Lake tables. Each file replaces its own batch, so repeating a step cannot create duplicates.
- **Gold:** DuckDB star schema with three fact and five dimension tables, and 38 features that use only the past.
- **Model:** five algorithms compared on a split by time. Each alert stores the reasons behind its score.
- **Monitoring:** quality scores, alerts, run history and seven reconciliation checks per run.

See [architecture](docs/architecture.md).

## Quick start

Needs Python 3.11. No download, server or cloud account is required for the demo.

```powershell
git clone https://github.com/asavirainsights/finguard.git
cd finguard
python -m venv .venv
.\.venv\Scripts\python -m pip install --only-binary :all: -r requirements.txt
.\.venv\Scripts\python -m pip install --no-deps -e .
.\.venv\Scripts\python -m finguard demo
.\.venv\Scripts\python -m finguard dashboard --demo
```

The demo uses the small [sample dataset](data/sample/README.md). To reproduce the results above, follow the [installation guide](docs/installation.md).

## Dashboard

| | |
|---|---|
| ![Transaction monitoring](docs/images/transactions.png) | ![Data engineering](docs/images/engineering.png) |
| ![Machine learning](docs/images/models.png) | ![Performance](docs/images/performance.png) |

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

84 tests cover ingestion, transformations, duplicates, incremental loading, recovery, quality, models, SQL, the dashboard and optimisation.

## Documentation

| Document | Content |
|---|---|
| [Research report](docs/research-report.md) | Questions, methods, findings |
| [Experiment methodology](docs/experiment-methodology.md) and [results](docs/results.md) | E1 to E8 |
| [Architecture](docs/architecture.md), [database schema](docs/database-schema.md), [data dictionary](docs/data-dictionary.md) | Technical reference |
| [Installation](docs/installation.md), [user guide](docs/user-guide.md) | Setup and use |
| [Cloud migration](docs/cloud-migration.md) | Snowflake and Azure preparation, **never run on either** |
| [Demonstration guide](docs/demo-guide.md), [video script](docs/video-script.md), [handover](docs/handover.md) | Presenting the project |

## Licence

The code is under the [MIT licence](LICENSE). PaySim and BankSim keep their own licences, listed below.

## Data credits

- **PaySim:** E. A. Lopez-Rojas, A. Elmir, S. Axelsson, "PaySim: A financial mobile money simulator for fraud detection", EMSS 2016. [Kaggle](https://www.kaggle.com/datasets/ealaxi/paysim1), CC BY-SA 4.0. A 10% sample is used.
- **BankSim:** E. A. Lopez-Rojas, S. Axelsson, "BankSim: A bank payments simulator for fraud detection research", EMSS 2014. [Kaggle](https://www.kaggle.com/datasets/ealaxi/banksim1), CC BY-NC-SA 4.0, so non-commercial use only.

Neither dataset is included in this repository.
