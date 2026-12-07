import geopandas as gpd
import pytest
from geoalchemy2.elements import WKTElement
from shapely.geometry import Polygon

from app.models.fire_perimeter import FirePerimeter
import scripts.load_cnfdb_copy as copy_loader

def make_clean_frame(
    source: str,
) -> gpd.GeoDataFrame:
    first = Polygon(
        [
            (-106.0, 52.0),
            (-105.9, 52.0),
            (-105.9, 52.1),
            (-106.0, 52.1),
            (-106.0, 52.0),
        ]
    )

    second = Polygon(
        [
            (-105.8, 52.0),
            (-105.7, 52.0),
            (-105.7, 52.1),
            (-105.8, 52.1),
            (-105.8, 52.0),
        ]
    )

    return gpd.GeoDataFrame(
        {
            "source": [
                source,
                source,
            ],
            "event_id": [
                "FIRE_001",
                "FIRE_002",
            ],
            "name": [
                "First Fire",
                "Second Fire",
            ],
            "year": [
                2020,
                2021,
            ],
            "area_ha": [
                100.0,
                200.0,
            ],
        },
        geometry=[
            first,
            second,
        ],
        crs="EPSG:4326",
    )

def clear_source(
    db,
    source: str,
) -> None:
    (
        db.query(FirePerimeter)
        .filter(FirePerimeter.source == source)
        .delete(
            synchronize_session=False
        )
    )

    db.commit()

def test_copy_loader_reports_successful_load_count(
    db,
):
    source_name = "TEST_DAY19_LOAD"

    clear_source(
        db,
        source_name,
    )

    frame = make_clean_frame(
        source=source_name,
    )

    try:
        report = (
            copy_loader.load_with_copy(
                db=db,
                frame=frame,
                replace_source=False,
            )
        )

        persisted_count = (
            db.query(FirePerimeter)
            .filter(FirePerimeter.source == source_name)
            .count()
        )

        assert report["row_read"] == 2
        assert report["copied_to_staging"] == 2
        assert report["inserted"] == 2
        assert report["updated"] == 0
        assert report["skipped"] == 0
        assert report["rejected"] == 0
        assert report["merged"] == 2
        assert persisted_count == 2

    finally:
        clear_source(
            db,
            source_name,
        )

def test_copy_loader_is_idempotent(
    db,
):
    source_name = (
        "TEST_DAY19_IDEMPOTENT"
    )

    clear_source(
        db,
        source_name,
    )

    frame = make_clean_frame(
        source=source_name,
    )

    try:
        first_report = (
            copy_loader.load_with_copy(
                db=db,
                frame=frame,
                replace_source=False,
            )
        )

        second_report = (
            copy_loader.load_with_copy(
                db=db,
                frame=frame,
                replace_source=False,
            )
        )

        persisted_count = (
            db.query(FirePerimeter)
            .filter(
                FirePerimeter.source == source_name
            )
            .count()
        )

        assert first_report["inserted"] == 2
        assert second_report["inserted"] == 2
        assert second_report["updated"] == 0
        assert second_report["skipped"] == 2
        assert second_report["merged"] == 0
        assert persisted_count == 2

    finally:
        clear_source(
            db,
            source_name,
        )

def test_copy_loader_rejects_invalid_geometry(
    db,
):
    source_name = (
        "TEST_DAY19_INVALID"
    )

    clear_source(
        db,
        source_name,
    )

    invalid_polygon = Polygon(
        [
            (0, 0),
            (1, 1),
            (1, 0),
            (0, 1),
            (0, 0),
        ]
    )

    valid_polygon = Polygon(
        [
            (2, 2),
            (3, 2),
            (3, 3),
            (2, 3),
            (2, 2),
        ]
    )

    frame = gpd.GeoDataFrame(
        {
            "source": [
                source_name,
                source_name,
            ],
            "event_id": [
                "INVALID_001",
                "VALID_001",
            ],
            "name": [
                "Invalid Fire",
                "Valid Fire",
            ],
            "year": [
                2020,
                2020,
            ],
            "area_ha": [
                10.0,
                20.0,
            ],
        },
        geometry=[
            invalid_polygon,
            valid_polygon,
        ],
        crs="EPSG:4326",
    )

    try:
        report = (
            copy_loader.load_with_copy(
                db=db,
                frame=frame,
                replace_source=False,
            )
        )

        persisted_count = (
            db.query(FirePerimeter)
            .filter(
                FirePerimeter.source
                == source_name
            )
            .count()
        )

        assert report["rows_read"] == 2

        assert report["rejected"] == 1
        assert report["inserted"] == 1
        assert report["merged"] == 1

        assert persisted_count == 1

        assert (
            report["rejection_reasons"]
            ["geometry is invalid"]
            == 1
        )

    finally:
        clear_source(
            db,
            source_name,
        )

def test_read_input_rejects_missing_required_field(
    tmp_path,
):
    polygon = Polygon(
        [
            (-106.0, 52.0),
            (-105.9, 52.0),
            (-105.9, 52.1),
            (-106.0, 52.1),
            (-106.0, 52.0),
        ]
    )

    frame = gpd.GeoDataFrame(
        {
            "source": ["TEST_DAY19"],
            "event_id": ["FIRE_001"],
            "name": ["Test Fire"],
            "year": [2020],
        },
        geometry=[polygon],
        crs="EPSG:4326",
    )

    path = (
        tmp_path,
        / "missing_area.gpkg"
    )

    frame.to_file(
        path,
        layer="fire_perimeters",
        driver="GPKG",
        engine="pyogrio",
        index=False,
    )

    with pytest.raises(
        ValueError,
        match="Missing required columns",
    ):
        copy_loader.read_input(path)

def test_read_input_rejects_non_4326_crs(
    tmp_path,
):
    polygon = Polygon(
        [
            (0, 0),
            (1000, 0),
            (1000, 1000),
            (0, 1000),
            (0, 0),
        ]
    )

    frame = gpd.GeoDataFrame(
        {
            "source": [
                "TEST_DAY19"
            ],
            "event_id": [
                "FIRE_001"
            ],
            "name": [
                "Wrong CRS Fire"
            ],
            "year": [
                2020
            ],
            "area_ha": [
                100.0
            ],
        },
        geometry=[polygon],
        crs="EPSG:3857",
    )

    path = (
        tmp_path
        / "wrong_crs.gpkg"
    )

    frame.to_file(
        path,
        layer="fire_perimeters",
        driver="GPKG",
        engine="pyogrio",
        index=False,
    )

     with pytest.raises(
        ValueError,
        match=(
            "Input dataset must use "
            "EPSG: 4326"
        ),
    ):
        copy_loader.read_input(path)

def test_copy_loader_rolls_back_on_merge_failure(
    db,
    monkeypatch,
):
    source_name = (
        "TEST_DAY19_ROLLBACK"
    )

    clear_source(
        db,
        source_name,
    )

    existing = FirePerimeter(
        source=source_name,
        event_id="OLD_FIRE",
        name="Exisintg Fire",
        year=2019,
        area_ha=5.0,
        geom=WKTElement(
            (
                "POLYGON(("
                "0 0,"
                "1 0,"
                "1 1,"
                "0 1,"
                "0 0"
                "))"
            ),
            srid=4326,
        ),
    )

    db.add(existing)
    db.commit()

    frame = make_clean_frame(
        source=source_name,
    )

    def fail_merge(db):
        raise RuntimeError(
            "simulated merge failure"
        )
    monkeypatch.setattr(
        copy_loader,
        "merge_staging",
        fail_merge,
    )
    with pytest.raises(
        RuntimeError,
        match="simulated merge failure",
    ):
        copy_loader.load_with_copy(
            db=db,
            frame=frame,
            replace_source=True,
        )

    persisted_rows = (
        db.query(FirePerimeter)
        .filter(
            FirePerimeter.source
            == source_name
        )
        .all()
    )

    assert len(persisted_rows) == 1
    assert (
        persisted_rows[0].event_id
        == "OLD_FIRE"
    )
    assert (
        persisted_rows[0].name
        == "Existing Fire"
    )

    finally:
        clear_source(
            db,
            source_name,
        )
