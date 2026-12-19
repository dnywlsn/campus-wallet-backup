# load test: python3 scripts/load_test.py <threads> <transfers>
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://localhost:8000"
threads = int(sys.argv[1])
total = int(sys.argv[2])

accounts = []
for i in range(10):
    r = requests.post(BASE + "/accounts", json={"owner": "load" + str(i), "initial": 1000000})
    accounts.append(r.json()["id"])


def one(i):
    a = accounts[i % 10]
    b = accounts[(i + 1) % 10]
    start = time.time()
    r = requests.post(
        BASE + "/transfers",
        json={"from_id": a, "to_id": b, "amount": 1},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    return r.status_code, time.time() - start


begin = time.time()
with ThreadPoolExecutor(threads) as pool:
    results = list(pool.map(one, range(total)))
seconds = time.time() - begin

times = sorted(t for code, t in results if code == 200)
ok = len(times)
print("threads:", threads, "transfers:", total)
print("ok:", ok, "failed:", total - ok)
print("seconds: %.1f" % seconds)
print("transfers per second: %.1f" % (ok / seconds))
if times:
    print("p50 ms: %.0f" % (times[len(times) // 2] * 1000))
    print("p95 ms: %.0f" % (times[int(len(times) * 0.95) - 1] * 1000))
print("reconcile:", requests.get(BASE + "/reconcile").json()["ok"])
