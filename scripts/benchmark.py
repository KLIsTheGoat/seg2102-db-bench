import argparse
import csv
import os
import statistics
import time
from datetime import datetime, timezone

import psutil
import psycopg
from pymongo import MongoClient, ReplaceOne


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = int((len(ordered) - 1) * pct)
    return ordered[idx]


def run_mongo(count, batch_size, runs):
    client = MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000)
    db = client["seg2102_bench"]
    col = db["records"]
    rows = []

    for run_id in range(1, runs + 1):
        col.drop()
        col.create_index("category")

        docs = [
            {
                "_id": i,
                "category": f"cat_{i % 20}",
                "amount": float((i * 17) % 10000) / 100.0,
                "payload": f"record-{i}-" + ("x" * 64),
            }
            for i in range(1, count + 1)
        ]

        col.create_index("category")

        t0 = time.perf_counter()
        for start in range(0, count, batch_size):
            col.insert_many(docs[start : start + batch_size], ordered=False)
        insert_sec = time.perf_counter() - t0

<<<<<<< HEAD
=======

>>>>>>> 22043f4 (Fix MongoDB gte scan filter, align index order, and update 1000-row results)
        read_lat = []
        for i in range(1, min(count, 2000) + 1, 2):
            s = time.perf_counter()
            col.find_one({"_id": i})
            read_lat.append((time.perf_counter() - s) * 1000.0)

        t0 = time.perf_counter()
<<<<<<< HEAD
        scan_count = sum(
            1 for _ in col.find({"category": "cat_5", "amount": {"$gte": 50.0}})
        )
=======
        scan_count = sum(1 for _ in col.find({"category": "cat_5", "amount": {"$gte": 50.0}}))
>>>>>>> 22043f4 (Fix MongoDB gte scan filter, align index order, and update 1000-row results)
        scan_sec = time.perf_counter() - t0

        t0 = time.perf_counter()
        ops = [
            ReplaceOne(
                {"_id": i},
                {**docs[i - 1], "amount": docs[i - 1]["amount"] + 1.25},
            )
            for i in range(1, min(count, 2000) + 1, 4)
        ]
        for start in range(0, len(ops), batch_size):
            col.bulk_write(ops[start : start + batch_size], ordered=False)
        update_sec = time.perf_counter() - t0

        rows.append(
            {
                "db": "mongodb",
                "run": run_id,
                "count": count,
                "insert_ops_per_sec": round(count / insert_sec, 2),
                "point_read_avg_ms": round(statistics.mean(read_lat), 4),
                "point_read_p95_ms": round(percentile(read_lat, 0.95), 4),
                "scan_sec": round(scan_sec, 4),
                "scan_rows": scan_count,
                "update_sec": round(update_sec, 4),
                "cpu_pct": psutil.cpu_percent(interval=None),
                "ram_pct": psutil.virtual_memory().percent,
            }
        )

    client.close()
    return rows


def run_cockroach(count, batch_size, runs):
    dsn = "postgresql://root@localhost:26257/seg2102_bench?sslmode=disable"
    admin_dsn = "postgresql://root@localhost:26257/defaultdb?sslmode=disable"
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute("CREATE DATABASE IF NOT EXISTS seg2102_bench")

    rows = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        for run_id in range(1, runs + 1):
            conn.execute("DROP TABLE IF EXISTS records")
            conn.execute(
                """
                CREATE TABLE records (
                    id INT PRIMARY KEY,
                    category STRING NOT NULL,
                    amount DECIMAL(10,2) NOT NULL,
                    payload STRING NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX idx_records_category ON records (category)")

            payload = "record-" + ("x" * 64)
            records = [
                (
                    i,
                    f"cat_{i % 20}",
                    round(((i * 17) % 10000) / 100.0, 2),
                    f"{payload}-{i}",
                )
                for i in range(1, count + 1)
            ]

            t0 = time.perf_counter()
            for start in range(0, count, batch_size):
                batch = records[start : start + batch_size]
                placeholders = ",".join(["(%s,%s,%s,%s)"] * len(batch))
                params = [v for r in batch for v in r]
                conn.execute(
                    f"INSERT INTO records (id, category, amount, payload) VALUES {placeholders}",
                    params,
                )
            insert_sec = time.perf_counter() - t0

            read_lat = []
            for i in range(1, min(count, 2000) + 1, 2):
                s = time.perf_counter()
                conn.execute(
                    "SELECT id, amount FROM records WHERE id = %s",
                    (i,),
                ).fetchone()
                read_lat.append((time.perf_counter() - s) * 1000.0)

            t0 = time.perf_counter()
            scan_rows = conn.execute(
                "SELECT count(*) FROM records WHERE category = %s AND amount >= %s",
                ("cat_5", 50.0),
            ).fetchone()[0]
            scan_sec = time.perf_counter() - t0

            t0 = time.perf_counter()
            ids = list(range(1, min(count, 2000) + 1, 4))
            for start in range(0, len(ids), batch_size):
                chunk = ids[start : start + batch_size]
                conn.execute(
                    "UPDATE records SET amount = amount + 1.25 WHERE id = ANY(%s)",
                    (chunk,),
                )
            update_sec = time.perf_counter() - t0

            rows.append(
                {
                    "db": "cockroachdb",
                    "run": run_id,
                    "count": count,
                    "insert_ops_per_sec": round(count / insert_sec, 2),
                    "point_read_avg_ms": round(statistics.mean(read_lat), 4),
                    "point_read_p95_ms": round(percentile(read_lat, 0.95), 4),
                    "scan_sec": round(scan_sec, 4),
                    "scan_rows": scan_rows,
                    "update_sec": round(update_sec, 4),
                    "cpu_pct": psutil.cpu_percent(interval=None),
                    "ram_pct": psutil.virtual_memory().percent,
                }
            )

    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()

    psutil.cpu_percent(interval=None)
    results = []
    results.extend(run_mongo(args.count, args.batch_size, args.runs))
    results.extend(run_cockroach(args.count, args.batch_size, args.runs))

    os.makedirs("results", exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join("results", f"bench_{args.count}_{stamp}.csv")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    print(f"Saved {len(results)} rows to {out_path}")
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
