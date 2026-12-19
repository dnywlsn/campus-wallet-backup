import hashlib
import json
import uuid
from datetime import datetime

import psycopg2
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app import db, storage, wallet_db

router = APIRouter()


class NewAccount(BaseModel):
    owner: str
    initial: int = 0


class NewTransfer(BaseModel):
    from_id: str
    to_id: str
    amount: int


@router.post("/accounts")
def create_account(body: NewAccount):
    if body.initial < 0:
        raise HTTPException(status_code=400, detail="initial must be >= 0")
    account_id = str(uuid.uuid4())
    conn = wallet_db.connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO accounts (id, owner, balance) VALUES (%s, %s, %s)",
        (account_id, body.owner, body.initial),
    )
    if body.initial > 0:
        # the starting money is a credit in the ledger too
        cur.execute(
            "INSERT INTO ledger (id, transfer_id, account_id, credit) VALUES (%s, %s, %s, %s)",
            (str(uuid.uuid4()), "initial", account_id, body.initial),
        )
    conn.commit()
    conn.close()
    return {"id": account_id, "owner": body.owner, "balance": body.initial}


@router.get("/accounts/{account_id}")
def get_account(account_id: str):
    conn = wallet_db.connect()
    cur = conn.cursor()
    cur.execute("SELECT id, owner, balance FROM accounts WHERE id = %s", (account_id,))
    row = cur.fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="account not found")
    return {"id": row[0], "owner": row[1], "balance": row[2]}


def transfer_to_dict(row):
    return {
        "id": row[0],
        "idempotency_key": row[1],
        "from_id": row[2],
        "to_id": row[3],
        "amount": row[4],
        "created_at": row[5],
    }


def get_transfer_row(cur, where, value):
    cur.execute(
        "SELECT id, idempotency_key, from_id, to_id, amount, created_at "
        "FROM transfers WHERE " + where + " = %s",
        (value,),
    )
    return cur.fetchone()


def do_transfer(key, body):
    """One transaction: transfer row + debit + credit + 2 balance updates."""
    conn = wallet_db.connect()
    try:
        cur = conn.cursor()

        # same key again -> return the old transfer, do nothing
        old = get_transfer_row(cur, "idempotency_key", key)
        if old is not None:
            t = transfer_to_dict(old)
            if (t["from_id"], t["to_id"], t["amount"]) != (body.from_id, body.to_id, body.amount):
                raise HTTPException(status_code=422, detail="this key was used with other data")
            conn.rollback()
            return t, False

        transfer_id = str(uuid.uuid4())
        created_at = datetime.utcnow().isoformat()
        cur.execute(
            "INSERT INTO transfers (id, idempotency_key, from_id, to_id, amount, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (transfer_id, key, body.from_id, body.to_id, body.amount, created_at),
        )

        # the "balance >= amount" check is inside the UPDATE, so two
        # parallel transfers cannot both take the same money
        cur.execute(
            "UPDATE accounts SET balance = balance - %s WHERE id = %s AND balance >= %s",
            (body.amount, body.from_id, body.amount),
        )
        if cur.rowcount != 1:
            conn.rollback()
            raise HTTPException(status_code=409, detail="not enough money or account not found")

        cur.execute(
            "UPDATE accounts SET balance = balance + %s WHERE id = %s",
            (body.amount, body.to_id),
        )
        if cur.rowcount != 1:
            conn.rollback()
            raise HTTPException(status_code=404, detail="destination account not found")

        cur.execute(
            "INSERT INTO ledger (id, transfer_id, account_id, debit) VALUES (%s, %s, %s, %s)",
            (str(uuid.uuid4()), transfer_id, body.from_id, body.amount),
        )
        cur.execute(
            "INSERT INTO ledger (id, transfer_id, account_id, credit) VALUES (%s, %s, %s, %s)",
            (str(uuid.uuid4()), transfer_id, body.to_id, body.amount),
        )
        conn.commit()
        return {
            "id": transfer_id,
            "idempotency_key": key,
            "from_id": body.from_id,
            "to_id": body.to_id,
            "amount": body.amount,
            "created_at": created_at,
        }, True
    finally:
        conn.close()


@router.post("/transfers")
def create_transfer(body: NewTransfer, idempotency_key: str = Header(None)):
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be > 0")
    if body.from_id == body.to_id:
        raise HTTPException(status_code=400, detail="cannot send to the same account")

    # YugabyteDB can ask us to retry when two transactions conflict
    last_error = None
    for attempt in range(8):
        try:
            transfer, is_new = do_transfer(idempotency_key, body)
            break
        except psycopg2.Error as e:
            last_error = e
            continue
    else:
        raise HTTPException(status_code=503, detail="database busy, try again: " + str(last_error))

    if is_new:
        make_receipt(transfer)
    return transfer


@router.get("/transfers/{transfer_id}")
def get_transfer(transfer_id: str):
    conn = wallet_db.connect()
    cur = conn.cursor()
    row = get_transfer_row(cur, "id", transfer_id)
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="transfer not found")
    return transfer_to_dict(row)


# ---------- receipts ----------

def receipt_bytes(t):
    # same transfer -> always the same bytes (sorted keys, fixed separators)
    data = {
        "transfer_id": t["id"],
        "from_id": t["from_id"],
        "to_id": t["to_id"],
        "amount": t["amount"],
        "created_at": t["created_at"],
    }
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def make_receipt(t):
    content = receipt_bytes(t)
    sha256 = hashlib.sha256(content).hexdigest()
    file_id = "receipt-" + t["id"]
    key = file_id + "/receipt.json"
    s3 = storage.get_client()
    s3.put_object(Bucket=storage.BUCKET_ORIGINALS, Key=key, Body=content)
    # the catalogue entry makes the backup worker back the receipt up
    if db.get_file(file_id) is None:
        db.add_file(file_id, "receipt.json", len(content), sha256, key)


@router.get("/transfers/{transfer_id}/receipt")
def get_receipt(transfer_id: str):
    t = get_transfer(transfer_id)
    file_id = "receipt-" + transfer_id
    record = db.get_file(file_id)
    return {
        "receipt": json.loads(receipt_bytes(t)),
        "sha256": hashlib.sha256(receipt_bytes(t)).hexdigest(),
        "file_id": file_id,
        "backup_status": record["status"] if record else None,
    }


# ---------- reconcile ----------

@router.get("/reconcile")
def reconcile():
    conn = wallet_db.connect()
    cur = conn.cursor()
    problems = []

    # 1. every balance must be credits minus debits from the ledger
    cur.execute(
        """SELECT a.id, a.balance, COALESCE(SUM(l.credit - l.debit), 0)
           FROM accounts a LEFT JOIN ledger l ON l.account_id = a.id
           GROUP BY a.id, a.balance"""
    )
    for account_id, balance, from_ledger in cur.fetchall():
        if balance != from_ledger:
            problems.append({"account": account_id, "balance": balance, "ledger": int(from_ledger)})

    # 2. every transfer must have one debit and one credit with the same amount
    cur.execute(
        """SELECT t.id FROM transfers t
           LEFT JOIN ledger l ON l.transfer_id = t.id
           GROUP BY t.id, t.amount
           HAVING COUNT(l.id) <> 2 OR SUM(l.debit) <> t.amount OR SUM(l.credit) <> t.amount"""
    )
    for (transfer_id,) in cur.fetchall():
        problems.append({"transfer": transfer_id, "problem": "ledger does not match"})

    cur.execute("SELECT COALESCE(SUM(balance), 0) FROM accounts")
    total_balance = int(cur.fetchone()[0])
    cur.execute("SELECT COALESCE(SUM(credit) - SUM(debit), 0) FROM ledger")
    total_ledger = int(cur.fetchone()[0])
    conn.close()

    if total_balance != total_ledger:
        problems.append({"total_balance": total_balance, "total_ledger": total_ledger})
    return {"ok": len(problems) == 0, "total_balance": total_balance, "problems": problems}
