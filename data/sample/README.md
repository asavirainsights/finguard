# Sample dataset

Six weekly drops from a generated bank with 250 customers: 8,744 delivered transaction records, including deliberate errors, duplicates and late records. Every customer, device and merchant is invented.

| File | Content |
|---|---|
| `core_banking.csv` | Transfers, cash and bill payments; local timestamps |
| `card_gateway.jsonl` | Card and online payments; epoch milliseconds; gains a column half-way |
| `customers.csv` | Customer snapshots |

Fields are described in the [data dictionary](../../docs/data-dictionary.md). PaySim and BankSim are not included because they have their own licences.

Process it with `python -m finguard demo` and recreate it with `python -m finguard sample`. With so little data the model's scores are not meaningful. Use [docs/results.md](../../docs/results.md) for results.
