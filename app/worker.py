import hashlib
import os
import time

from app import db, storage


def sha256_of(data):
    return hashlib.sha256(data).hexdigest()


def read_object(s3, bucket, key):
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


# for the crash demo: the worker waits here, so we have time to kill it
BACKUP_DELAY = int(os.environ.get("BACKUP_DELAY", "0"))


def backup_one(job):
    time.sleep(BACKUP_DELAY)
    s3 = storage.get_client()
    key = job["original_key"]
    backup_key = "backup/" + key

    # copy original to the backups bucket
    original_data = read_object(s3, storage.BUCKET_ORIGINALS, key)
    s3.put_object(Bucket=storage.BUCKET_BACKUPS, Key=backup_key, Body=original_data)

    # verify: read both objects again and compare hashes
    original_hash = sha256_of(read_object(s3, storage.BUCKET_ORIGINALS, key))
    backup_hash = sha256_of(read_object(s3, storage.BUCKET_BACKUPS, backup_key))

    print("catalogue hash:", job["sha256"])
    print("original hash :", original_hash)
    print("backup hash   :", backup_hash)

    if original_hash == backup_hash == job["sha256"]:
        db.finish_backup(job["id"], backup_key, "backed_up")
        print("OK backup verified for", job["filename"])
    else:
        db.finish_backup(job["id"], backup_key, "failed")
        print("FAILED hashes do not match for", job["filename"])


def main():
    db.init_db()
    storage.make_buckets()
    print("worker started")
    while True:
        job = db.claim_job()
        if job is None:
            time.sleep(2)
            continue
        print("claimed job", job["id"], "attempt", job["attempts"])
        try:
            backup_one(job)
        except Exception as e:
            print("error:", e)
            db.finish_backup(job["id"], None, "failed")


if __name__ == "__main__":
    main()
