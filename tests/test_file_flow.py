import hashlib
import time

import requests

BASE = "http://localhost:8000"


def sha256_of(data):
    return hashlib.sha256(data).hexdigest()


def wait_for_status(file_id, wanted, seconds=30):
    for _ in range(seconds):
        record = requests.get(BASE + "/files/" + file_id).json()
        if record["status"] == wanted:
            return record
        time.sleep(1)
    raise AssertionError("status did not become " + wanted)


def test_empty_file_is_rejected():
    r = requests.post(BASE + "/files", files={"file": ("empty.txt", b"")})
    assert r.status_code == 400


def test_unknown_file_returns_404():
    r = requests.get(BASE + "/files/does-not-exist")
    assert r.status_code == 404


def test_full_backup_and_restore_flow():
    content = ("integration test " + str(time.time())).encode()
    expected_hash = sha256_of(content)

    # upload
    r = requests.post(BASE + "/files", files={"file": ("it.txt", content)})
    assert r.status_code == 200
    record = r.json()
    file_id = record["id"]
    assert record["sha256"] == expected_hash
    assert record["size"] == len(content)

    # worker makes a verified backup
    record = wait_for_status(file_id, "backed_up")
    assert record["backup_key"]

    # lose the original
    r = requests.post(BASE + "/files/" + file_id + "/simulate-loss")
    assert r.status_code == 200
    assert r.json()["status"] == "original_lost"
    r = requests.get(BASE + "/files/" + file_id + "/download")
    assert r.status_code == 404

    # restore and compare bytes
    r = requests.post(BASE + "/files/" + file_id + "/restore")
    assert r.status_code == 200
    assert r.json()["status"] == "restored"
    r = requests.get(BASE + "/files/" + file_id + "/download")
    assert r.content == content
    assert sha256_of(r.content) == expected_hash


def test_cannot_lose_file_without_backup():
    r = requests.post(BASE + "/files/does-not-exist/simulate-loss")
    assert r.status_code == 404
