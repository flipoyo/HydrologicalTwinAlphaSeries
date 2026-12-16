# `remote/` — the HTTP server

`remote/` serves **one preloaded** `HydrologicalTwinClient` over HTTP, so a
user on a laptop can send a polygon to the machine that holds the CaWaQS
outputs and get the extracted result back. The simulation outputs never leave
that machine; only the result file does.

Today it exposes one operation: `mask_internal_values` in GeoPackage mode.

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
work_root      = "/home/<login>/twin/<account>/remote_work"  # created if absent
temp_directory = "/data/twin/<account>/htas_cache"           # default <work_root>/cache
host           = "127.0.0.1"                                 # default
port           = 8000                                        # default
```

Required: `project_name`, `out_caw`, `geometry_config`, `start_year`,
`end_year` and `work_root`. A relative path is read from the folder of the
config file.

`temp_directory` is where the twin keeps the `.npy` files it decodes from the
CaWaQS binaries. It defaults to `<work_root>/cache` and may not be `out_caw`
or a folder inside it: **the server writes nothing under the CaWaQS outputs**,
so a restored release stays as it was restored.

## Where the server writes on a host

On a host administered by adminSys, each twin has three places (one per
`<account>`, the twin's account):

| Place | Holds | The server's files there |
|---|---|---|
| `/var/twin/<account>` | sensitive data | nothing: the server reads no sensitive data |
| `/data/twin/<account>` | development data and the published `.bin` | `out_caw` (read only), the geometry and GIS layers (read only), `temp_directory` (the `.npy` cache, derived from the `.bin`) |
| `/home/<login>/twin/<account>` | the twin's answer to a person | `work_root`: each request's `<request_id>/out/*.gpkg` and `<request_id>/tmp` |

The GeoPackage is the answer to the person who asked, so `work_root` is in
that person's place. In the proof of concept one person runs the server for
themselves, so `<login>` is that person. `htas-server.toml` may sit in either
`/data/twin/<account>` or the person's place: it holds no secret.

## Starting it

```bash
python -m HydrologicalTwinAlphaSeries.remote --config htas-server.toml
python -m HydrologicalTwinAlphaSeries.remote --config htas-server.toml --port 8001
```

The twin is configured and loaded **before** the socket opens. If that fails
(missing OUT_CAW directory, bad geometry config, unreadable layer), the error
is logged and the process exits with status 1.

The server needs `FastAPI` and `uvicorn`. HTAS declares them in its `server`
pixi environment (and in the `server` extra of `pyproject.toml`), so nothing is
installed by hand:

```text
pixi run serve --config htas-server.toml
```

The serve task lives in the `server` environment, so pixi runs it there.
CaWaQS-ViZ has its own `server` environment with the same task.

## Reaching it: the SSH tunnel

The server binds to `127.0.0.1` and has **no authentication**: the SSH tunnel
is the security boundary. From the laptop:

```text
ssh -N -L 8000:localhost:8000 <server>
```

then talk to `http://localhost:8000`.

### Who may call it

Binding `127.0.0.1` keeps the server off the network, but on a host shared by
several twins and levels **any local account can reach the port**. For the
proof of concept (step 0 of the road to HTBS) this is **accepted**: the hosts
are HTB1 and MOLO1, their accounts are known, and the served outputs are not
sensitive data. Before a host serves a twin to people of different levels,
the server must bind a Unix socket that only the twin's groups can open, or
authenticate its callers; that choice is made with the levels of the host,
not here.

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
  "htas_version": "1.3.0"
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
absent; `pixi run -e server test` runs it). `tests/unit/test_remote_layering.py` enforces the import rule.
