# FinGuard: exact recovery and the limits of supervised fraud detection in a small lakehouse

## Summary

FinGuard is a local data platform for simulated banking transactions. This report covers eight experiments on two questions: can the pipeline fail at any point and still end with exactly the right data, and how far can its fraud model be trusted?

- **Recovery was exact** in all 45 trials with an injected failure. A version that appends instead of replacing batches ended with duplicates in 4 of 15.
- **XGBoost and scikit-learn gradient boosting performed best** on later data, with PR-AUC 0.900 and 0.894. The gap is about one standard deviation, so this does not show that either is better.
- **The model mostly recognises known fraud.** In six of seven patterns, recall fell clearly when the pattern was absent from training, in two cases to zero.

All data is simulated. The results describe simulators and one laptop, not a real bank.

## 1. Data

| Source | Use | Fraud designed by |
|---|---|---|
| Generated bank | 3,200 customers, 27 weeks, seven fraud patterns, two feeds, deliberate errors | This project |
| PaySim | 10% of destination accounts | Its authors |
| BankSim | Complete | Its authors |

The pipeline loaded 1,728,421 records. It kept 1,721,626 and quarantined 6,795 with a reason.

## 2. System

Raw files go to Bronze (Delta Lake, as delivered), then to Silver (typed, validated, unique), then to a star schema with features in DuckDB. Three rules make recovery possible: each file is a batch that replaces itself, progress is recorded only after a commit, and the warehouse changes in one transaction. Details are in [architecture](architecture.md).

Features use only earlier transactions. Training, validation and test data follow each other in time. Models and thresholds are chosen on validation data.

## 3. Data engineering findings

**Recovery (E4).** Faults were errors, crashes and killed processes at random points. All 45 trials ended with content hashes equal to an undisturbed run. An earlier version recovered in 43 of 45: an error right after the warehouse commit was not retried. No data was damaged, but the run needed a manual restart. The step was moved inside the retried task, and the experiment was repeated.

![Recovery](figures/e4_reliability.png)

**Incremental loading (E3).** On the full warehouse the last weekly load took 9.5 s, against 71.8 s for a rebuild, with identical content. On a small workload the saving was 43% with late records and 47% without. Savings grow with history, because a rebuild reads everything.

![Incremental loading](figures/e3_incremental.png)

**Quality (E5).** All 3,755 injected invalid records were caught, no valid record was rejected, and all 3,022 repeated deliveries were removed. The rules were written for these error types, so this shows a correct implementation, not an ability to find unknown errors.

**File layout (E6).** Z-ordering cut the total time of eight queries from 997 to 386 ms and storage from 113.6 to 71.3 MB. Part of the storage saving comes from stronger compression. Merging files without ordering them gave 714 ms, and some queries then read more data than before.

## 4. Fraud detection findings

**Algorithms (E1).** Three seeds, 345,638 test transactions, 2,542 frauds.

| Model | Precision | Recall | PR-AUC |
|---|---|---|---|
| XGBoost | 0.887 | 0.778 | 0.900 ± 0.005 |
| Gradient boosting | 0.876 | 0.782 | 0.894 ± 0.006 |
| Random forest | 0.848 | 0.750 | 0.871 ± 0.006 |
| Logistic regression | 0.709 | 0.516 | 0.589 ± 0.000 |
| Isolation forest (no labels) | 0.182 | 0.186 | 0.127 ± 0.013 |

Guessing would give a PR-AUC of 0.007.

**Class imbalance (E2).** With a threshold tuned on validation data, no resampling method clearly beat plain training. At the default threshold of 0.5 the methods differed widely (F1 from 0.46 to 0.76 with all frauds). Much of what resampling appears to gain is a shifted threshold.

**Unseen patterns (E7).** Each pattern was removed from training and then tested.

![Unseen patterns](figures/e7_changing_patterns.png)

Recall fell from 98% to 0% for suspicious merchants, from 94% to 6% for failed-then-successful payments and from 81% to 14% for bursts of payments. Account takeover kept 62%, probably because it shares signals with other patterns. Isolation Forest, at the same false-alarm rate, beat the model on two unseen patterns but never passed 21%. Some patterns have few test cases, for example 28 for amount spikes.

**Drift (E8).** When legitimate purchases became 2.5 times larger, PR-AUC fell from 0.889 to 0.836 and precision at the fixed threshold from 0.87 to 0.75. Moving 60% of purchases online changed detection little (0.875), although the drift measure PSI was higher (0.71 against 0.39). A large PSI therefore did not mean a large loss. Retraining raised PR-AUC by about 0.03 with drift and also without it, so most of that gain comes from extra data. With three seeds these differences are close to the variation between seeds.

![Drift](figures/e8_drift.png)

## 5. An error found during the work

In the first full run, recall in the held-back week was 69%, against 82% in the test period. The quality monitor had reported a distribution shift for that week. A rebuild gave identical facts and features, which ruled out the pipeline. The cause was the data generator: it paid no salaries and started no fraud near the end of the calendar. It was corrected with the same seed, a regression test was added, and everything was run again. Recall in that week is now 76% (126 of 165).

## 6. Validity

- **Circularity.** The generated bank's fraud was designed here, and so were the features. PaySim and BankSim are more independent evidence.
- **Simulation.** PaySim fraud usually empties the account, which makes it unusually easy to detect.
- **Labels.** They are complete and immediate. Real labels arrive late and are incomplete.
- **Scale.** One laptop and one writer. Distributed execution was not tested.
- **Tuning.** Models use sensible defaults, so small differences between them mean little.
- **Cloud.** Snowflake and Azure material was prepared but never executed.

## 7. Next questions

1. Which features or training methods keep recall on unseen fraud without more false alarms?
2. How does performance change when labels arrive weeks late?
3. Can a drift measure be built that predicts loss of detection better than PSI?
4. Does batch replacement stay exact with several writers on cloud object storage?

## Reproduction

Commands are in the [installation guide](installation.md), configurations and raw measurements in `results/`, and all tables in [results](results.md).
