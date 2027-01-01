# Experiment methodology

Each experiment is a function in [`src/finguard/experiments/suite.py`](../src/finguard/experiments/suite.py). It stores its question, method, configuration, results, limitations and machine details in `results/<name>.json` and a figure in `docs/figures/`. Run one with `python -m finguard experiment e4`.

| | Question | Compared | Main measure | Repetition |
|---|---|---|---|---|
| E1 | Which algorithm detects later fraud best? | Five models | PR-AUC | 3 seeds, bootstrap interval |
| E2 | How does class imbalance matter? | 4 strategies × 3 fraud amounts | F1, PR-AUC | 3 seeds |
| E3 | What does incremental loading save? | Incremental, rebuild; with and without late data | Seconds, content hashes | 9 weekly drops and one full-size drop, 3 alternating runs each |
| E4 | Does the pipeline recover exactly? | Idempotent, append-only control | Content hashes | 45 trials |
| E5 | Does Silver improve quality? | Bronze, Silver | Pass rates, injected errors caught | Full dataset |
| E6 | Do layouts speed up queries? | As loaded, compacted, Z-ordered | Median time, bytes read | 7 interleaved runs |
| E7 | Is unseen fraud caught? | Pattern in training, pattern left out, unsupervised | Recall | 7 patterns |
| E8 | What does drift do? | 6 conditions, with and without retraining | PR-AUC, precision, PSI | 3 seeds |

## Rules used throughout

- **Time order.** Training data is always older than validation data, and validation older than test data.
- **Test data is used once.** Models, thresholds and calibration are chosen on validation data.
- **Features cannot see the future.** Every window ends before the event. A test recomputes features without later data and expects the same values.
- **Precision, recall and PR-AUC, not accuracy.** Fraud is below 1% of transactions, so accuracy is meaningless.
- **Equality, not similarity.** Pipeline experiments compare hashes of the full content.
- **Negative results are reported.**

## Test period of E1, E2 and E7

These experiments use the same split dates as the registered model. The live week is left out. E1 has 69 more test rows than the model comparison in the dashboard: late records that arrived with the live week but belong to the test period. All of them are legitimate. The fraud counts are the same.

## Repeated experiments

- **E4** first recovered in 43 of 45 trials. An error right after the warehouse commit was not retried. After the fix it was run again in full.
- **E3** first used single timings, which varied too much. It now uses medians of three runs that alternate between both methods. One run was discarded because the laptop went to sleep during it.

## A correction made during development

In the first complete run the held-back live week had lower recall (69%, 88 of 127) than the test period (82%). Rebuilding the warehouse gave identical facts and features, so the pipeline was not the cause. The data quality monitor had flagged a distribution shift in that week (PSI 0.43). The simulator paid no salaries after day 177 and started no fraud in the last four days. The simulator was fixed, a regression test was added, and everything was rerun with the same seed. All published numbers come from the corrected run.
