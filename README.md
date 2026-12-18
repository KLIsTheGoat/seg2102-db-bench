# SEG2102 Database Benchmark: MongoDB 7 vs. CockroachDB v24.1.1

## Environment
- Host: Windows 11 + WSL 2 + Docker Desktop (Compose v5.8.1)
- MongoDB: `mongo:7` (`localhost:27017`)
- CockroachDB: `cockroachdb/cockroach:v24.1.1` (`localhost:26257` SQL, `localhost:8081` UI due to port 8080 conflict)
- Python: 3.12.10 (`.venv`)

## Artifacts
- Scripts: `scripts/benchmark.py`, `scripts/plot_results.py`
- Raw & summary data: `results/bench_1000_20261218_101123.csv`, `results/summary_by_count.csv`
- Charts: `results/insert_throughput.png`, `results/point_read_avg.png`, `results/scan_time.png`, `results/update_time.png`

## Known Pilot Caveat
`bench_1000_20261218_101123.csv` is an unverified pilot run: MongoDB reported `scan_rows = 0` for `category: "cat_5"` with `amount >= 50.0`, whereas CockroachDB reported `21`. Exclude comparative scan conclusions from final claims unless re-run with the patched script and matching `scan_rows` counts.
