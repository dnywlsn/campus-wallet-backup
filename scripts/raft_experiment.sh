#!/bin/bash
# YugabyteDB / Raft failure experiment. Run from the project folder.
# Writes a transfer every second, kills one node, then starts it again.
cd "$(dirname "$0")/.."
A=$(curl -s -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"owner":"raft1","initial":100000}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
B=$(curl -s -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"owner":"raft2","initial":0}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
send() {
  curl -s -o /dev/null -w "%{http_code} %{time_total}s" -X POST localhost:8000/transfers \
    -H 'content-type: application/json' -H "Idempotency-Key: $(uuidgen)" \
    -d "{\"from_id\":\"$A\",\"to_id\":\"$B\",\"amount\":1}"
}
step() { echo "$(date +%H:%M:%S) $1 -> $(send)"; }
echo "== 1. all 3 nodes up"
for i in 1 2 3; do step "before"; sleep 1; done
echo "== 2. stop yb2 at $(date +%H:%M:%S)"
docker compose stop yb2
for i in 1 2 3 4 5 6 7 8; do step "yb2 down"; sleep 1; done
echo "== 3. stop yb3 too (only 1 node left, no majority)"
docker compose stop yb3
for i in 1 2 3 4; do step "2 nodes down"; sleep 2; done
echo "== 4. start yb2 and yb3 again at $(date +%H:%M:%S)"
docker compose start yb2 yb3
for i in $(seq 1 20); do step "recovering"; sleep 2; done
echo "== 5. reconcile"
curl -s localhost:8000/reconcile
echo
