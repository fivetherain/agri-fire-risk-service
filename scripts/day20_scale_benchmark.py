import argparse
import json
from pathlib import Path
from statistics import median
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import SessionLocal

def parse_args():
    parser = argparse.ArgumentParser(
         description=(
            "Benchmark spatial query "
            "performance at different "
            "dataset sizes."
        )
    )

    parser.add_argument(
        "--plot-id",
        type=str,
        default="CA_SK_000001",
        help(
            "Business ID of the land plot "
            "used for the benchmark."
        ),
    )

    parse.add_argument(
        "--expected-fire-count",
        type=int,
        required=True,
        help=(
            "Expected number of synthetic "
            "Canadian wildfire geometries."
        ),
    )

    parse.add_argument(
        "--runs",
        type=int,
        default=3,
        help=(
            "Number of measured "
            "benchmark runs."
        ),
    )

    parse.add_argument(
        "--report",
        type=Path,
        required=True,
        help="Output JSON report path.",
    )

    return parser.parse_args()

def get_dataset_counts(
    db: Session,
) -> dict[str,int]:
    land_count = db.execute(
        text(
            """
                SELECT COUNT(*)
                FROM land_plots
            """
        )
    ).scalar_one()

    synthetic_land_count = db.execute(
        text(
            """
                SELECT COUNT(*)
                FROM land_plots
                WHERE starts_with(
                    plot_id, :prefix
                )
            """
        ),
        {
            "prefix: "CA_SK_",
        },
    ).scalar_one

    fire_count = db.execute(
        text(
            """
                SELECT COUNT(*)
                FROM fire_perimeters
            """
        ),
    ).scalar_one()

    synthetic_fire_count = db.execute(
        text(
            """
                SELECT COUNT(*)
                FROM fire_peprimeters
                WHERE source = :source
            """
        ),
        {
            "source": "SYNTH_CANADA_FIRE",
        },
    ).scalar_one()

    cnfdb_count = db.execute(
        text(
            """
                SELECT COUNT(*)
                FROM fire_perimeters
                WHERE source = :source
            """
        ),
        {
            "source": "CNFDB",
        },
    ).scalar_one()

    return {
        "land_plots": int(land_count),
        "synthetic_land_plots": int(
            synthetic_land_count
        ),
        "fire_perimeters": int(
            fire_count
        ),
        "synthetic_fire_perimeters": int(
            synthetic_fire_count
        ),
        "cnfdb_fire_perimeters": int(
            cnfdb_count
        ),
    }

def validate_dataset_counts(
    counts: dict[str, int],
    expected_fire_count: int,
) -> None:
    if expected_fire_count <= 0:
        raise ValueError(
            "Expected fire count must "
            "be greater than zero"
        )

    actual_land_count = counts[
        "synthetic_land_plots"
    ]

    actual_fire_count = counts[
        "synthetic_fire_perimeters"
    ]

    if actual_land_count != 10000:
        raise ValueError(
            "Expected 10000 synthetic "
            "land plots, "
            f"but found {actual_land_count}"
        )

    if (
        actual_fire_count
        != expected_fire_count
    ):
        raise ValueError(
            f"Expected {expected_fire_count} "
            "synthetic fire perimeters, "
            f"but found {actual_fire_count}"
        )

def refresh_statistics(
    db: Session,
) -> None:
    db.execute(
        text(
            "ANALYZE land_plots"
        )
    )

    db.execute(text(
        "ANALYZE fire_perimeters"
    ))

    db.commit()

INTERSECTS_QUERY = """
    SELECT
        fire.id
    FROM fire_perimeters AS fire
    JOIN land_plots AS plot
        ON ST_Intersects(
            fire.geom,
            plot.geom
        )
    WHERE plot.plot_id = :plot_id
    AND fire.source = :source
"""

EXPOSURE_QUERY = """
    SELECT
        fire.id AS fire_id,
        fire.source,
        fire.event_id,
        fire.name,

        ST_Area(
            CAST(
                ST_Intersection(
                    plot.geom,
                    fire.geom
                )
                AS geography
            )
        ) AS intersection_area_m2,

        ST_AsGeoJSON(
            ST_Intersection(
                plot.geom,
                fire.geom
            ),
            6
        ) AS intersection_geojson
    FROM fire_perimeters AS fire

    JOIN land_plots AS plot
        ON ST_Intersects(
            plot.geom,
            fire.geom
        )
    WHERE plot.plot_id = :plot_id
    AND fire.source = :source
"""

def explain_query(
    db: Session,
    query: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    statement = text(
        "EXPLAIN"
        "(ANALYZE, BUFFERS, FORMAT JSON)"
        + query
    )

    result = db.execute(
        statement,
        params,
    ).scalar_one()

    if isinstance(result, str):
        result = json.loads(result)

    return result[0]

def collect_plan_nodes(
    plan: dict[str, Any],
) -> list[dict[str, Any]]:
    node = {
        "node_type": plan.get(
            "Node Type"
        ),
        "relation_name": plan.get(
            "Relation Name"
        ),
        "index_name": plan.get(
            "Index Name"
        ),
        "estimated_rows": plan.get(
            "Plan Rows"
        ),
        "actual_rows": plan.get(
            "Actual Rows"
        ),
        "actual_loops": plan.get(
            "Actual Loops"
        ),
        "actual_total_time_ms": plan.get(
            "Actual Total Time"
        ),
        "index_condition": plan.get(
            "Index Cond"
        ),
        "filter": plan.get(
            "Filter"
        ),
        "rows_removed_by_filter": plan.get(
            "Rows Removed by Filter",
            0,
        ),
        "rows_removed_by_index_recheck": (
            plan.get(
                "Rows Removed by Index Recheck",
                0,
            )
        ),
    }

    nodes = [node]

    for child in plan.get(
        "Plans",
        [],
    ):
        nodes.extend(
            collect_plan_nodes(
                child
            )
        )

    return nodes

def summarize_explain(
    explain: dict[str, Any],
) -> dict[str, Any]:
    root_plan = explain["Plan"]

    nodes = collect_plan_nodes(
        root_plan
    )

    return {
        "planning_time_ms": explain[
            "Planning Time"
        ],
        "execution_time_ms": explain[
            "Execution Time"
        ],
        "actual_rows": root_plan.get(
            "Actual Rows"
        ),
        "shared_hit_blocks": (
            root_plan.get(
                "Shared Hit Blocks",
                0,
            )
        ),
        "shared_read_blocks": (
            root_plan.get(
                "Shared Read Blocks",
                0,
            )
        ),
        "scan_nodes": [
            node
            for node in nodes
            if "Scan" in (
                node["node_type"] or ""
            )
        ],
    }

def benchmark_query(
    db: Session,
    name: str,
    query: str,
    params: dict[str, Any],
    runs: int,
) -> dict[str, Any]:
    if run <= 0:
        raise ValueError(
            "runs  must be greater than zero"
        )
    print(
        f"\nBenchmarking: {name}"
    )

    print("Running warm-up query")

    explain_query(
        db=db,
        query=query,
        params=params,
    )

    measurements = []

    for run_number in range(
        1,
        runs + 1,
    ):
        explain = explain_query(
            db=db,
            query=query,
            params=params,
        )

        summary = summarize_explain(exlain)
        measurements.append(
            {
                "run": run_number,
                **summary,
                "raw_explain": explain,
            }
        )

        print(
            f"Run {run_number}:"
            f"{summary['execution_time_ms']}"
            " ms"
        )
        planning_times = [
        item["planning_time_ms"]
        for item in measurements
    ]

    execution_times = [
        item["execution_time_ms"]
        for item in measurements
    ]

    return {
        "query_name": name,
        "query_sql": query.strip(),
        "params": params,
        "runs": runs,
        "warmup_runs": 1,
        "median_planning_time_ms": round(
            median(planning_times),
            3,
        ),
        "median_execution_time_ms": round(
            median(execution_times),
            3,
        ),
        "min_execution_time_ms": min(
            execution_times
        ),
        "max_execution_time_ms": max(
            execution_times
        ),
        "measurements": measurements,
    }

def get_dataset_metadata(
    db: Session,
) -> dict[str, Any]:
    version = db.execute(
        text(
            "SELECT version()"
        )
    ).scalar_one()

    postgis_version = db.execute(
        text(
            "SELECT PostGIS_Full_Version()"
        )
    ).scalar_one()

    indexes = db.execute(
        text(
            """
            SELECT
                tablename,
                indexname,
                indexef
            FROM pg_indexes
            WHERE schemaname = 'public'
            AND tablename IN (
                'land_plots',
                'fire_perimeters'
            )
            ORDER BY
                tablename,
                indexname
            """
        )
    ).mapping().all()

    return {
        "postgresql_version": version,
        "postgis_version": postgis_version,
        "indexes": [
            dict(row)
            for row in indexes
        ],
    }

def main() -> None:
    args = parse_args()

    if args.runs <= 0:
        raise ValueError("--runs must be greater than zero")
    
    with SessionLocal() as db:
        counts = get_dataset_counts(db)

        validate_dataset_counts(
            counts=counts,
            expected_fire_count=args.expected_fire_count,
        )

        print(json.dumps(counts,indent=2,))
        refresh_statistics(db)
        plot_exists = db.execute(
            text(
                """
                    SELECT EXISTS (
                        SELECT 1
                        FROM land_plots
                        WHERE plot_id = :plot_id
                    )
                """
            ),
            {
                "plot_id": args.plot_id,
            },
        ).scalar_one()

        if not plot_exists:
            raise ValueError(
                f"Land plot does not exist: "
                f"{args.plot_id}"
            )

        metadata = get_dataset_metadata(db)

        params = {
            "plot_id": args.plot_id,
            "source": "SYNTH_CANADA_FIRE",
        }

        count_result = benchmark_query(
            db=db,
            name="count_fire_perimeters",
            query=COUNT_QUERY,
            params={},
            runs=args.runs,
        )

        intersects_result = benchmark_query(
            db=db,
            name="spatial_intersects",
            query=INTERSECTS_QUERY,
            params=params,
            runs=args.runs,
        )

        exposure_result = benchmark_query(
            db=db,
            name="spatial_exposure",
            query=EXPOSURE_QUERY,
            params=params,
            runs=args.runs,
        )

        report = {
            "benchmark": (
                "day20_spatial_scale"
            ),
            "dataset_counts": counts,
            "benchmark_plot_id": (
                args.plot_id
            ),
            "database_metadata": (
                metadata
            ),
            "queries": [
                count_result,
                intersects_result,
                exposure_result,
            ],
        }

    args.report.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output = json.dumps(
        report,
        indent=2,
        ensure_ascii=False,
    )

    args.report.write_text(
        output,
        encoding="utf-8",
    )

    print(
        f"\nReport saved to:"
        f"{args.report}"
    )

    for result in report["queries"]:
        print(
            f"{result['query_name']}:"
            f"{result['median_execution_time_ms']}"
            "ms (median)"
        )

    if __name__ == "__main__":
        main()