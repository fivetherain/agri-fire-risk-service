
import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from scripts.clean_cnfdb import clean_cnfdb

def make_raw_frame(
    *,
    crs: str = "EPSG:4326",
) -> gpd.GeoDataFrame:
    polygon = Polygon(
        [
            (0, 0),
            (1000, 0),
            (1000, 1000),
            (0, 1000),
            (0, 0),
        ]
    )

    return gpd.GeoDataFrame(
        {
            "CFS_REF_ID": [
                "TEST_FIRE_001"
            ],
            "FIRENAME": [
                "Test Fire"
            ],
            "YEAR": [
                2020
            ],
            "CALC_HA": [
                100.0
            ],
        },
        geometry=[polygon],
        crs=crs,
    )

def test_clean_cnfdb_rejects_missing_required_column():
    source = make_raw_frame()

    source = source.drop(columns=["CFS_REF_ID"])

    with pytest.raises(
        ValueError,
        match="Missing required columns",
    ):
        clean_cnfdb(source)

def test_clean_cnfdb_normalizes_crs_to_4326():
    source = make_raw_frame(crs="EPSG:3857",)
    cleaned, report = clean_cnfdb(source)

    assert cleaned.crs is not None
    assert cleaned.crs.to_epsg() == 4326

    assert report["source_crs"] == "EPSG:3857"
    assert report["target_crs"] == "EPSG:4326"

def test_clean_cnfdb_repairs_invalid_geometry():
    invalid_polygon = Polygon(
        [
            (0, 0),
            (1, 1),
            (1, 0),
            (0, 1),
            (0, 0),
        ]
    )

    assert not invalid_polygon.is_valid

    source = gpd.GeoDataFrame(
            {
                "CFS_REF_ID": [
                    "TEST_INVALID_001"
                ],
                "FIRENAME": [
                    "Invalid Fire"
                ],
                "YEAR": [
                    2020
                ],
                "CALC_HA": [
                    50.0
                ],
            },
            geometry=[
                invalid_polygon
            ],
            crs="EPSG:4326",
        )

    cleaned, report = clean_cnfdb(source)

    assert len(cleaned) == 1
    assert cleaned.geometry.is_valid.all()

    assert (
        report["invalid_geometry_repaired"] == 1
    )
