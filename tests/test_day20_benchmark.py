import pytest

from scripts.day20_scale_benchmark import (
    collect_plan_nodes,
    summarize_explain,
    validate_dataset_counts,
)

def test_collect_plan_nodes_recursively():
    plan = {
        "Node Type": "Nested Loop",
        "Actual Rows": 20,
        "Plans": [
            {
                "Node Type": "Index Scan",
                "Relation Name": (
                    "land_plots"
                ),
            },
            {
                "Node Type": (
                    "Bitmap Heap Scan"
                ),
                "Relation Name": (
                    "fire_perimeters"
                ),
                "Plans": [
                    {
                        "Node Type": (
                            "Bitmap Index Scan"
                        ),
                        "Index Name": (
                            "idx_fire_geom"
                        ),
                    },
                ],
            },
        ],
    }

    nodes = collect_plan_nodes(
        plan
    )

    node_types = [
        node["node_type"]
        for node in nodes
    ]

    assert node_types == [
        "Nested Loop",
        "Index Scan",
        "Bitmap Heap Scan",
        "Bitmap Index Scan",
    ]

def test_summarize_explain_extracts_metrics():
    explain = {
        "Plan": {
            "Node Type": "Seq Scan",
            "Relation Name": (
                "fire_perimeters"
            ),
            "Plan Rows": 100,
            "Actual Rows": 120,
            "Actual Loops": 1,
            "Shared Hit Blocks": 10,
            "Shared Read Blocks": 3,
        },
        "Planning Time": 0.5,
        "Execution Time": 2.5,
    }

    summary = summarize_explain(
        explain
    )

    assert (
        summary["planning_time_ms"]
        == 0.5
    )

    assert (
        summary["execution_time_ms"]
        == 2.5
    )

    assert summary["actual_rows"] == 120

    assert (
        summary["shared_hit_blocks"]
        == 10
    )

    assert (
        summary["shared_read_blocks"]
        == 3
    )

    assert len(
        summary["scan_nodes"]
    ) == 1

    assert (
        summary["scan_nodes"][0][
            "node_type"
        ]
        == "Seq Scan"
    )

def test_validate_dataset_counts_accepts_expected_counts():
    counts = {
        "synthetic_land_plots": 10000,
        "synthetic_fire_perimeters": 50000,
    }

    validate_dataset_counts(
        counts=counts,
        expected_fire_count=50000,
    )

def test_validate_dataset_count_rejects_wrong_fire_count():
    counts = {
        "synthetic_land_plots": 10000,
        "synthetic_fire_perimeters": 30000,
    }

    with pytest.raises(
        ValueError,
        match="Expected 50000",
    ):
        validate_dataset_counts(
            counts=counts,
            expected_fire_count=50000,
        )