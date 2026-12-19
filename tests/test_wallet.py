import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://localhost:8000"


def new_account(owner, initial):
    return requests.post(BASE + "/accounts", json={"owner": owner, "initial": initial}).json()


def transfer(from_id, to_id, amount, key=None):
    key = key or str(uuid.uuid4())
    return requests.post(
        BASE + "/transfers",
        json={"from_id": from_id, "to_id": to_id, "amount": amount},
        headers={"Idempotency-Key": key},
    )


def balance(account_id):
    return requests.get(BASE + "/accounts/" + account_id).json()["balance"]


def test_transfer_moves_money():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    r = transfer(a["id"], b["id"], 30)
    assert r.status_code == 200
    assert balance(a["id"]) == 70
    assert balance(b["id"]) == 30


def test_not_enough_money():
    a = new_account("alice", 10)
    b = new_account("bob", 0)
    r = transfer(a["id"], b["id"], 50)
    assert r.status_code == 409
    assert balance(a["id"]) == 10
    assert balance(b["id"]) == 0


def test_same_key_gives_same_transfer():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    key = str(uuid.uuid4())
    r1 = transfer(a["id"], b["id"], 40, key).json()
    r2 = transfer(a["id"], b["id"], 40, key).json()
    assert r1["id"] == r2["id"]
    assert balance(a["id"]) == 60
    assert balance(b["id"]) == 40


def test_same_key_other_data_is_rejected():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    key = str(uuid.uuid4())
    transfer(a["id"], b["id"], 10, key)
    r = transfer(a["id"], b["id"], 20, key)
    assert r.status_code == 422


def test_parallel_same_key_moves_money_once():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(lambda i: transfer(a["id"], b["id"], 10, key), range(10)))
    ids = set(r.json()["id"] for r in results if r.status_code == 200)
    assert len(ids) == 1
    assert balance(a["id"]) == 90
    assert balance(b["id"]) == 10


def test_parallel_transfers_cannot_overdraw():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    # 20 transfers of 10, but only 10 of them can be paid
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(lambda i: transfer(a["id"], b["id"], 10), range(20)))
    ok = [r for r in results if r.status_code == 200]
    assert len(ok) == 10
    assert balance(a["id"]) == 0
    assert balance(b["id"]) == 100


def test_receipt_is_always_the_same():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    t = transfer(a["id"], b["id"], 5).json()
    r1 = requests.get(BASE + "/transfers/" + t["id"] + "/receipt").json()
    r2 = requests.get(BASE + "/transfers/" + t["id"] + "/receipt").json()
    assert r1["sha256"] == r2["sha256"]


def test_receipt_is_backed_up_and_restored():
    a = new_account("alice", 100)
    b = new_account("bob", 0)
    t = transfer(a["id"], b["id"], 5).json()
    file_id = "receipt-" + t["id"]
    for _ in range(40):
        rec = requests.get(BASE + "/files/" + file_id).json()
        if rec["status"] == "backed_up":
            break
        time.sleep(1)
    assert rec["status"] == "backed_up"
    original = requests.get(BASE + "/files/" + file_id + "/download").content
    assert requests.post(BASE + "/files/" + file_id + "/simulate-loss").status_code == 200
    assert requests.post(BASE + "/files/" + file_id + "/restore").status_code == 200
    assert requests.get(BASE + "/files/" + file_id + "/download").content == original


def test_reconcile_is_ok():
    r = requests.get(BASE + "/reconcile").json()
    assert r["ok"] is True
