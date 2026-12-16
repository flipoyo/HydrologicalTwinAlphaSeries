# `remote/` — the HTTP server

`remote/` serves **one preloaded** `HydrologicalTwinClient` over HTTP, so a
user on a laptop can send a polygon to the machine that holds the CaWaQS
outputs and get the extracted result back. The simulation outputs never leave
that machine; only the result file does.

Today it exposes one operation: `mask_internal_values` in GeoPackage mode.

> **Documentation lag.** Until this branch is merged,
> [api_capabilities.md](api_capabilities.md) and
> [canonical_monolith.md](canonical_monolith.md) still say that HTAS has no
> HTTP interface. This page is the reference for the server in the meantime.

## Where it sits

`remote/` is an **L0 adapter**, beside the `cli/` command line and
**independent of it**: both call the L1 client gate, neither imports the other.

```text
L0   cli/  (htas, htas-dev)      remote/  (HTTP)     two adapters, no edge between them
L1   ht/client/                                       the gate both call
L2   ht/developer/
L3   services/  (FileGeoProvider)
```

### Import rule

Checked by `tests/unit/test_remote_layering.py`:

- modules under `remote/` import from HTAS only `ht.client`, `config`,
  `services.public` (for `FileGeoProvider`), the package root and `remote/`
  itself — never `cli`, `ht.developer`, `domain` or `tools`;
- no module outside `remote/` imports it;
- `src/HydrologicalTwinAlphaSeries/remote/__init__.py` imports no server
  library, so HTAS imports where `FastAPI` and `uvicorn` are absent. `FastAPI`
  is imported by `src/HydrologicalTwinAlphaSeries/remote/app.py` only, and
  `uvicorn` by `src/HydrologicalTwinAlphaSeries/remote/__main__.py` only.

| Module | Role |
|---|---|
| `src/HydrologicalTwinAlphaSeries/remote/config.py` | reads `htas-server.toml` (`load_server_config`) and builds the client (`build_client`) |
| `src/HydrologicalTwinAlphaSeries/remote/wire.py` | the JSON shapes, as pure functions (no FastAPI) |
| `src/HydrologicalTwinAlphaSeries/remote/app.py` | `create_app`: the routes around an already-built client |
| `src/HydrologicalTwinAlphaSeries/remote/__main__.py` | the entry point: config, build, then serve |

## The config file

The server reads its own `htas-server.toml`. Its key names copy those of the
`htas` project file (`htas.toml`), but the reader is separate code: a change to
the command line's file does not affect the server.

```toml
project_name    = "SEINE_8C_BONNET"
out_caw         = "/data/OUTPUTS_SEINE_8C_BONNET"
obs_dir         = ""
geometry_config = "/data/config_geometries_CWV_SEINE_8C.json"
start_year      = 1958
end_year        = 2023
regime          = "Transient"
# ids_compartments = [1, 2, 3]   # optional; default: every compartment

[layers]
"WATBAL_RES1" = "/data/gis/watbal.shp"

[server]
work_root = "/data/remote_work"   # created if absent
host      = "127.0.0.1"           # default
port      = 8000                  # default
```

Required: `project_name`, `out_caw`, `geometry_config`, `start_year`,
`end_year` and `work_root`. A relative path is read from the folder of the
config file.

## Starting it

```bash
python -m HydrologicalTwinAlphaSeries.remote --config htas-server.toml
python -m HydrologicalTwinAlphaSeries.remote --config htas-server.toml --port 8001
```

The twin is configured and loaded **before** the socket opens. If that fails
(missing OUT_CAW directory, bad geometry config, unreadable layer), the error
is logged and the process exits with status 1.

The server needs `FastAPI` and `uvicorn`, which HTAS does not declare. In
CaWaQS-ViZ they come with the `server` pixi environment:

```text
pixi run -e server serve --config htas-server.toml
```

## Reaching it: the SSH tunnel

The server binds to `127.0.0.1` and has **no authentication**: the SSH tunnel
is the security boundary. From the laptop:

```text
ssh -N -L 8000:localhost:8000 <server>
```

then talk to `http://localhost:8000`.

## Endpoints

| Route | Answer |
|---|---|
| `GET /health` | `{"status": "ready", "htas_version", "project_name"}` |
| `GET /describe` | the twin `state` and, per compartment, `id_compartment`, `name`, `layers_gis_names` |
| `POST /mask/internal_values` | runs `mask_internal_values` in GeoPackage mode (below) |
| `GET /files/{request_id}/{filename}` | streams a result file |

### `POST /mask/internal_values`

```json
{
  "polygon": {"type": "MultiPolygon", "coordinates": []},
  "polygon_crs": "EPSG:2154",
  "specs": [["WATBAL", "MB", "rain", "m3/j"], ["HYD", "Q", "discharge", "m3/s"]],
  "syear": 1990, "eyear": 2000,
  "area_name": "BONNET_test",
  "weighted": true
}
```

The request never names a server path. The server forces
`write_geopackage=True` and writes into `<work_root>/<request_id>/out` (and
`.../tmp`); `area_name` must be a plain name, since it becomes part of the file
name. Calls to the twin run one at a time.

```json
{
  "request_id": "20261215T093012-a1b2c3",
  "gpkg": {"filename": "BONNET_test_InternalValues_1990_2000.gpkg", "size_bytes": 412345},
  "entries": [{"compartment": "WATBAL", "layer_name": "BONNET_test_WATBAL_cells"}],
  "weighted": true,
  "htas_version": "1.2.5"
}
```

`GET /files/{request_id}/{filename}` answers 404 when either part is not a
plain name (a separator, `..`) or the file does not exist in that request's
`out` folder.

### Errors

Every error body is `{"error_type": <class name>, "message": <text>}`.

| Raised by the call | Status | Meaning |
|---|---|---|
| `InvalidStateError` | 409 | the twin is in the wrong state |
| `ValueError` (with `DetectionError`, CRS and unit-family errors), `KeyError`, `OSError` | 422 | the request cannot be served |
| anything else | 500 | a defect; the traceback is in the server log |

A failed request leaves no folder behind.

## Tests

`tests/unit/remote/` tests the config reader, the wire format and the
application (the last one around a fake client, skipped where `FastAPI` is
absent). `tests/unit/test_remote_layering.py` enforces the import rule.
