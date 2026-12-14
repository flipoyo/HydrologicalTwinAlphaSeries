"""wire — the JSON shapes of the HTTP server, as pure functions.

Ring: L0. No FastAPI here: every function takes and returns plain Python
values, so the wire format is tested without a server. ``app.py`` only routes
requests through these functions and the client.

Request (``POST /mask/internal_values``)::

    {"polygon": <GeoJSON Polygon | MultiPolygon>, "polygon_crs": "EPSG:2154",
     "specs": [["WATBAL", "MB", "rain", "m3/j"], ...],
     "syear": 1990, "eyear": 2000, "area_name": "BONNET_test", "weighted": true}

The request never names a server path: ``output_dir`` / ``temp_dir`` are
chosen by the server (:func:`request_dirs`).
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from ..ht.client import InvalidStateError

_POLYGON_TYPES = ("Polygon", "MultiPolygon")
_BARE_NAME = re.compile(r"[A-Za-z0-9_.-]+")
_REQUEST_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{6}")

STATUS_REFUSED = 409
STATUS_UNUSABLE = 422
STATUS_DEFECT = 500


# --------------------------------------------------------------------- request


def polygon_from_geojson(geometry: Any) -> BaseGeometry:
    """A shapely Polygon / MultiPolygon from a GeoJSON geometry mapping."""
    if not isinstance(geometry, Mapping) or geometry.get("type") not in _POLYGON_TYPES:
        kind = geometry.get("type") if isinstance(geometry, Mapping) else type(geometry).__name__
        raise ValueError(f"'polygon' must be a GeoJSON Polygon or MultiPolygon, got {kind!r}")
    try:
        polygon = shape(geometry)
    except Exception as exc:  # shapely raises several types on malformed coordinates
        raise ValueError(f"'polygon' is not a valid GeoJSON geometry: {exc}") from exc
    if polygon.is_empty:
        raise ValueError("'polygon' is empty")
    return polygon


def specs_from_wire(specs: Any) -> List[Tuple[str, str, str, str]]:
    """``[[compartment, outtype, param, unit], ...]`` → a list of 4-tuples of str."""
    if not isinstance(specs, list) or not specs:
        raise ValueError("'specs' must be a non-empty list of [compartment, outtype, param, unit]")
    out = []
    for i, spec in enumerate(specs):
        if (
            not isinstance(spec, (list, tuple))
            or len(spec) != 4
            or not all(isinstance(part, str) and part for part in spec)
        ):
            raise ValueError(
                f"specs[{i}] must be 4 non-empty strings [compartment, outtype, param, unit], "
                f"got {spec!r}"
            )
        out.append(tuple(spec))
    return out


def is_bare_name(value: Any) -> bool:
    """A single path component: letters, digits, ``_ . -``, never ``..``."""
    return (
        isinstance(value, str)
        and bool(_BARE_NAME.fullmatch(value))
        and value not in (".", "..")
        and ".." not in value
    )


def _year(body: Mapping[str, Any], key: str) -> int:
    value = body.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"'{key}' must be an integer year, got {value!r}")
    return value


def mask_kwargs_from_wire(body: Any) -> Dict[str, Any]:
    """The keyword arguments of ``mask_internal_values`` a request asks for.

    Server-side keywords (``output_dir``, ``temp_dir``, ``write_geopackage``) are
    not read from the body: the server sets them.
    """
    if not isinstance(body, Mapping):
        raise ValueError("the request body must be a JSON object")
    crs = body.get("polygon_crs")
    if not isinstance(crs, str) or not crs:
        raise ValueError(f"'polygon_crs' must be a CRS string such as 'EPSG:2154', got {crs!r}")
    area_name = body.get("area_name")
    if not is_bare_name(area_name):
        raise ValueError(
            f"'area_name' must be a plain name (letters, digits, '_', '-', '.'), got {area_name!r}"
        )
    weighted = body.get("weighted", True)
    if not isinstance(weighted, bool):
        raise ValueError(f"'weighted' must be true or false, got {weighted!r}")
    return {
        "polygon": polygon_from_geojson(body.get("polygon")),
        "polygon_crs": crs,
        "specs": specs_from_wire(body.get("specs")),
        "syear": _year(body, "syear"),
        "eyear": _year(body, "eyear"),
        "area_name": area_name,
        "weighted": weighted,
    }


# --------------------------------------------------------------------- request folders


def new_request_id(now: Optional[datetime] = None) -> str:
    """``YYYYMMDDTHHMMSS-<6 hex>``: sortable by time, unique per request."""
    return f"{(now or datetime.now()):%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"


def is_request_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_REQUEST_ID.fullmatch(value))


def request_dirs(work_root: str | Path, request_id: str) -> Tuple[Path, Path]:
    """Create and return ``<work_root>/<request_id>/out`` and ``.../tmp``."""
    if not is_request_id(request_id):
        raise ValueError(f"not a request id: {request_id!r}")
    base = Path(work_root) / request_id
    out, tmp = base / "out", base / "tmp"
    out.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    return out, tmp


def safe_result_path(work_root: str | Path, request_id: str, filename: str) -> Optional[Path]:
    """``<work_root>/<request_id>/out/<filename>`` if both are bare names and it exists.

    ``None`` for a separator, ``..``, an unknown request or a missing file.
    """
    if not is_request_id(request_id) or not is_bare_name(filename):
        return None
    out = (Path(work_root) / request_id / "out").resolve()
    path = (out / filename).resolve()
    if path.parent != out or not path.is_file():
        return None
    return path


# --------------------------------------------------------------------- responses


def mask_response(result: Any, request_id: str, weighted: bool, version: str) -> Dict[str, Any]:
    """The JSON reply to a GeoPackage-mode ``mask_internal_values`` result."""
    gpkgs = [Path(p) for p in result.artefacts if str(p).endswith(".gpkg")]
    if len(gpkgs) != 1:
        raise RuntimeError(
            f"expected exactly one GeoPackage among the artefacts, got {len(gpkgs)}: "
            f"{[str(p) for p in result.artefacts]}"
        )
    gpkg = gpkgs[0]
    return {
        "request_id": request_id,
        "gpkg": {"filename": gpkg.name, "size_bytes": gpkg.stat().st_size},
        "entries": [
            {"compartment": entry.compartment, "layer_name": entry.layer_name}
            for entry in result.entries
        ],
        "weighted": weighted,
        "htas_version": version,
    }


def describe_response(description: Any) -> Dict[str, Any]:
    """The subset of a twin description the mask notebooks read."""
    return {
        "state": str(description.state),
        "compartments": [
            {
                "id_compartment": int(comp.id_compartment),
                "name": str(comp.name),
                "layers_gis_names": [str(name) for name in comp.layers_gis_names],
            }
            for comp in description.compartments
        ],
    }


def health_response(project_name: str, version: str) -> Dict[str, Any]:
    return {"status": "ready", "htas_version": version, "project_name": project_name}


def error_status(exc: BaseException) -> int:
    """409 refused (wrong twin state), 422 unusable request, 500 defect.

    The same three-way split as the command line's exit codes, re-stated here
    (``remote/`` does not import ``cli/``).
    """
    if isinstance(exc, InvalidStateError):
        return STATUS_REFUSED
    if isinstance(exc, (ValueError, KeyError, OSError)):
        # DetectionError and CRS / unit-family errors are ValueErrors.
        return STATUS_UNUSABLE
    return STATUS_DEFECT


def error_body(exc: BaseException) -> Dict[str, str]:
    message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
    return {"error_type": type(exc).__name__, "message": str(message)}


__all__ = [
    "STATUS_DEFECT",
    "STATUS_REFUSED",
    "STATUS_UNUSABLE",
    "describe_response",
    "error_body",
    "error_status",
    "health_response",
    "is_bare_name",
    "is_request_id",
    "mask_kwargs_from_wire",
    "mask_response",
    "new_request_id",
    "polygon_from_geojson",
    "request_dirs",
    "safe_result_path",
    "specs_from_wire",
]
