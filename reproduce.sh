#!/usr/bin/env bash
# Reproduce the STRIVE results. The Besu and PostgreSQL benchmarks need the extra set-up described in README.md.
set -euo pipefail
cd "$(dirname "$0")"
pip install -r requirements.txt
[ -d ../oulad-src ] || git clone --depth 1 https://github.com/jakubkuzilek/oulad ../oulad-src
cd code
python ml_experiments.py | tee ../results/ml_log.txt
python rev_predict.py; python rev_oulad.py; python agent_sim.py
python rev_coordination.py | tee ../results/rev_coordination_log.txt
python rev_engagement.py; python rev_fairness.py | tee ../results/rev_fairness_log.txt; python rev_linkage.py
python fig1_arch.py; python fig2_sequence.py; python fig_results.py
cd ../contracts && npm install --legacy-peer-deps && npx hardhat test test/security.test.js | tee ../results/security_tests.txt
OUTFILE=../results/rev_stateful.json SEQS=200 OPS=200 DEPTH=5 npx hardhat test test/stateful.test.js   # about 20 minutes
python scripts/mutants.py
npx hardhat node > /dev/null & sleep 8; BLOCKTIME=0 npx hardhat run scripts/bench.js --network localhost; kill %1
