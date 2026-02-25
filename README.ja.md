# DuckDB CSV vs Parquet vs ORC Benchmark

DuckDB を使って、CSV / Parquet / ORC の読み取り・集計性能を比較するための最小実験セットです。

ORC は DuckDB 拡張の配布状況に依存しないよう、`pyarrow` 経由で生成・読み込みします。

## 構成

- `scripts/generate_data.py`: 比較用データを生成し、CSV/Parquet/ORC を出力
- `scripts/benchmark.py`: 同じクエリを CSV/Parquet/ORC に対して実行し、実行時間を比較
- `data/`: 生成データの出力先

## 1. mise で Python/uv を管理して環境作成

`mise` を使う場合（推奨）:

```bash
mise run setup
```

同等の直接コマンド:

```bash
mise install
uv sync
```

`mise` により以下ツールバージョンを管理します。

- `python`（`3.12`）
- `uv`（latest）

## 2. データ生成

`mise` を使う場合（推奨）:

```bash
mise run generate
```

行数を指定する場合:

```bash
ROWS=1000000 mise run generate
```

`uv run` を使う場合（スクリプト直接実行）:

```bash
uv run python scripts/generate_data.py --rows 1000000
```

主なオプション:

- `--rows`: 行数（デフォルト 1,000,000）
- `--output-dir`: 出力ディレクトリ（デフォルト `data`）
- `--basename`: 出力ファイル名のベース（デフォルト `benchmark_data`）
- `--threads`: DuckDB スレッド数
- `--parquet-compression`: `zstd|snappy|gzip|uncompressed`

出力ファイル（デフォルト）:

- `data/benchmark_data.csv`
- `data/benchmark_data.parquet`
- `data/benchmark_data.orc`

## 3. ベンチマーク実行

`mise` を使う場合（推奨）:

```bash
mise run bench
```

ウォームアップ/計測回数を指定する場合:

```bash
WARMUP=1 REPEAT=5 mise run bench
```

`uv run` を使う場合（スクリプト直接実行）:

```bash
uv run python scripts/benchmark.py --warmup 1 --repeat 5
```

主なオプション:

- `--csv-path`: CSV ファイルパス
- `--parquet-path`: Parquet ファイルパス
- `--orc-path`: ORC ファイルパス
- `--warmup`: ウォームアップ回数
- `--repeat`: 本計測回数
- `--threads`: DuckDB スレッド数

## 出力イメージ

`benchmark.py` は `table` / `csv` / `markdown` 形式で結果を出力できます。

デフォルトは、実行時間にフォーカスした `table` 形式（単位 ms）です。

出力フォーマットごとのコマンド（`.mise.toml` と一致）:

- `table`
  - `WARMUP=1 REPEAT=5 mise run bench`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5`
- `csv`
  - `WARMUP=1 REPEAT=5 mise run bench-csv`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5 --output-format csv`
- `markdown`
  - `WARMUP=1 REPEAT=5 mise run bench-md`
  - `uv run python scripts/benchmark.py --warmup 1 --repeat 5 --output-format markdown`

- `query_name`: クエリ名
- `csv_avg_ms`: CSV の平均実行時間（ms）
- `parquet_avg_ms`: Parquet の平均実行時間（ms）
- `orc_avg_ms`: ORC の平均実行時間（ms）
- `csv/pq`: `CSV平均 / Parquet平均`
- `csv/orc`: `CSV平均 / ORC平均`
- `csv_std_ms` / `pq_std_ms` / `orc_std_ms`: 実行時間の標準偏差（ms）
- `best`: 各クエリで最速だったフォーマット名
- `overall_avg`: 全クエリ平均のサマリ行

たとえば `csv/pq` が `2.00x` の場合、Parquet が CSV より平均で約 2 倍速いことを意味します。

## タスク対応表（`mise` <-> `uv run`）

`.mise.toml` で定義されたタスク:

```bash
mise run setup
mise run generate
mise run bench
mise run bench-csv
mise run bench-md
```

上書き指定の実行例:

```bash
ROWS=2000000 mise run generate
WARMUP=1 REPEAT=10 mise run bench
WARMUP=1 REPEAT=3 mise run bench-csv
WARMUP=1 REPEAT=3 mise run bench-md
```

同等の `uv run` 実行例:

```bash
uv run python scripts/generate_data.py --rows 2000000
uv run python scripts/benchmark.py --warmup 1 --repeat 10
uv run python scripts/benchmark.py --warmup 1 --repeat 3 --output-format csv
uv run python scripts/benchmark.py --warmup 1 --repeat 3 --output-format markdown
```
