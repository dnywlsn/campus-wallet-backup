#!/bin/bash
# Runs the whole final project on the Mac and saves the real results in results/
# Usage: bash scripts/run_all.sh
cd "$(dirname "$0")/.."
mkdir -p results

set_env() {  # set_env NAME VALUE
  sed -i.bak "s/^$1=.*/$1=$2/" .env && rm -f .env.bak
}

echo "=== B1/B8: start everything (3 yugabyte nodes + minio + api + worker)"
docker compose up -d --build
echo "waiting for the api (the first start can take 2-4 minutes)..."
for i in $(seq 1 90); do
  curl -s localhost:8000/files > /dev/null && break
  sleep 4
done
docker compose ps | tee results/01_compose_ps.txt
docker compose exec -T yb1 bin/yugabyted status --base_dir=/data 2>&1 | tee results/01_yugabyte_status.txt

echo "=== tests (B2, B3, B4, B7)"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q pytest requests
pytest -v tests/ 2>&1 | tee results/02_pytest.txt

echo "=== B5: worker crash and lease recovery"
set_env BACKUP_DELAY 20
set_env LEASE_SECONDS 10
docker compose up -d --force-recreate worker
sleep 3
A=$(curl -s -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"owner":"lease1","initial":100}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
B=$(curl -s -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"owner":"lease2","initial":0}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
T=$(curl -s -X POST localhost:8000/transfers -H 'content-type: application/json' -H "Idempotency-Key: $(uuidgen)" -d "{\"from_id\":\"$A\",\"to_id\":\"$B\",\"amount\":5}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
{
  sleep 6
  echo "$(date +%T) job after the worker took it:"
  curl -s localhost:8000/files/receipt-$T | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["status"],"attempts",d["attempts"])'
  echo "$(date +%T) killing the worker now"
  docker compose kill worker
  curl -s localhost:8000/files/receipt-$T | python3 -c 'import sys,json;d=json.load(sys.stdin);print("after kill:",d["status"],"attempts",d["attempts"])'
  set_env BACKUP_DELAY 0
  echo "$(date +%T) starting a new worker (lease is 10 s, so it must wait)"
  docker compose up -d --force-recreate worker
  for i in $(seq 1 30); do
    S=$(curl -s localhost:8000/files/receipt-$T | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["status"],"attempts",d["attempts"])')
    echo "$(date +%T) $S"
    case "$S" in backed_up*) break;; esac
    sleep 2
  done
} 2>&1 | tee results/03_worker_lease_recovery.txt
set_env LEASE_SECONDS 20

echo "=== B7: reconcile"
curl -s localhost:8000/reconcile | tee results/04_reconcile.txt; echo

echo "=== B9: load tests, 3 levels"
python3 scripts/load_test.py 2 200 2>&1 | tee results/06_load_low.txt
python3 scripts/load_test.py 10 1000 2>&1 | tee results/07_load_medium.txt
python3 scripts/load_test.py 40 2000 2>&1 | tee results/08_load_high.txt

echo "=== B6: Raft experiment (stops yb2 and yb3 on purpose)"
bash scripts/raft_experiment.sh 2>&1 | tee results/05_raft_experiment.txt
docker compose ps | tee results/05_compose_ps_after.txt

echo "=== load test again after the Raft experiment"
python3 scripts/load_test.py 10 300 2>&1 | tee results/05b_load_after_raft.txt

echo "=== redeploy: data must survive"
BEFORE=$(curl -s localhost:8000/reconcile)
docker compose down
docker compose up -d
for i in $(seq 1 90); do curl -s localhost:8000/reconcile > /dev/null && break; sleep 4; done
{ echo "before: $BEFORE"; echo "after : $(curl -s localhost:8000/reconcile)"; } | tee results/09_redeploy.txt

echo "DONE. Results are in the results/ folder."
