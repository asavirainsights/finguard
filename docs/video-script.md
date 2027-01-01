# Video script (about 2 minutes)

| Time | On screen | Narration |
|---|---|---|
| 0:00 | Executive overview | "This is FinGuard, a banking data platform that runs on one laptop. All transactions are simulated. It loads four feeds, checks them, and flags likely fraud." |
| 0:15 | README architecture diagram | "Raw records go to Bronze unchanged. Silver cleans them and sets invalid ones aside with a reason. Gold is a star schema for analysis and machine learning." |
| 0:35 | Data engineering, reconciliation | "After each run, seven checks compare the layers. All 189 passed. If a run is stopped half-way, the next run continues without creating duplicates." |
| 0:55 | Transaction monitoring, select a row | "For each flagged transaction you see the probability, the risk score and the reasons. The actual label is shown separately, because the model never sees it." |
| 1:15 | Machine learning | "I compared five models on later, unseen data. XGBoost reached precision 0.90 and recall 0.77. Accuracy is left out, because predicting no fraud at all would already score above 99 percent." |
| 1:35 | E7 chart in `docs/figures` | "The model has a clear limit. When a fraud pattern was missing from training, it caught very little of it. That is the question I would like to study next." |
| 1:50 | Performance | "Reorganising the files cut total query time by 61 percent in repeated measurements." |
| 2:00 | Overview | "The code, tests, experiments and limitations are in the repository. Thank you." |

Record with the Windows Snipping Tool (Win + Shift + R) at full screen. Hide notifications and bookmarks first.
