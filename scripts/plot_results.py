import glob
import os
import pandas as pd
import matplotlib.pyplot as plt


def main():
    files = sorted(glob.glob(os.path.join("results", "bench_*.csv")))
    if not files:
        raise FileNotFoundError("No results\\bench_*.csv files found.")

    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    summary = (
        df.groupby(["count", "db"], as_index=False)[
            ["insert_ops_per_sec", "point_read_avg_ms", "point_read_p95_ms", "scan_sec", "update_sec", "ram_pct"]
        ]
        .mean()
    )

    out_dir = "results"
    os.makedirs(out_dir, exist_ok=True)

    metrics = [
        ("insert_ops_per_sec", "Insert Throughput (ops/s)", "insert_throughput.png"),
        ("point_read_avg_ms", "Point Read Avg Latency (ms)", "point_read_avg.png"),
        ("scan_sec", "Filtered Scan Time (s)", "scan_time.png"),
        ("update_sec", "Batch Update Time (s)", "update_time.png"),
    ]

    for col, ylabel, fname in metrics:
        pivot = summary.pivot(index="count", columns="db", values=col)
        ax = pivot.plot(kind="bar", figsize=(7, 4.2))
        ax.set_title(f"MongoDB vs CockroachDB: {ylabel}")
        ax.set_xlabel("Dataset Rows (count)")
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(out_dir, fname), dpi=150)
        plt.close()

    summary.to_csv(os.path.join(out_dir, "summary_by_count.csv"), index=False)
    print("Saved charts and results\\summary_by_count.csv")


if __name__ == "__main__":
    main()
