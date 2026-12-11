# Tutorial 1 — Your first twin

*Created: 2026-12-11*

## Abstract — read this first

**What this document is.** A first run of HTAS on a CaWaQS test case: detect
what the outputs hold, build a twin from them, and describe it.

**Why it exists.** HydrologicalTwin is a systemic framework for the study of
socio-hydrological systems, and HTAS is its first implementation: the
scientific backend of CaWaQS-ViZ. Every other use case starts from a twin
that is built and loaded, so this is the first one to work.

**What you will find.** The commands alone, then what each one did: the
detection, the configuration, the layer provider, the build and the
description.

**Who it is for.** Anyone new to HTAS who has a CaWaQS output directory, or
who fetches the public test case.

**What you need to do with it.** Fetch the test case once, set
`CWAQS_FIXTURE_ROOT`, and run the *Getting started* block. This tutorial is
written on today's API; it will be rewritten when the hypercube API lands.

```mermaid
graph LR
    IDX["tutorials/README.md<br/>index"] --> T1["1 — first twin<br/>YOU ARE HERE"]
    FIX["test case<br/>CWAQS_FIXTURE_ROOT"] --> T1
    T1 --> REF["docs/api_examples.md<br/>the reference"]

    classDef here fill:#1565C0,color:#fff,stroke:#111,stroke-width:2px;
    class T1 here;
```

---

## Getting started

Fetch the test case as [tests/README.md](../tests/README.md) describes, and
set `CWAQS_FIXTURE_ROOT`. Then:

```python
import os
from pathlib import Path

from HydrologicalTwinAlphaSeries.config import ConfigGeometry, ConfigProject
from HydrologicalTwinAlphaSeries.ht.client import HydrologicalTwinClient
from HydrologicalTwinAlphaSeries.services.public import FileGeoProvider

root = Path(os.environ["CWAQS_FIXTURE_ROOT"])
out_caw = root / "cawaqs_simulation" / "OUTPUT"
geometry = out_caw / "PostProcessing" / "CONFIG" / "config_geometries_Testcase_4comp.json"
gis = root / "gis_data"

found = HydrologicalTwinClient.detect_from_out_caw(str(out_caw))
print(found["compartments"], found["s_year"], found["e_year"], found["regime"])

config_geom = ConfigGeometry.fromJsonFile(str(geometry))
config_proj = ConfigProject.fromDict(
    {
        "json_path_geometries": str(geometry),
        "projectName": "first_twin",
        "cawOutDirectory": str(out_caw),
        "startSim": 1970,
        "endSim": 1972,
        "obsDirectory": "",
        "regime": found["regime"],
    }
)
provider = FileGeoProvider(
    {
        "GRID_AQ": gis / "DATA_AQ" / "GRID_AQ.shp",
        "ELEM_MUSK": gis / "DATA_HYD" / "ELEM_MUSK.shp",
        "GRID_NSAT": gis / "DATA_NSAT" / "GRID_NSAT.shp",
        "LIEN_BU_METEO": gis / "DATA_SURF" / "LIEN_BU_METEO.shp",
        "OBS_AQ": gis / "DATA_OBS" / "OBS_AQ.shp",
        "OBS_HYD": gis / "DATA_OBS" / "OBS_HYD.shp",
    }
)

client = HydrologicalTwinClient.build(
    {"project_name": "first_twin", "start_year": 1970, "end_year": 1972},
    configure_kwargs={
        "config_geom": config_geom,
        "config_proj": config_proj,
        "out_caw_directory": str(out_caw),
        "obs_directory": "",
    },
    load_kwargs={"ids_compartments": list(config_geom.idCompartments), "geo_provider": provider},
)

print(client.is_ready())
description = client.describe()
print(description.state, description.n_compartments)
```

## 1. The explanation

**Detection.** `detect_from_out_caw` reads the output directory and returns
the compartments it finds (`AQ`, `HYD`, `WATBAL`, `NSAT`), the first and
last year, the regime (`Transient` or `Steady`) and a list of warnings,
under `found["warnings"]`. Its `e_year` is the highest year seen plus one, so
it differs from the `endSim` of 1972 below. It raises `DetectionError` when
the directory holds no CaWaQS output. The block uses its answer for the
regime only and sets the years by hand.

**Configuration.** `ConfigGeometry` reads the geometry file that says which
compartments the project has. `ConfigProject` holds the project's name, its
output directory, its years and its regime. The client takes both in
`configure_kwargs`, with the output directory and the observation directory
(empty here: the test case has no observations).

**The layer provider.** The twin needs the GIS layers of the compartments,
and asks a provider for them by name. `FileGeoProvider` reads each layer
from the file you map to its name, with geopandas, so no QGIS is involved.

**The build.** `HydrologicalTwinClient.build` creates the client, configures
it and loads the compartments in one call. The metadata's `start_year` and
`end_year` are required: the client operations of the next tutorials read
the simulated period from them. `is_ready()` is true once the twin is
loaded.

**The description.** `describe()` returns the twin's state, the number of
compartments it holds and a catalog of what each compartment can supply.
Nothing is computed yet: the next tutorials ask the client for a budget,
a regime and maps.

Where next: [API examples](../docs/api_examples.md) for one client operation
and the developer verbs, and [API capabilities](../docs/api_capabilities.md)
for the full list.
