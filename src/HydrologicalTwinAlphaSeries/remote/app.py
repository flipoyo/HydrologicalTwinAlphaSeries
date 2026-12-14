"""app — the FastAPI application around one preloaded client.

Ring: L0. Each route reads the request through ``wire``, makes **one** call of
the L1 client, and writes the typed result back through ``wire``. This is the
only module of HTAS that imports FastAPI.

Routes:

- ``GET /health`` — ``{status, htas_version, project_name}``;
- ``GET /describe`` — the twin state and, per compartment, ``id_compartment``,
  ``name``, ``layers_gis_names``;
- ``POST /mask/internal_values`` — ``mask_internal_values`` in GeoPackage mode,
  outputs written to ``<work_root>/<request_id>/out``;
- ``GET /files/{request_id}/{filename}`` — streams a file of that folder.

Errors carry ``{error_type, message}`` with status 409 (twin in the wrong
state), 422 (request cannot be served) or 500 (defect, traceback in the log).
Calls to the twin are serialised by one lock: it was not built for concurrent use.
"""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path
from typing import Any, Dict

from fastapi import Body, FastAPI
from fastapi.responses import FileResponse, JSONResponse

from .. import __version__
from . import wire

logger = logging.getLogger(__name__)

GPKG_MEDIA_TYPE = "application/geopackage+sqlite3"


def _error(exc: BaseException) -> JSONResponse:
    status = wire.error_status(exc)
    if status == wire.STATUS_DEFECT:
        logger.exception("defect while serving a request")
    else:
        logger.warning("request refused (%s): %s: %s", status, type(exc).__name__, exc)
    return JSONResponse(status_code=status, content=wire.error_body(exc))


def create_app(client: Any, work_root: str | Path, project_name: str) -> FastAPI:
    """The application around an already-built *client* (a fake one in tests)."""
    work_root = Path(work_root)
    work_root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    app = FastAPI(title="HydrologicalTwinAlphaSeries remote", version=__version__)

    # Plain ``def`` routes: FastAPI runs them in its thread pool, so a long
    # twin call never blocks the event loop; the lock keeps them one at a time.

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return wire.health_response(project_name, __version__)

    @app.get("/describe")
    def describe():
        try:
            with lock:
                description = client.describe()
            return wire.describe_response(description)
        except Exception as exc:
            return _error(exc)

    @app.post("/mask/internal_values")
    def mask_internal_values(body: Dict[str, Any] = Body(...)):
        request_dir = None
        try:
            kwargs = wire.mask_kwargs_from_wire(body)
            request_id = wire.new_request_id()
            out_dir, tmp_dir = wire.request_dirs(work_root, request_id)
            request_dir = out_dir.parent
            with lock:
                result = client.mask_internal_values(
                    **kwargs,
                    output_dir=str(out_dir),
                    temp_dir=str(tmp_dir),
                    write_geopackage=True,
                )
            response = wire.mask_response(result, request_id, kwargs["weighted"], __version__)
            logger.info(
                "mask_internal_values %s: %s (%d bytes)",
                request_id, response["gpkg"]["filename"], response["gpkg"]["size_bytes"],
            )
            return response
        except Exception as exc:
            if request_dir is not None:
                # No partial result is ever reported: drop what the call left.
                shutil.rmtree(request_dir, ignore_errors=True)
            return _error(exc)

    @app.get("/files/{request_id}/{filename}")
    def download(request_id: str, filename: str):
        path = wire.safe_result_path(work_root, request_id, filename)
        if path is None:
            return JSONResponse(
                status_code=404,
                content={"error_type": "NotFound", "message": f"no file {filename!r} for request {request_id!r}"},
            )
        media_type = GPKG_MEDIA_TYPE if path.suffix == ".gpkg" else "application/octet-stream"
        return FileResponse(path, media_type=media_type, filename=path.name)

    return app


__all__ = ["create_app"]
