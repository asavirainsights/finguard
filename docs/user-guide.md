# User guide

## Start the dashboard

Double-click `start-dashboard.cmd`, or run:

```powershell
.\.venv\Scripts\python -m finguard dashboard
```

The browser opens http://localhost:8511 when it is ready. FinGuard always uses this address, so other Streamlit apps cannot be confused with it. Close the window to stop it.

| Page | Use it to |
|---|---|
| Executive overview | See volumes, detection rate, precision and pipeline health |
| Fraud analytics | Compare fraud rates by type, category and city; list high-risk customers |
| Transaction monitoring | Search by ID, filter, and read why a transaction was flagged |
| Machine learning | Compare models, confusion matrices and feature importance |
| Data engineering | Check layer counts, run history, quality and reconciliation |
| Performance | Compare query time, data read and storage before and after optimisation |

"Actual label" is what the simulator says. "Fraud probability", "risk score" and "risk category" are what the model says. Detection rate and precision use only periods the model never saw.

## Commands

| Command | Effect |
|---|---|
| `finguard land` | Create landing files |
| `finguard run [--drops N]` | Process waiting drops; safe to repeat after any failure |
| `finguard inventory` | Print file counts and sizes of the lake tables |
| `finguard status` | List runs and waiting drops |
| `finguard train` | Compare models, register the best, rescore history |
| `finguard optimize` | Benchmark layouts and apply the fastest |
| `finguard rebuild` | Rebuild Gold from Silver |
| `finguard experiment [e1 ...]` | Run experiments |
| `finguard report` | Regenerate `docs/results.md` |
| `finguard demo` | Process the sample dataset in its own folder |
| `finguard dashboard [--demo]` | Start the dashboard with the full data or the demo data |
| `finguard export [folder]` | Write Gold as Parquet |

Run them with `.\.venv\Scripts\python -m` in front.

## Add your own file

Put it in `data/landing/<drop date>/` named after its source, for example `card_gateway__extra.jsonl`, and run the pipeline. A file with the same content as an earlier one is recognised and skipped.

## If something goes wrong

| Symptom | What to do |
|---|---|
| A run failed or the computer shut down | Run `finguard run` again; it continues where it stopped |
| "The pipeline is writing to the warehouse" | Wait for the run to finish and reload |
| A file is REJECTED | A required column is missing; the reason is on the Data engineering page |
| Out of memory | Lower `engine.memory_limit` in `config/finguard.yaml` |
