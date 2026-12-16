"""config — the ``htas-server.toml`` server file, and the one client built from it.

Ring: L0. The key names copy those of the ``htas`` project file so a user who
knows one knows the other, but the reader is our own: ``remote/`` never imports
``cli/``. Nothing here computes: it reads the file, checks it, and calls
:meth:`HydrologicalTwinClient.build`.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import ConfigGeometry, ConfigProject
from ..ht.client import HydrologicalTwinClient
from ..services.public import FileGeoProvider

DEFAULT_CONFIG_FILE = "htas-server.toml"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_TEMP_SUBDIR = "cache"

_REQUIRED_KEYS = ("project_name", "out_caw", "geometry_config", "start_year", "end_year")


@dataclass(frozen=True)
class ServerConfig:
    """Everything the server needs: the twin's inputs and where it listens."""

    project_name: str
    out_caw: str
    geometry_config: str
    start_year: int
    end_year: int
    work_root: str
    temp_directory: str = ""
    obs_dir: str = ""
    regime: str = "Transient"
    ids_compartments: Optional[List[int]] = None
    layers: Dict[str, str] = field(default_factory=dict)
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT


def _path(value: Any, base: Path) -> str:
    """An expanded path; a relative one is read from the config file's folder."""
    if value in (None, ""):
        return ""
    path = Path(str(value)).expanduser()
    return str(path if path.is_absolute() else (base / path).resolve())


def load_server_config(path: str | Path) -> ServerConfig:
    """Read and check ``htas-server.toml``; create the work root and the cache folder if absent.

    ``[server] temp_directory`` is where the twin keeps its decoded ``.npy``
    cache. It defaults to ``<work_root>/cache`` and is never the CaWaQS output
    directory: a served twin writes nothing under ``out_caw``.

    :raises FileNotFoundError: the file does not exist.
    :raises ValueError: a required key is missing or has the wrong type.
    """
    file = Path(path).expanduser()
    if not file.is_file():
        raise FileNotFoundError(f"server config not found: {file}")
    data = tomllib.loads(file.read_text(encoding="utf-8"))
    base = file.resolve().parent

    missing = [key for key in _REQUIRED_KEYS if data.get(key) in (None, "")]
    server = data.get("server", {})
    if not isinstance(server, dict):
        raise ValueError(f"{file}: [server] must be a table")
    if server.get("work_root") in (None, ""):
        missing.append("server.work_root")
    if missing:
        raise ValueError(f"{file}: missing required key(s): {', '.join(missing)}")

    for key in ("start_year", "end_year"):
        if not isinstance(data[key], int):
            raise ValueError(f"{file}: '{key}' must be an integer, got {data[key]!r}")
    layers = data.get("layers", {})
    if not isinstance(layers, dict):
        raise ValueError(f"{file}: [layers] must be a table of name = path")
    ids = data.get("ids_compartments")
    if ids is not None and not (isinstance(ids, list) and all(isinstance(i, int) for i in ids)):
        raise ValueError(f"{file}: 'ids_compartments' must be a list of integers, got {ids!r}")
    port = server.get("port", DEFAULT_PORT)
    if not isinstance(port, int):
        raise ValueError(f"{file}: 'server.port' must be an integer, got {port!r}")

    work_root = Path(_path(server["work_root"], base))
    work_root.mkdir(parents=True, exist_ok=True)

    out_caw = _path(data["out_caw"], base)
    temp_value = server.get("temp_directory")
    if temp_value in (None, ""):
        temp_directory = work_root / DEFAULT_TEMP_SUBDIR
    else:
        temp_directory = Path(_path(temp_value, base))
    out_caw_path = Path(out_caw).resolve()
    if temp_directory.resolve() == out_caw_path or out_caw_path in temp_directory.resolve().parents:
        raise ValueError(
            f"{file}: 'server.temp_directory' must not be inside 'out_caw' ({out_caw}): "
            "the server writes nothing under the CaWaQS outputs"
        )
    temp_directory.mkdir(parents=True, exist_ok=True)

    return ServerConfig(
        project_name=str(data["project_name"]),
        out_caw=out_caw,
        geometry_config=_path(data["geometry_config"], base),
        start_year=data["start_year"],
        end_year=data["end_year"],
        work_root=str(work_root),
        temp_directory=str(temp_directory),
        obs_dir=_path(data.get("obs_dir", ""), base),
        regime=str(data.get("regime", "Transient")),
        ids_compartments=list(ids) if ids is not None else None,
        layers={str(name): _path(p, base) for name, p in layers.items()},
        host=str(server.get("host", DEFAULT_HOST)),
        port=port,
    )


def build_client(cfg: ServerConfig) -> HydrologicalTwinClient:
    """Configure and load the one client the server keeps (the expensive part).

    :raises FileNotFoundError: the CaWaQS output directory or the geometry
        config does not exist.
    """
    if not Path(cfg.out_caw).is_dir():
        raise FileNotFoundError(f"CaWaQS output directory not found: {cfg.out_caw}")
    if not Path(cfg.geometry_config).is_file():
        raise FileNotFoundError(f"geometry config not found: {cfg.geometry_config}")

    config_geom = ConfigGeometry.fromJsonFile(cfg.geometry_config)
    config_proj = ConfigProject.fromDict({
        "json_path_geometries": cfg.geometry_config,
        "projectName": cfg.project_name,
        "cawOutDirectory": cfg.out_caw,
        "startSim": cfg.start_year,
        "endSim": cfg.end_year,
        "obsDirectory": cfg.obs_dir,
        "regime": cfg.regime,
    })
    metadata = {
        "project_name": cfg.project_name,
        "regime": cfg.regime,
        # every client operation reads the simulated years from the metadata
        "start_year": cfg.start_year,
        "end_year": cfg.end_year,
    }
    load: Dict[str, Any] = {"geo_provider": FileGeoProvider(cfg.layers)}
    if cfg.ids_compartments is not None:
        load["ids_compartments"] = cfg.ids_compartments
    return HydrologicalTwinClient.build(
        metadata,
        configure_kwargs={
            "config_geom": config_geom,
            "config_proj": config_proj,
            "out_caw_directory": cfg.out_caw,
            "obs_directory": cfg.obs_dir,
            # the .npy cache goes here, never into out_caw
            "temp_directory": cfg.temp_directory,
        },
        load_kwargs=load,
    )


__all__ = ["DEFAULT_CONFIG_FILE", "ServerConfig", "build_client", "load_server_config"]
