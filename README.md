# Campus Wallet - file backup and recovery

A small service that stores uploaded files in MinIO, keeps a catalogue
with SHA-256 checksums, backs files up with a background worker, and
restores a lost original byte-identical.

## Parts
- minio: S3-compatible storage (buckets: originals, backups)
- api: FastAPI upload, catalogue, loss simulation, restore
- worker: claims files with status uploaded, makes a backup, verifies hashes

## Start
1. cp .env.example .env
2. Edit .env and set your own MINIO_ROOT_USER and MINIO_ROOT_PASSWORD
3. docker compose up -d --build
4. docker compose ps (minio, api, worker must be Up)

The MinIO console is at http://localhost:9001, the API at http://localhost:8000.
Ports are bound to 127.0.0.1 only and buckets are private.

## Demo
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
- The catalogue is a SQLite file, not suitable for many workers on many machines
- Whole files are read into memory (upload limit 10 MB)
- Backup lives in the same MinIO server, so it does not survive loss of the whole server
- No authentication on the API
