# Limitations

Read this before quoting any number from the project.

## Data

- **Everything is simulated.** PaySim, BankSim and the generated bank are all simulations. The results say how well a model recovers simulated fraud, not how it would perform at a real bank.
- **The generated bank is partly circular.** Its fraud patterns were programmed in this project, and the features were designed with such patterns in mind. BankSim and PaySim are the more independent evidence, because their fraud was designed by someone else.
- **PaySim has a known artefact.** Its fraudsters usually empty the account, so `amount_to_balance` is unusually informative. Balances after the transaction are not used, because they would leak the answer.
- **Dates of the public data are assigned.** Both datasets only contain relative time steps, so their seasonality has no meaning.
- **PaySim is a 10% sample** of destination accounts, chosen by hash, to fit the laptop.
- **Labels are immediate and complete.** Real fraud is confirmed weeks later and often never reported.

## Model

- Hyperparameters are sensible defaults. No systematic tuning was done.
- One model and one threshold serve all three domains.
- The training sample keeps all fraud and reweights legitimate rows.
- Reasons explain what moved the model's score. They are not proof of fraud or of a cause.
- Fairness across customer groups was not evaluated.

## Engineering

- One laptop, one user, one writer. Concurrency and distributed execution were not tested.
- "Live" means a held-back weekly batch, not streaming.
- Timings come from a laptop in normal use with a warm file cache.
- Failure tests cover exceptions, crashes and killed processes, not power loss or disk corruption.
- Vacuum runs without a retention period, which is only safe with a single user.
- Snowflake and Azure material was never executed on those services. See the [migration guide](cloud-migration.md).
- The CI workflow tests the code on Linux and Windows with small generated data. The full-size results were measured only on the laptop.
