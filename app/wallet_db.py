import os
import time

import psycopg2

# the 3 YugabyteDB nodes, libpq tries them one by one if a node is down
HOSTS = os.environ.get("YB_HOSTS", "yb1,yb2,yb3")


def connect():
    hosts = HOSTS.split(",")
    return psycopg2.connect(
        host=",".join(hosts),
        port=",".join(["5433"] * len(hosts)),
        user="yugabyte",
        dbname="yugabyte",
        connect_timeout=5,
    )


def init_db():
    # the database may still be starting, so try many times
    for i in range(60):
        try:
            conn = connect()
            break
        except Exception as e:
            print("waiting for yugabyte:", e)
            time.sleep(3)
    else:
        raise RuntimeError("yugabyte is not reachable")

    cur = conn.cursor()
    cur.execute(
        """CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            balance BIGINT NOT NULL CHECK (balance >= 0)
        )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS transfers (
            id TEXT PRIMARY KEY,
            idempotency_key TEXT NOT NULL UNIQUE,
            from_id TEXT NOT NULL,
            to_id TEXT NOT NULL,
            amount BIGINT NOT NULL CHECK (amount > 0),
            created_at TEXT NOT NULL
        )"""
    )
    # double entry: every transfer has one debit row and one credit row
    cur.execute(
        """CREATE TABLE IF NOT EXISTS ledger (
            id TEXT PRIMARY KEY,
            transfer_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            debit BIGINT NOT NULL DEFAULT 0,
            credit BIGINT NOT NULL DEFAULT 0
        )"""
    )
    conn.commit()
    conn.close()
    print("wallet tables ready")
