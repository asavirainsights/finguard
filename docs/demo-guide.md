# Demonstration guide

## Before you start

1. Close heavy programs. Double-click `start-dashboard.cmd` and wait for the browser to open.
2. Open every page once, so the recording has no loading pauses.
3. Set the browser to full screen (F11) and zoom to 100%.

## Three-minute route

| Page | Show | Say |
|---|---|---|
| Executive overview | Number tiles, pipeline health | "1.7 million simulated transactions from four feeds, loaded in 27 weekly runs." |
| Data engineering | Layer counts, quarantine, reconciliation | "Every record is accounted for: 189 of 189 reconciliation checks passed." |
| Fraud analytics | Fraud by type and category | "These are labels from the simulators. Predictions are shown separately." |
| Transaction monitoring | Select a flagged row | "Each alert has a probability and the reasons that moved the score." |
| Machine learning | Model comparison, confusion matrix | "Fraud is below 1%, so I report precision, recall and PR-AUC, not accuracy." |
| Performance | Before and after | "Same queries and same data, measured repeatedly in alternating order." |

To show recovery live, run the recovery tests: `.\.venv\Scripts\python -m pytest tests/test_recovery.py`. They stop the pipeline at different points and compare the final content with an undisturbed run.

## For professors

Lead with a question, not with the tools. The strongest topics are:

- **Exact recovery (E4).** Why replacing a batch is safe to repeat and appending is not.
- **Unseen fraud (E7).** The model misses most patterns that were absent from training, and an unsupervised model does not fill the gap. This is an open problem and a natural start for a research discussion.
- **The simulator error.** The quality monitor flagged a shift in the live week. The cause was the data generator, not the pipeline. It was fixed and everything was rerun. See [experiment methodology](experiment-methodology.md).

Questions to prepare for:

| Question | Short answer |
|---|---|
| Is the data real? | No. PaySim and BankSim are published simulations, and the third source is generated here. |
| How do you avoid seeing the future? | Every feature window ends before the transaction, and the split is by time. A test checks it. |
| Why not Spark or Airflow? | The laptop has 8 GB of RAM and the data fits on one machine. |
| Does it run on Snowflake or Azure? | The scripts are prepared and checked for syntax. They were never run there. |
| What would you do next? | Delayed labels, detection of unseen patterns, and a test on real cloud storage. |

## For recruiters

Show the overview, one flagged transaction, the reconciliation table and the test suite. Keep it under two minutes.

## LinkedIn post

> I built FinGuard, a data platform that loads simulated banking transactions, checks their quality and flags likely fraud.
>
> • 1.7 million transactions through Bronze, Silver and Gold layers, with 189 of 189 reconciliation checks passed
> • On later data the model had not seen: precision 0.90, recall 0.77, PR-AUC 0.90, where guessing scores 0.007
> • The pipeline can be stopped at any step and finishes with identical data
>
> The most useful result was a negative one. When a fraud pattern was missing from training, the model missed most of it.
>
> All data is simulated, and everything runs on one laptop.
>
> Python, SQL, DuckDB, Delta Lake, scikit-learn, XGBoost, Streamlit

Attach the video or three screenshots: overview, flagged transaction, E7 chart.

## Keep the claims accurate

- Say "simulated transactions", never "bank data" or "customers".
- Say "Snowflake-ready scripts", not "deployed on Snowflake".
- Say "incremental batch", not "real-time".
- If asked how it was built, say that AI coding tools did much of the implementation. Be ready to explain the design and the results yourself.
