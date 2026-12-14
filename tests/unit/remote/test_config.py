"""The ``htas-server.toml`` reader of the remote server."""

from __future__ import annotations

import pytest

from HydrologicalTwinAlphaSeries.remote import ServerConfig, build_client, load_server_config
from HydrologicalTwinAlphaSeries.services.public import FileGeoProvider

MINIMAL = """\
project_name    = "TEST"
out_caw         = "/data/OUT_CAW"
geometry_config = "/data/geom.json"
start_year      = 1990
end_year        = 2000

[server]
work_root = "work"
"""


def _write(tmp_path, text):
    path = tmp_path / "htas-server.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_minimal_config_parses_with_defaults(tmp_path):
    cfg = load_server_config(_write(tmp_path, MINIMAL))
    assert isinstance(cfg, ServerConfig)
    assert cfg.project_name == "TEST"
    assert cfg.out_caw == "/data/OUT_CAW"
    assert (cfg.start_year, cfg.end_year) == (1990, 2000)
    # [server] defaults
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 8000
    # optional keys
    assert cfg.obs_dir == ""
    assert cfg.regime == "Transient"
    assert cfg.ids_compartments is None
    assert cfg.layers == {}


def test_relative_work_root_is_created_beside_the_file(tmp_path):
    cfg = load_server_config(_write(tmp_path, MINIMAL))
    assert cfg.work_root == str((tmp_path / "work").resolve())
    assert (tmp_path / "work").is_dir()


def test_full_config(tmp_path):
    text = MINIMAL.replace("[server]", 'ids_compartments = [1, 3]\nregime = "Steady"\n\n'
                           '[layers]\n"WATBAL_RES1" = "gis/watbal.shp"\n\n[server]')
    text += 'host = "0.0.0.0"\nport = 8123\n'
    cfg = load_server_config(_write(tmp_path, text))
    assert cfg.ids_compartments == [1, 3]
    assert cfg.regime == "Steady"
    assert cfg.layers == {"WATBAL_RES1": str((tmp_path / "gis" / "watbal.shp").resolve())}
    assert (cfg.host, cfg.port) == ("0.0.0.0", 8123)


@pytest.mark.parametrize(
    "key", ["project_name", "out_caw", "geometry_config", "start_year", "end_year"]
)
def test_missing_key_is_a_clear_value_error(tmp_path, key):
    text = "\n".join(line for line in MINIMAL.splitlines() if not line.startswith(key))
    with pytest.raises(ValueError, match=key):
        load_server_config(_write(tmp_path, text))


def test_missing_work_root(tmp_path):
    text = MINIMAL.replace('work_root = "work"', "")
    with pytest.raises(ValueError, match="server.work_root"):
        load_server_config(_write(tmp_path, text))


@pytest.mark.parametrize(
    "old, new",
    [("start_year      = 1990", 'start_year = "1990"'),
     ('work_root = "work"', 'work_root = "work"\nport = "8000"'),
     ("end_year        = 2000", "end_year = 2000\nids_compartments = 1")],
)
def test_wrong_types(tmp_path, old, new):
    with pytest.raises(ValueError):
        load_server_config(_write(tmp_path, MINIMAL.replace(old, new)))


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_server_config(tmp_path / "nope.toml")


def test_build_client_refuses_missing_out_caw(tmp_path):
    cfg = load_server_config(_write(tmp_path, MINIMAL))
    with pytest.raises(FileNotFoundError, match="CaWaQS output directory"):
        build_client(cfg)


def test_file_geo_provider_interface_is_the_one_used():
    # remote/ builds a FileGeoProvider from the [layers] table: a change to its
    # interface shows up here.
    provider = FileGeoProvider({"A": "/nowhere/a.shp"})
    assert provider.layer_names == ["A"]
    assert callable(provider.get_layer)
