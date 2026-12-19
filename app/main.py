import hashlib
import os
import uuid
from contextlib import asynccontextmanager

from botocore.exceptions import ClientError
from fastapi import FastAPI, File, HTTPException, Response, UploadFile

from app import db, storage, wallet, wallet_db

MAX_SIZE = 10 * 1024 * 1024  # 10 MB


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    storage.make_buckets()
    wallet_db.init_db()
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(wallet.router)


def sha256_of(data):
    return hashlib.sha256(data).hexdigest()


def read_object(s3, bucket, key):
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


def get_or_404(file_id):
    record = db.get_file(file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="file not found")
    return record


@app.post("/files")
def upload_file(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="file name is missing")

    content = file.file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="file is empty")
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="file is too big (max 10 MB)")

    sha256 = sha256_of(content)
    name = os.path.basename(file.filename)
    file_id = str(uuid.uuid4())
    key = file_id + "/" + name

    s3 = storage.get_client()
    s3.put_object(Bucket=storage.BUCKET_ORIGINALS, Key=key, Body=content)
    db.add_file(file_id, name, len(content), sha256, key)

    return db.get_file(file_id)


@app.get("/files")
def list_files():
    return db.list_files()


@app.get("/files/{file_id}")
def get_file(file_id: str):
    return get_or_404(file_id)


@app.get("/files/{file_id}/download")
def download_file(file_id: str):
    record = get_or_404(file_id)
    s3 = storage.get_client()
    try:
        data = read_object(s3, storage.BUCKET_ORIGINALS, record["original_key"])
    except ClientError:
        raise HTTPException(status_code=404, detail="original is missing, restore it from backup")
    return Response(content=data, media_type="application/octet-stream")


@app.post("/files/{file_id}/simulate-loss")
def simulate_loss(file_id: str):
    record = get_or_404(file_id)
    if record["status"] != "backed_up" or not record["backup_key"]:
        raise HTTPException(status_code=409, detail="no verified backup yet, will not delete the original")

    s3 = storage.get_client()
    backup_data = read_object(s3, storage.BUCKET_BACKUPS, record["backup_key"])
    if sha256_of(backup_data) != record["sha256"]:
        raise HTTPException(status_code=409, detail="backup hash does not match, will not delete the original")

    s3.delete_object(Bucket=storage.BUCKET_ORIGINALS, Key=record["original_key"])
    db.set_status(file_id, "original_lost")
    return db.get_file(file_id)


@app.post("/files/{file_id}/restore")
def restore_file(file_id: str):
    record = get_or_404(file_id)
    if record["status"] != "original_lost":
        raise HTTPException(status_code=409, detail="original is not lost, nothing to restore")

    s3 = storage.get_client()
    backup_data = read_object(s3, storage.BUCKET_BACKUPS, record["backup_key"])
    if sha256_of(backup_data) != record["sha256"]:
        raise HTTPException(status_code=500, detail="backup is corrupted, hash mismatch")

    s3.put_object(Bucket=storage.BUCKET_ORIGINALS, Key=record["original_key"], Body=backup_data)

    restored = read_object(s3, storage.BUCKET_ORIGINALS, record["original_key"])
    if sha256_of(restored) != record["sha256"]:
        raise HTTPException(status_code=500, detail="restored file hash mismatch")

    db.set_status(file_id, "restored")
    return db.get_file(file_id)
