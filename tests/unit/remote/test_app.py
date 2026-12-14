"""The remote server's routes, around a fake client (no CaWaQS data).

Skipped where FastAPI (and httpx, which its test client needs) is absent, as in
the HTAS pixi environment; it runs in the cawaqsviz ``server`` environment.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

import geopandas as gpd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from shapely.geometry import mapping  # noqa: E402

from HydrologicalTwinAlphaSeries import __version__  # noqa: E402
from HydrologicalTwinAlphaSeries.ht.client import InvalidStateError  # noqa: E402
from HydrologicalTwinAlphaSeries.remote.app import create_app  # noqa: E402

from .fakes import CRS, POLYGON, FakeClient  # noqa: E402


def _body(**over):
    body = {
        "polygon": mapping(POLYGON),
        "polygon_crs": CRS,
        "specs": [["WATBAL", "MB", "rain", "m3/j"], ["AQ", "MB", "recharge", "m3/j"]],
        "syear": 1990,
        "eyear": 2000,
        "area_name": "BONNET_test",
        "weighted": True,
    }
    body.update(over)
    return body


@pytest.fixture
def fake():
    return FakeClient()


@pytest.fixture
def http(fake, tmp_path):
    return TestClient(create_app(fake, tmp_path / "work", "TEST_PROJECT"))


def test_health(http):
    response = http.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "htas_version": __version__, "project_name": "TEST_PROJECT"}


def test_describe(http):
    response = http.get("/describe")
    assert response.status_code == 200
    assert response.json() == {
        "state": "READY",
        "compartments": [
            {"id_compartment": 1, "name": "WATBAL", "layers_gis_names": ["WATBAL_RES1"]},
            {"id_compartment": 3, "name": "AQ", "layers_gis_names": ["AQ_L1", "AQ_L2"]},
        ],
    }


def test_mask_internal_values(http, fake, tmp_path):
    response = http.post("/mask/internal_values", json=_body())
    assert response.status_code == 200, response.text
    data = response.json()
    rid = data["request_id"]
    out = tmp_path / "work" / rid / "out"

    # The server chose the folders and forced GeoPackage mode.
    (call,) = fake.calls
    assert call["write_geopackage"] is True
    assert Path(call["output_dir"]) == out
    assert Path(call["temp_dir"]) == tmp_path / "work" / rid / "tmp"
    assert call["specs"] == [("WATBAL", "MB", "rain", "m3/j"), ("AQ", "MB", "recharge", "m3/j")]
    assert call["polygon"].equals(POLYGON)
    assert call["weighted"] is True

    gpkgs = list(out.glob("*.gpkg"))
    assert [p.name for p in gpkgs] == [data["gpkg"]["filename"]]
    assert data["gpkg"]["size_bytes"] == gpkgs[0].stat().st_size
    assert data["entries"] == [
        {"compartment": "WATBAL", "layer_name": "BONNET_test_WATBAL_cells"},
        {"compartment": "AQ", "layer_name": "BONNET_test_AQ_cells"},
    ]
    assert data["weighted"] is True
    assert data["htas_version"] == __version__


def test_body_cannot_choose_server_paths(http, fake, tmp_path):
    response = http.post(
        "/mask/internal_values",
        json=_body(output_dir=str(tmp_path / "evil"), temp_dir="/tmp", write_geopackage=False),
    )
    assert response.status_code == 200
    assert fake.calls[0]["write_geopackage"] is True
    assert Path(fake.calls[0]["output_dir"]).is_relative_to(tmp_path / "work")
    assert not (tmp_path / "evil").exists()


def test_download(http, tmp_path):
    data = http.post("/mask/internal_values", json=_body()).json()
    response = http.get(f"/files/{data['request_id']}/{data['gpkg']['filename']}")
    assert response.status_code == 200
    assert len(response.content) == data["gpkg"]["size_bytes"]
    local = tmp_path / "copy.gpkg"
    local.write_bytes(response.content)
    cells = gpd.read_file(local, layer="cells_WATBAL")
    assert list(cells["cell_id"]) == [1, 2]


@pytest.mark.parametrize(
    "path",
    ["..%2F..%2Fhtas-server.toml", "..", "%2E%2E", "nope.gpkg"],
)
def test_download_refuses_traversal_and_unknown(http, tmp_path, path):
    (tmp_path / "work" / "htas-server.toml").write_text("secret")
    data = http.post("/mask/internal_values", json=_body()).json()
    response = http.get(f"/files/{data['request_id']}/{path}")
    assert response.status_code == 404
    assert b"secret" not in response.content


def test_download_unknown_request(http):
    assert http.get("/files/20990101T000000-abcdef/x.gpkg").status_code == 404
    assert http.get("/files/..%2F/x.gpkg").status_code == 404


@pytest.mark.parametrize(
    "exc, status",
    [(InvalidStateError("twin not loaded"), 409),
     (ValueError("unit 'm' is not volumetric"), 422),
     (KeyError("WATBAL"), 422),
     (FileNotFoundError("binary missing"), 422),
     (RuntimeError("bug"), 500)],
)
def test_error_mapping(tmp_path, exc, status):
    http = TestClient(create_app(FakeClient(raises=exc), tmp_path / "work", "P"))
    response = http.post("/mask/internal_values", json=_body())
    assert response.status_code == status
    assert response.json()["error_type"] == type(exc).__name__
    assert response.json()["message"]
    # No partial result is left behind.
    assert list((tmp_path / "work").iterdir()) == []


def test_bad_request_is_422_and_never_calls_the_twin(http, fake):
    response = http.post("/mask/internal_values", json=_body(specs=[["WATBAL", "MB"]]))
    assert response.status_code == 422
    assert response.json()["error_type"] == "ValueError"
    assert fake.calls == []
