# STRIVE: Agentic AI and Smart Contracts for Early-Warning Student Support

Code, smart contracts, data and raw results for the paper *STRIVE: Agentic AI and Smart Contracts for Early-Warning Student Support and Transparent Disbursement of Retention Funds*.

- `code/` – risk-model experiments (`ml_experiments.py`), rule-based agent pipeline (`agent_sim.py`), figure scripts
- `contracts/` – Solidity contracts (InterventionRegistry, SupportFundVault), Hardhat tests and benchmark scripts
- `data/data.csv` – UCI *Predict Students' Dropout and Academic Success* (https://doi.org/10.24432/C5MC89, CC BY 4.0)
- `results/` – raw outputs reported in the paper

- `bench/` – four-validator Besu network (`net.sh`, `delay.js`), load generator (`besu_bench.js`) and PostgreSQL baseline (`pg_bench.py`)

Run `./reproduce.sh` (Python 3.10+, Node 20+).

## Revision experiments (Round 1)

| Script | Result file | Content |
|---|---|---|
| `code/rev_predict.py` | `rev_predict.json` | calibration, T1 population, forward and leave-one-programme-out validation |
| `code/rev_oulad.py` | `rev_oulad.json` | second institution (OULAD, CC BY 4.0), engagement fit |
| `code/rev_coordination.py` | `rev_coordination.json` | allocation policies (assumed effect sizes, simulated take-up) |
| `code/rev_engagement.py` | `rev_engagement.json` | sensitivity of the engagement rule |
| `code/rev_fairness.py` | `rev_fairness.json` | fairness metrics, mitigation, stage audit |
| `code/rev_linkage.py` | `rev_linkage.json` | ledger linkage analysis |
| `contracts/test/stateful.test.js` | `rev_stateful.json` | reference model, invariants, exhaustive exploration, concurrency |
| `contracts/scripts/mutants.py` | `rev_mutants.json` | seeded faults |
| `bench/besu_bench.js` | `besu_*.json` | latency, load, one failed validator |
| `bench/pg_bench.py` | `rev_postgres.json` | centralised rule engine |

Besu benchmark: unpack Besu 24.12.2, adapt the paths at the top of `bench/net.sh`, then run `net.sh start 2 0` and `node bench/besu_bench.js bt2 full`.
PostgreSQL baseline: a server on port 5544 with an empty database `strive`.
Slither resets the Hardhat artifacts, hence do not run it in parallel with the tests.

