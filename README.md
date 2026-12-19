# Campus Wallet - wallet, receipts and distributed recovery

Final project. It has two parts that run together in one Docker Compose stack:

1. Endterm part: files are stored in MinIO, catalogued with SHA-256, backed up
   by a worker and restored byte-identical.
2. Final part: a wallet with a double-entry ledger on a 3-node YugabyteDB
   cluster (Raft). Every transfer makes a deterministic receipt, and the receipt
   goes through the same backup worker.

## Parts
- minio: S3-compatible storage (buckets: originals, backups)
- api: FastAPI upload, catalogue, loss simulation, restore
- worker: claims files with status uploaded, makes a backup, verifies hashes.
  A claim is a lease (LEASE_SECONDS). If a worker dies, the job is taken again
- yb1, yb2, yb3: YugabyteDB cluster, replication factor 3
- yb-init: one-time step that gives the nodes write rights on their volumes

## Start
1. cp .env.example .env
2. Edit .env and set your own MINIO_ROOT_USER and MINIO_ROOT_PASSWORD
3. docker compose up -d --build
4. docker compose ps (minio, api, worker must be Up)

The MinIO console is at http://localhost:9001, the API at http://localhost:8000.
Ports are bound to 127.0.0.1 only and buckets are private.

## Wallet API
    POST /accounts                {"owner": "alice", "initial": 100}
    POST /transfers               header Idempotency-Key, body {"from_id","to_id","amount"}
    GET  /transfers/<id>
    GET  /transfers/<id>/receipt  deterministic receipt + backup status
    GET  /reconcile               balances = ledger, every transfer has 2 ledger rows

## Run everything and save real results
    bash scripts/run_all.sh
The results (tests, worker crash, Raft experiment, 3 load tests, redeploy) are
written to the results/ folder.

## Demo (files)
    curl -F "file=@test.txt" http://localhost:8000/files
    curl http://localhost:8000/files
    curl -X POST http://localhost:8000/files/<id>/simulate-loss
    curl -X POST http://localhost:8000/files/<id>/restore
    curl -o restored.txt http://localhost:8000/files/<id>/download
    shasum -a 256 test.txt restored.txt

## Tests
    python3 -m venv .venv && source .venv/bin/activate
    pip install pytest requests
    pytest -v tests/

## Note
The official minio/minio image was removed from Docker Hub and quay.io,
so docker-compose.yml uses an unmodified mirror (dappros/minio).

## Limitations
- The file catalogue is a SQLite file, not suitable for many workers on many machines (the wallet is on YugabyteDB)
- Whole files are read into memory (upload limit 10 MB)
- Backup lives in the same MinIO server, so it does not survive loss of the whole server
- No authentication on the API
