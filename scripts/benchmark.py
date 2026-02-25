from __future__ import annotations

import argparse
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import duckdb
import pyarrow.orc as pa_orc

FORMAT_ORDER = ("csv", "parquet", "orc")


@dataclass
class QueryCase:
    name: str
    sql_template: str


@dataclass
class TimingStats:
    runs: list[float]

    @property
    def avg(self) -> float:
        return sum(self.runs) / len(self.runs)

    @property
    def stdev(self) -> float:
        if len(self.runs) < 2:
            return 0.0
        return statistics.stdev(self.runs)


QUERIES = [
    QueryCase(
        name="full_scan_count",
        sql_template="SELECT COUNT(*) FROM {source}",
    ),
    QueryCase(
        name="filtered_count",
        sql_template=(
            "SELECT COUNT(*) FROM {source} "
            "WHERE country = 'JP' AND amount > 500"
        ),
    ),
    QueryCase(
        name="groupby_category",
        sql_template=(
            "SELECT category_id, SUM(amount) AS total_amount "
            "FROM {source} GROUP BY category_id"
        ),
    ),
    QueryCase(
        name="time_window_agg",
        sql_template=(
            "SELECT DATE_TRUNC('month', event_ts) AS month, AVG(amount) AS avg_amount "
            "FROM {source} "
            "WHERE event_ts >= TIMESTAMP '2022-03-01' "
            "AND event_ts < TIMESTAMP '2022-09-01' "
            "GROUP BY month ORDER BY month"
        ),
    ),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Benchmark CSV vs Parquet vs ORC scan/query performance with DuckDB."
    )
    parser.add_argument(
        "--csv-path",
        type=Path,
        default=Path("data/benchmark_data.csv"),
        help="Path to CSV file.",
    )
    parser.add_argument(
        "--parquet-path",
        type=Path,
        default=Path("data/benchmark_data.parquet"),
        help="Path to Parquet file.",
    )
    parser.add_argument(
        "--orc-path",
        type=Path,
        default=Path("data/benchmark_data.orc"),
        help="Path to ORC file.",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="Warmup run count per query and format.",
    )
    parser.add_argument(
        "--repeat",
        type=int,
        default=5,
        help="Measured run count per query and format.",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=None,
        help="DuckDB thread count. Omit to use default.",
    )
    parser.add_argument(
        "--output-format",
        type=str,
        default="table",
        choices=["table", "csv", "markdown"],
        help="Result output format.",
    )
    parser.add_argument(
        "--result-dir",
        type=Path,
        default=Path("result"),
        help="Directory for timestamped file outputs when --output-format is csv/markdown.",
    )
    parser.add_argument(
        "--output-file",
        type=Path,
        default=None,
        help="Optional explicit output path (used only when --output-format is csv/markdown).",
    )
    return parser.parse_args()


def ensure_exists(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")


def run_timed_query(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    warmup: int,
    repeat: int,
    before_each_run: Callable[[], None] | None = None,
) -> TimingStats:
    for _ in range(warmup):
        if before_each_run is not None:
            before_each_run()
        con.execute(sql).fetchall()

    runs: list[float] = []
    for _ in range(repeat):
        if before_each_run is not None:
            before_each_run()
        start = time.perf_counter()
        con.execute(sql).fetchall()
        runs.append(time.perf_counter() - start)
    return TimingStats(runs=runs)


def sec_to_ms(value_sec: float) -> float:
    return value_sec * 1000.0


def format_bytes(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{size} B"


def ratio_text(numerator: float, denominator: float) -> str:
    if denominator == 0:
        return "infx"
    return f"{(numerator / denominator):.2f}x"


def print_header(args: argparse.Namespace) -> None:
    print("DuckDB CSV vs Parquet vs ORC Benchmark")
    print("=" * 52)
    print(f"CSV     : {args.csv_path}")
    print(f"Parquet : {args.parquet_path}")
    print(f"ORC     : {args.orc_path}")
    print(f"Warmup  : {args.warmup}")
    print(f"Repeat  : {args.repeat}")
    if args.threads is not None:
        print(f"Threads : {args.threads}")
    print("Metric  : execution time (ms)")
    print()


def print_table_header() -> None:
    print(
        f"{'query_name':<22} {'csv_avg_ms':>11} {'parquet_avg_ms':>15} {'orc_avg_ms':>11} "
        f"{'best':>8} {'csv/pq':>8} {'csv/orc':>8} {'csv_std':>10} {'pq_std':>9} {'orc_std':>9}"
    )
    print("-" * 126)


def build_default_output_path(result_dir: Path, output_format: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    extension = "csv" if output_format == "csv" else "md"
    return result_dir / f"{timestamp}.{extension}"


def collect_input_stats(
    con: duckdb.DuckDBPyConnection,
    sources: dict[str, str],
    paths: dict[str, Path],
    load_orc_input: Callable[[], None],
) -> dict[str, tuple[int, int]]:
    stats: dict[str, tuple[int, int]] = {}
    for fmt in FORMAT_ORDER:
        if fmt == "orc":
            load_orc_input()
        row_count = con.execute(
            f"SELECT COUNT(*) FROM {sources[fmt]}"
        ).fetchone()[0]
        file_size = paths[fmt].stat().st_size
        stats[fmt] = (row_count, file_size)
    return stats


def main() -> None:
    args = parse_args()
    ensure_exists(args.csv_path)
    ensure_exists(args.parquet_path)
    ensure_exists(args.orc_path)

    con = duckdb.connect(database=":memory:")
    if args.threads is not None:
        con.execute(f"SET threads = {args.threads}")
    con.execute("PRAGMA disable_progress_bar")

    sources = {
        "csv": f"read_csv_auto('{args.csv_path.as_posix()}', header=true)",
        "parquet": f"read_parquet('{args.parquet_path.as_posix()}')",
        "orc": "_orc_input",
    }
    input_paths = {
        "csv": args.csv_path,
        "parquet": args.parquet_path,
        "orc": args.orc_path,
    }

    def load_orc_input() -> None:
        # ORC is loaded via pyarrow to avoid DuckDB extension/platform differences.
        orc_table = pa_orc.read_table(args.orc_path.as_posix())
        con.register("_orc_input", orc_table)

    print_header(args)
    file_output_lines: list[str] = []
    if args.output_format == "csv":
        file_output_lines.append(
            "query_name,csv_avg_ms,parquet_avg_ms,orc_avg_ms,csv_parquet_speedup,csv_orc_speedup,"
            "csv_std_ms,parquet_std_ms,orc_std_ms,csv_runs_ms,parquet_runs_ms,orc_runs_ms"
        )
    elif args.output_format == "markdown":
        input_stats = collect_input_stats(con, sources, input_paths, load_orc_input)
        csv_size = input_stats["csv"][1]
        parquet_size = input_stats["parquet"][1]
        orc_size = input_stats["orc"][1]
        file_output_lines.extend(
            [
                "# DuckDB CSV vs Parquet vs ORC Benchmark",
                "",
                f"- Warmup: `{args.warmup}`",
                f"- Repeat: `{args.repeat}`",
                "",
                "## Input Data",
                "",
                "| format | path | rows | size | size_vs_csv |",
                "|---|---|---:|---:|---:|",
                (
                    f"| CSV | `{args.csv_path}` | {input_stats['csv'][0]:,} | "
                    f"{format_bytes(csv_size)} | 1.00x |"
                ),
                (
                    f"| Parquet | `{args.parquet_path}` | {input_stats['parquet'][0]:,} | "
                    f"{format_bytes(parquet_size)} | {ratio_text(csv_size, parquet_size)} |"
                ),
                (
                    f"| ORC | `{args.orc_path}` | {input_stats['orc'][0]:,} | "
                    f"{format_bytes(orc_size)} | {ratio_text(csv_size, orc_size)} |"
                ),
                "",
                "## Benchmark Results (ms)",
                "",
                "| query_name | csv_avg_ms | parquet_avg_ms | orc_avg_ms | csv/pq | csv/orc | csv_std_ms | pq_std_ms | orc_std_ms |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
    else:
        print_table_header()

    avg_ms_by_format: dict[str, list[float]] = {fmt: [] for fmt in FORMAT_ORDER}
    markdown_runs_rows: list[tuple[str, str, str, str]] = []

    for query in QUERIES:
        stats_by_format: dict[str, TimingStats] = {}
        for fmt in FORMAT_ORDER:
            sql = query.sql_template.format(source=sources[fmt])
            before_each_run = load_orc_input if fmt == "orc" else None
            stats_by_format[fmt] = run_timed_query(
                con, sql, args.warmup, args.repeat, before_each_run=before_each_run
            )

        avg_by_format = {fmt: sec_to_ms(stats_by_format[fmt].avg) for fmt in FORMAT_ORDER}
        std_by_format = {fmt: sec_to_ms(stats_by_format[fmt].stdev) for fmt in FORMAT_ORDER}

        for fmt in FORMAT_ORDER:
            avg_ms_by_format[fmt].append(avg_by_format[fmt])

        csv_pq_speedup = ratio_text(avg_by_format["csv"], avg_by_format["parquet"])
        csv_orc_speedup = ratio_text(avg_by_format["csv"], avg_by_format["orc"])
        best_format = min(avg_by_format, key=avg_by_format.get)

        if args.output_format == "csv":
            csv_runs_ms = "|".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["csv"].runs
            )
            parquet_runs_ms = "|".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["parquet"].runs
            )
            orc_runs_ms = "|".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["orc"].runs
            )
            file_output_lines.append(
                f"{query.name},{avg_by_format['csv']:.3f},{avg_by_format['parquet']:.3f},{avg_by_format['orc']:.3f},"
                f"{csv_pq_speedup},{csv_orc_speedup},{std_by_format['csv']:.3f},{std_by_format['parquet']:.3f},"
                f"{std_by_format['orc']:.3f},{csv_runs_ms},{parquet_runs_ms},{orc_runs_ms}"
            )
        elif args.output_format == "markdown":
            csv_runs_md = " \\| ".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["csv"].runs
            )
            parquet_runs_md = " \\| ".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["parquet"].runs
            )
            orc_runs_md = " \\| ".join(
                f"{sec_to_ms(x):.3f}" for x in stats_by_format["orc"].runs
            )
            markdown_runs_rows.append(
                (query.name, csv_runs_md, parquet_runs_md, orc_runs_md)
            )
            file_output_lines.append(
                f"| {query.name} | {avg_by_format['csv']:.3f} | {avg_by_format['parquet']:.3f} | {avg_by_format['orc']:.3f} | "
                f"{csv_pq_speedup} | {csv_orc_speedup} | {std_by_format['csv']:.3f} | {std_by_format['parquet']:.3f} | {std_by_format['orc']:.3f} |"
            )
        else:
            print(
                f"{query.name:<22} {avg_by_format['csv']:>11.3f} {avg_by_format['parquet']:>15.3f} {avg_by_format['orc']:>11.3f} "
                f"{best_format:>8} {csv_pq_speedup:>8} {csv_orc_speedup:>8} "
                f"{std_by_format['csv']:>10.3f} {std_by_format['parquet']:>9.3f} {std_by_format['orc']:>9.3f}"
            )

    overall_avg = {fmt: sum(avg_ms_by_format[fmt]) / len(avg_ms_by_format[fmt]) for fmt in FORMAT_ORDER}
    overall_csv_pq_speedup = ratio_text(overall_avg["csv"], overall_avg["parquet"])
    overall_csv_orc_speedup = ratio_text(overall_avg["csv"], overall_avg["orc"])
    overall_best = min(overall_avg, key=overall_avg.get)

    if args.output_format == "csv":
        file_output_lines.append(
            f"overall_avg,{overall_avg['csv']:.3f},{overall_avg['parquet']:.3f},{overall_avg['orc']:.3f},"
            f"{overall_csv_pq_speedup},{overall_csv_orc_speedup},-,-,-,-,-,-"
        )
        output_path = args.output_file or build_default_output_path(
            args.result_dir, args.output_format
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n".join(file_output_lines) + "\n", encoding="utf-8")
        print(f"Saved CSV result: {output_path}")
    elif args.output_format == "markdown":
        file_output_lines.append(
            f"| overall_avg | {overall_avg['csv']:.3f} | {overall_avg['parquet']:.3f} | {overall_avg['orc']:.3f} | "
            f"{overall_csv_pq_speedup} | {overall_csv_orc_speedup} | - | - | - |"
        )
        file_output_lines.extend(
            [
                "",
                "## Raw Runs (ms)",
                "",
                "| query_name | csv_runs_ms | parquet_runs_ms | orc_runs_ms |",
                "|---|---|---|---|",
            ]
        )
        for query_name, csv_runs_ms, parquet_runs_ms, orc_runs_ms in markdown_runs_rows:
            file_output_lines.append(
                f"| {query_name} | {csv_runs_ms} | {parquet_runs_ms} | {orc_runs_ms} |"
            )
        output_path = args.output_file or build_default_output_path(
            args.result_dir, args.output_format
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n".join(file_output_lines) + "\n", encoding="utf-8")
        print(f"Saved Markdown result: {output_path}")
    else:
        print("-" * 126)
        print(
            f"{'overall_avg':<22} {overall_avg['csv']:>11.3f} {overall_avg['parquet']:>15.3f} {overall_avg['orc']:>11.3f} "
            f"{overall_best:>8} {overall_csv_pq_speedup:>8} {overall_csv_orc_speedup:>8} {'-':>10} {'-':>9} {'-':>9}"
        )


if __name__ == "__main__":
    main()
