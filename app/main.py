import hashlib
import os
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile

from app import db, storage

MAX_SIZE = 10 * 1024 * 1024  # 10 MB


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    storage.make_buckets()
    yield


app = FastAPI(lifespan=lifespan)


@app.post("/files")
def upload_file(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="file name is missing")

    content = file.file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="file is empty")
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="file is too big (max 10 MB)")

    sha256 = hashlib.sha256(content).hexdigest()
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
    record = db.get_file(file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="file not found")
    return record
