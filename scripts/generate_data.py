from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb
import pyarrow.orc as pa_orc


def format_bytes(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{size} B"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate synthetic dataset and export to CSV/Parquet/ORC."
    )
    parser.add_argument("--rows", type=int, default=1_000_000, help="Number of rows.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data"),
        help="Output directory.",
    )
    parser.add_argument(
        "--basename",
        type=str,
        default="benchmark_data",
        help="Base file name for generated files.",
    )
    parser.add_argument(
        "--seed",
        type=float,
        default=0.42,
        help="Random seed. Any float is accepted; it is normalized for DuckDB setseed().",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=None,
        help="DuckDB thread count. Omit to use default.",
    )
    parser.add_argument(
        "--parquet-compression",
        type=str,
        default="zstd",
        choices=["zstd", "snappy", "gzip", "uncompressed"],
        help="Parquet compression codec.",
    )
    parser.add_argument(
        "--row-group-size",
        type=int,
        default=122_880,
        help="Parquet row group size.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    csv_path = args.output_dir / f"{args.basename}.csv"
    parquet_path = args.output_dir / f"{args.basename}.parquet"
    orc_path = args.output_dir / f"{args.basename}.orc"

    con = duckdb.connect(database=":memory:")
    if args.threads is not None:
        con.execute(f"SET threads = {args.threads}")
    normalized_seed = args.seed
    if not -1.0 <= normalized_seed <= 1.0:
        # Fold arbitrary values into DuckDB's accepted setseed range.
        normalized_seed = ((normalized_seed % 2_000_001.0) / 1_000_000.0) - 1.0
    con.execute("SELECT setseed(?)", [normalized_seed])

    print(f"Generating {args.rows:,} rows...")
    con.execute(
        """
        CREATE OR REPLACE TABLE benchmark_data AS
        SELECT
            i::BIGINT AS id,
            (i % 100)::INTEGER AS category_id,
            CASE (i % 5)
                WHEN 0 THEN 'JP'
                WHEN 1 THEN 'US'
                WHEN 2 THEN 'DE'
                WHEN 3 THEN 'FR'
                ELSE 'IN'
            END AS country,
            TIMESTAMP '2022-01-01 00:00:00' + ((i % 31_536_000)::BIGINT * INTERVAL 1 SECOND) AS event_ts,
            ROUND((random() * 1_000)::DOUBLE, 2) AS amount,
            (1 + (i % 10))::INTEGER AS quantity,
            (i % 2 = 0) AS is_member,
            FORMAT('user_%06d', i % 100_000) AS user_id
        FROM range(?) t(i)
        """,
        [args.rows],
    )

    print(f"Writing CSV -> {csv_path}")
    con.execute(
        f"""
        COPY benchmark_data TO '{csv_path.as_posix()}'
        (FORMAT CSV, HEADER TRUE, DELIMITER ',')
        """
    )

    print(f"Writing Parquet -> {parquet_path}")
    con.execute(
        f"""
        COPY benchmark_data TO '{parquet_path.as_posix()}'
        (
            FORMAT PARQUET,
            COMPRESSION '{args.parquet_compression}',
            ROW_GROUP_SIZE {args.row_group_size}
        )
        """
    )

    print(f"Writing ORC -> {orc_path}")
    arrow_table = con.execute("SELECT * FROM benchmark_data").fetch_arrow_table()
    pa_orc.write_table(arrow_table, orc_path.as_posix())

    csv_size = os.path.getsize(csv_path)
    parquet_size = os.path.getsize(parquet_path)
    orc_size = os.path.getsize(orc_path)
    csv_parquet_ratio = csv_size / parquet_size if parquet_size else float("inf")
    csv_orc_ratio = csv_size / orc_size if orc_size else float("inf")
    parquet_orc_ratio = parquet_size / orc_size if orc_size else float("inf")

    print("\nGenerated files:")
    print(f"- CSV     : {csv_path} ({format_bytes(csv_size)})")
    print(f"- Parquet : {parquet_path} ({format_bytes(parquet_size)})")
    print(f"- ORC     : {orc_path} ({format_bytes(orc_size)})")
    print(f"- Size ratio (CSV/Parquet): {csv_parquet_ratio:.2f}x")
    print(f"- Size ratio (CSV/ORC)    : {csv_orc_ratio:.2f}x")
    print(f"- Size ratio (Parquet/ORC): {parquet_orc_ratio:.2f}x")


if __name__ == "__main__":
    main()
