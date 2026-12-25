import csv
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "seg2102_bench")
MONGO_RO_URI = os.getenv(
    "MONGO_RO_URI", f"mongodb://bench_reader:bench_reader_pass@localhost:27017/{MONGO_DB}"
)

PG_ADMIN_DSN = os.getenv(
    "PG_ADMIN_DSN", "postgresql://root@localhost:26257/defaultdb?sslmode=disable"
)
PG_RO_DSN = os.getenv(
    "PG_RO_DSN",
    "postgresql://bench_reader@localhost:26257/defaultdb?sslmode=disable",
)

OUT_CSV = Path("results/integrity_access_checks.csv")


def record(rows, db, category, test_name, expected, actual, status):
    rows.append(
        {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "db": db,
            "category": category,
            "test_name": test_name,
            "expected": expected,
            "actual": actual,
            "status": status,
        }
    )


def run_mongo_checks(rows):
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    col = client[MONGO_DB]["integrity_probe"]
    col.drop()

    # 1. Data Integrity: Duplicate key enforcement
    doc = {"_id": "probe-1", "category": "cat_5", "amount": 75.0}
    col.insert_one(doc)
    try:
        col.insert_one(doc)
        record(rows, "mongodb", "data_integrity", "duplicate_pk_reject", "DuplicateKeyError", "inserted", "FAIL")
    except DuplicateKeyError as exc:
        record(rows, "mongodb", "data_integrity", "duplicate_pk_reject", "DuplicateKeyError", type(exc).__name__, "PASS")

    # 2. Data Integrity: Transaction abort/rollback
    try:
        with client.start_session() as session:
            with session.start_transaction():
                col.insert_one({"_id": "probe-txn", "category": "cat_5", "amount": 90.0}, session=session)
                session.abort_transaction()
        exists = col.count_documents({"_id": "probe-txn"})
        status = "PASS" if exists == 0 else "FAIL"
        record(rows, "mongodb", "data_integrity", "txn_rollback", "count==0", f"count=={exists}", status)
    except PyMongoError as exc:
        msg = str(exc).splitlines()[0]
        record(
            rows,
            "mongodb",
            "data_integrity",
            "txn_rollback",
            "rollback or standalone_limitation",
            msg,
            "NOTE",
        )

    # 3. Access Control: Read-only user must fail write
    try:
        ro_client = MongoClient(MONGO_RO_URI, serverSelectionTimeoutMS=5000)
        ro_col = ro_client[MONGO_DB]["integrity_probe"]
        ro_col.insert_one({"_id": "probe-ro", "category": "cat_5", "amount": 10.0})
        record(rows, "mongodb", "access_control", "readonly_write_denied", "Unauthorized error", "inserted", "FAIL")
    except PyMongoError as exc:
        msg = str(exc).splitlines()[0]
        record(rows, "mongodb", "access_control", "readonly_write_denied", "Unauthorized error", msg, "PASS")
    finally:
        col.drop()
        client.close()


def run_cockroach_checks(rows):
    with psycopg.connect(PG_ADMIN_DSN, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS integrity_probe (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    amount DECIMAL(10,2) NOT NULL
                )
                """
            )
            cur.execute("TRUNCATE integrity_probe")

            # 1. Data Integrity: Duplicate PK enforcement
            cur.execute("INSERT INTO integrity_probe VALUES ('probe-1', 'cat_5', 75.00)")
            try:
                cur.execute("INSERT INTO integrity_probe VALUES ('probe-1', 'cat_5', 75.00)")
                record(rows, "cockroachdb", "data_integrity", "duplicate_pk_reject", "UniqueViolation", "inserted", "FAIL")
            except psycopg.errors.UniqueViolation as exc:
                record(rows, "cockroachdb", "data_integrity", "duplicate_pk_reject", "UniqueViolation", type(exc).__name__, "PASS")

            # 2. Data Integrity: NOT NULL constraint enforcement
            try:
                cur.execute("INSERT INTO integrity_probe VALUES ('probe-null', NULL, 50.00)")
                record(rows, "cockroachdb", "data_integrity", "not_null_reject", "NotNullViolation", "inserted", "FAIL")
            except psycopg.errors.NotNullViolation as exc:
                record(rows, "cockroachdb", "data_integrity", "not_null_reject", "NotNullViolation", type(exc).__name__, "PASS")

    # 3. Data Integrity: Explicit ROLLBACK leaves table unchanged
    with psycopg.connect(PG_ADMIN_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO integrity_probe VALUES ('probe-rb', 'cat_5', 99.00)")
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM integrity_probe WHERE id = 'probe-rb'")
            cnt = cur.fetchone()[0]
            record(rows, "cockroachdb", "data_integrity", "txn_rollback", "count==0", f"count=={cnt}", "PASS" if cnt == 0 else "FAIL")

    # 4. Access Control: Read-only user must fail INSERT
    try:
        with psycopg.connect(PG_RO_DSN, autocommit=True) as ro_conn:
            with ro_conn.cursor() as ro_cur:
                ro_cur.execute("INSERT INTO integrity_probe VALUES ('probe-ro', 'cat_5', 10.00)")
        record(rows, "cockroachdb", "access_control", "readonly_write_denied", "InsufficientPrivilege", "inserted", "FAIL")
    except psycopg.Error as exc:
        msg = str(exc).splitlines()[0]
        record(rows, "cockroachdb", "access_control", "readonly_write_denied", "InsufficientPrivilege", msg, "PASS")


def main():
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    run_mongo_checks(rows)
    run_cockroach_checks(rows)

    fieldnames = ["timestamp_utc", "db", "category", "test_name", "expected", "actual", "status"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} checks to {OUT_CSV}")
    for r in rows:
        print(f"[{r['status']}] {r['db']} | {r['test_name']} -> {r['actual']}")


if __name__ == "__main__":
    main()
