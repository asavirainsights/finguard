# Installation

Needs Python 3.11 and about 3 GB of disk space. 8 GB of RAM is enough. No database server, Docker or cloud account is required. Developed on Windows 10.

```powershell
git clone https://github.com/asavirainsights/finguard.git
cd finguard
python -m venv .venv
.\.venv\Scripts\python -m pip install --only-binary :all: -r requirements.txt
.\.venv\Scripts\python -m pip install --no-deps -e .
```

`requirements.lock` lists the exact version of every package that was used.

## Quick check with the sample dataset

```powershell
.\.venv\Scripts\python -m finguard demo
.\.venv\Scripts\python -m finguard dashboard --demo
```

This needs no download. It processes the [sample dataset](../data/sample/README.md) in `data/demo` and leaves the full data alone.

## Datasets

The generated bank works without downloads. For the full results, download [PaySim](https://www.kaggle.com/datasets/ealaxi/paysim1) and [BankSim](https://www.kaggle.com/datasets/ealaxi/banksim1) and extract them to `data/raw/paysim/x/` and `data/raw/banksim/x/`. Missing datasets are skipped with a warning.

## Full reproduction

```powershell
.\.venv\Scripts\python -m finguard land
.\.venv\Scripts\python -m finguard run --drops 26
.\.venv\Scripts\python -m finguard train
.\.venv\Scripts\python -m finguard optimize
.\.venv\Scripts\python -m finguard run
.\.venv\Scripts\python -m finguard experiment
.\.venv\Scripts\python -m finguard report
```

The second `run` processes week 27, which the model has never seen.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```
