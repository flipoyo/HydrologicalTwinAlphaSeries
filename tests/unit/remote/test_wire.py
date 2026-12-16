"""The wire format of the remote server: pure functions, no FastAPI."""

from __future__ import annotations

import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from shapely.geometry import MultiPolygon, box, mapping

from HydrologicalTwinAlphaSeries.ht.client import DetectionError, InvalidStateError
from HydrologicalTwinAlphaSeries.remote import wire

# --------------------------------------------------------------------- polygon


@pytest.mark.parametrize(
    "geometry",
    [box(0, 0, 10, 10), MultiPolygon([box(0, 0, 1, 1), box(5, 5, 6, 6)])],
    ids=["Polygon", "MultiPolygon"],
)
def test_polygon_round_trip(geometry):
    back = wire.polygon_from_geojson(mapping(geometry))
    assert back.geom_type == geometry.geom_type
    assert back.equals(geometry)


@pytest.mark.parametrize(
    "bad",
    [None, {"type": "Point", "coordinates": [0, 0]}, {"type": "Polygon", "coordinates": "x"},
     {"type": "Polygon", "coordinates": []}],
)
def test_polygon_rejects_non_polygons(bad):
    with pytest.raises(ValueError):
        wire.polygon_from_geojson(bad)


# --------------------------------------------------------------------- specs


def test_specs_become_four_tuples():
    specs = wire.specs_from_wire([["WATBAL", "MB", "rain", "m3/j"], ["HYD", "Q", "discharge", "m3/s"]])
    assert specs == [("WATBAL", "MB", "rain", "m3/j"), ("HYD", "Q", "discharge", "m3/s")]


@pytest.mark.parametrize(
    "bad",
    [[], None, "WATBAL", [["WATBAL", "MB", "rain"]], [["WATBAL", "MB", "rain", 3]],
     [["WATBAL", "MB", "", "m3/j"]]],
)
def test_specs_rejected(bad):
    with pytest.raises(ValueError):
        wire.specs_from_wire(bad)


# --------------------------------------------------------------------- whole request


def _body(**over):
    body = {
        "polygon": mapping(box(0, 0, 10, 10)),
        "polygon_crs": "EPSG:2154",
        "specs": [["WATBAL", "MB", "rain", "m3/j"]],
        "syear": 1990,
        "eyear": 2000,
        "area_name": "BONNET_test",
        "weighted": True,
    }
    body.update(over)
    return body


def test_mask_kwargs_from_wire():
    kwargs = wire.mask_kwargs_from_wire(_body())
    assert set(kwargs) == {"polygon", "polygon_crs", "specs", "syear", "eyear", "area_name", "weighted"}
    assert kwargs["specs"] == [("WATBAL", "MB", "rain", "m3/j")]


def test_mask_kwargs_ignore_server_paths():
    kwargs = wire.mask_kwargs_from_wire(_body(output_dir="/etc", temp_dir="/tmp", write_geopackage=False))
    assert "output_dir" not in kwargs and "temp_dir" not in kwargs and "write_geopackage" not in kwargs


@pytest.mark.parametrize(
    "over",
    [{"polygon_crs": ""}, {"syear": "1990"}, {"eyear": True}, {"weighted": "yes"},
     {"area_name": "../evil"}, {"area_name": "a/b"}, {"area_name": ""}],
)
def test_mask_kwargs_rejected(over):
    with pytest.raises(ValueError):
        wire.mask_kwargs_from_wire(_body(**over))


# --------------------------------------------------------------------- request ids and paths


def test_request_id_format():
    rid = wire.new_request_id(datetime(2026, 12, 15, 9, 30, 12))
    assert re.fullmatch(r"20261215T093012-[0-9a-f]{6}", rid)
    assert wire.is_request_id(rid)
    assert wire.new_request_id() != wire.new_request_id()


def test_request_dirs(tmp_path):
    rid = wire.new_request_id()
    out, tmp = wire.request_dirs(tmp_path, rid)
    assert out == tmp_path / rid / "out" and out.is_dir()
    assert tmp == tmp_path / rid / "tmp" and tmp.is_dir()
    with pytest.raises(ValueError):
        wire.request_dirs(tmp_path, "../x")


def test_safe_result_path(tmp_path):
    rid = wire.new_request_id()
    out, _ = wire.request_dirs(tmp_path, rid)
    (out / "a.gpkg").write_bytes(b"x")
    (tmp_path / "htas-server.toml").write_text("secret")
    assert wire.safe_result_path(tmp_path, rid, "a.gpkg") == (out / "a.gpkg").resolve()
    assert wire.safe_result_path(tmp_path, rid, "missing.gpkg") is None
    assert wire.safe_result_path(tmp_path, "20990101T000000-abcdef", "a.gpkg") is None


@pytest.mark.parametrize(
    "request_id, filename",
    [("RID", "../../htas-server.toml"), ("RID", ".."), ("RID", "sub/a.gpkg"),
     ("..", "htas-server.toml"), ("RID/..", "a.gpkg"), ("RID", "..\\a.gpkg")],
)
def test_safe_result_path_refuses_traversal(tmp_path, request_id, filename):
    rid = wire.new_request_id()
    out, _ = wire.request_dirs(tmp_path, rid)
    (out / "a.gpkg").write_bytes(b"x")
    (tmp_path / "htas-server.toml").write_text("secret")
    assert wire.safe_result_path(tmp_path, request_id.replace("RID", rid), filename) is None


# --------------------------------------------------------------------- responses


def test_mask_response(tmp_path):
    gpkg = tmp_path / "A_InternalValues_1990_2000.gpkg"
    gpkg.write_bytes(b"12345")
    result = SimpleNamespace(
        artefacts=[str(gpkg)],
        entries=[SimpleNamespace(compartment="WATBAL", layer_name="A_WATBAL_cells"),
                 SimpleNamespace(compartment="AQ", layer_name="A_AQ_cells")],
    )
    response = wire.mask_response(result, "RID", True, "9.9.9")
    assert response == {
        "request_id": "RID",
        "gpkg": {"filename": gpkg.name, "size_bytes": 5},
        "entries": [{"compartment": "WATBAL", "layer_name": "A_WATBAL_cells"},
                    {"compartment": "AQ", "layer_name": "A_AQ_cells"}],
        "weighted": True,
        "htas_version": "9.9.9",
    }


def test_mask_response_needs_one_gpkg():
    with pytest.raises(RuntimeError):
        wire.mask_response(SimpleNamespace(artefacts=["a.csv"], entries=[]), "RID", True, "1")


def test_describe_response():
    description = SimpleNamespace(
        state="READY",
        compartments=[SimpleNamespace(id_compartment=1, name="WATBAL", layers_gis_names=("L",),
                                      n_cells=4)],
    )
    assert wire.describe_response(description) == {
        "state": "READY",
        "compartments": [{"id_compartment": 1, "name": "WATBAL", "layers_gis_names": ["L"]}],
    }


@pytest.mark.parametrize(
    "exc, status",
    [(InvalidStateError("early"), 409), (ValueError("bad unit"), 422), (DetectionError("x"), 422),
     (KeyError("WATBAL"), 422), (FileNotFoundError("gone"), 422), (RuntimeError("bug"), 500),
     (ZeroDivisionError(), 500)],
)
def test_error_status(exc, status):
    assert wire.error_status(exc) == status


def test_error_body():
    assert wire.error_body(KeyError("WATBAL")) == {"error_type": "KeyError", "message": "WATBAL"}
    assert wire.error_body(ValueError("bad")) == {"error_type": "ValueError", "message": "bad"}
