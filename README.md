# DuckDB CSV vs Parquet vs ORC Benchmark

A minimal benchmark project for comparing read and aggregation performance across CSV, Parquet, and ORC with DuckDB.

ORC generation and loading are handled through `pyarrow` to avoid platform-specific DuckDB extension distribution differences.

日本語版はこちら: [README.ja.md](README.ja.md)

## Project Structure

- `scripts/generate_data.py`: Generates synthetic data and writes CSV/Parquet/ORC files.
- `scripts/benchmark.py`: Runs the same query set on CSV/Parquet/ORC and compares execution time.
- `data/`: Output directory for generated data files.

## 1. Setup Environment (mise + uv)

Using `mise` (recommended):

```bash
mise run setup
```

Equivalent direct commands:

```bash
mise install
uv sync
```

Managed tool versions:

- `python` (`3.12`)
- `uv` (latest)

## 2. Generate Data

Using `mise` (recommended):

```bash
mise run generate
```

Using explicit default row count (aligned with `uv run` example):

```bash
ROWS=1000000 mise run generate
```

Using `uv run` (direct script call):

```bash
uv run python scripts/generate_data.py --rows 1000000
```

Main options:

- `--rows`: Number of rows (default: 1,000,000)
- `--output-dir`: Output directory (default: `data`)
- `--basename`: Base output filename (default: `benchmark_data`)
- `--threads`: DuckDB thread count
- `--parquet-compression`: `zstd|snappy|gzip|uncompressed`

Default output files:

- `data/benchmark_data.csv`
- `data/benchmark_data.parquet`
- `data/benchmark_data.orc`

## 3. Run Benchmark

Using `mise` (recommended):

```bash
mise run bench
```

Using explicit warmup/repeat (aligned with `uv run` example):

```bash
WARMUP=1 REPEAT=5 mise run bench
```

Using `uv run` (direct script call):

```bash
uv run python scripts/benchmark.py --warmup 1 --repeat 5
```

Main options:

- `--csv-path`: CSV file path
- `--parquet-path`: Parquet file path
- `--orc-path`: ORC file path
- `--warmup`: Warmup runs
- `--repeat`: Measured runs
- `--threads`: DuckDB thread count

## Output Formats

`benchmark.py` supports:

- `table` (default): console-friendly timing table in milliseconds
- `csv`: machine-friendly output saved to `result/<timestamp>.csv`
- `markdown`: report output saved to `result/<timestamp>.md`

Output format commands (aligned with `.mise.toml` tasks):

- `table`:
  - `WARMUP=1 REPEAT=5 mise run bench`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5`
- `csv`:
  - `WARMUP=1 REPEAT=5 mise run bench-csv`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5 --output-format csv`
- `markdown`:
  - `WARMUP=1 REPEAT=5 mise run bench-md`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5 --output-format markdown`

Metrics in benchmark tables:

- `query_name`: Query identifier
- `csv_avg_ms`, `parquet_avg_ms`, `orc_avg_ms`: Average execution time in ms
- `csv/pq`: `CSV average / Parquet average`
- `csv/orc`: `CSV average / ORC average`
- `csv_std_ms`, `pq_std_ms`, `orc_std_ms`: Standard deviation in ms
- `best`: Fastest format for that query
- `overall_avg`: Summary row across all benchmark queries

If `csv/pq` is `2.00x`, Parquet is about 2x faster than CSV on average for that result.

Markdown output includes:

- `Input Data` section with a table of:
  - format, path, row count, file size, and size ratio vs CSV
- `Benchmark Results` section
- `Raw Runs (ms)` section

## Task Mapping (`mise` <-> `uv run`)

Defined tasks in `.mise.toml` and their direct equivalents:

```bash
mise run setup
mise run generate
mise run bench
mise run bench-csv
mise run bench-md
```

Practical examples with overrides:

```bash
ROWS=2000000 mise run generate
WARMUP=1 REPEAT=10 mise run bench
WARMUP=1 REPEAT=3 mise run bench-csv
WARMUP=1 REPEAT=3 mise run bench-md
```

Equivalent `uv run` examples:

```bash
uv run python scripts/generate_data.py --rows 2000000
uv run python scripts/benchmark.py --warmup 1 --repeat 10
uv run python scripts/benchmark.py --warmup 1 --repeat 3 --output-format csv
uv run python scripts/benchmark.py --warmup 1 --repeat 3 --output-format markdown
```
