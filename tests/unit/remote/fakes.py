"""A fake client for the remote server tests: no CaWaQS data needed.

``FakeClient.mask_internal_values`` behaves like the real GeoPackage mode on a
tiny two-cell mesh: it writes ``<output_dir>/<area>_InternalValues_<syear>_<eyear>.gpkg``
with one ``cells_<compartment>`` layer per compartment named in ``specs``, and
returns a :class:`MaskInternalValuesResult` whose entries hold the same cells.

The cawaqsviz laptop-client tests load this file by path, so it imports only
HTAS and its dependencies.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import geopandas as gpd
from shapely.geometry import box

from HydrologicalTwinAlphaSeries.ht.client import CompartmentCellsEntry, MaskInternalValuesResult

CRS = "EPSG:2154"
# Two 1 km cells side by side; the test polygon covers the first one and half of the second.
CELLS = [box(0, 0, 1000, 1000), box(1000, 0, 2000, 1000)]
POLYGON = box(0, 0, 1500, 1000)


def cells_gdf(polygon, polygon_crs: str, weighted: bool) -> gpd.GeoDataFrame:
    mesh = gpd.GeoDataFrame({"cell_id": [1, 2]}, geometry=CELLS, crs=CRS)
    if polygon_crs != CRS:
        raise ValueError(f"fake mesh is in {CRS}, polygon is in {polygon_crs}")
    mesh = mesh[mesh.intersects(polygon)].copy()
    if weighted:
        clipped = mesh.geometry.intersection(polygon)
        mesh["weight"] = clipped.area / mesh.geometry.area
        mesh = mesh.set_geometry(clipped)
    return mesh.reset_index(drop=True)


class FakeClient:
    """Records each call; raises ``raises`` from the mask call when set."""

    def __init__(self, raises: Optional[BaseException] = None) -> None:
        self.raises = raises
        self.calls: List[Dict[str, Any]] = []

    def describe(self):
        return SimpleNamespace(
            state="READY",
            compartments=[
                SimpleNamespace(id_compartment=1, name="WATBAL", layers_gis_names=["WATBAL_RES1"]),
                SimpleNamespace(id_compartment=3, name="AQ", layers_gis_names=["AQ_L1", "AQ_L2"]),
            ],
        )

    def mask_internal_values(self, *, polygon, polygon_crs, specs, syear, eyear, output_dir,
                             temp_dir, area_name, write_geopackage=False, weighted=True):
        self.calls.append(dict(
            polygon=polygon, polygon_crs=polygon_crs, specs=specs, syear=syear, eyear=eyear,
            output_dir=output_dir, temp_dir=temp_dir, area_name=area_name,
            write_geopackage=write_geopackage, weighted=weighted,
        ))
        if self.raises is not None:
            # A real call may have started writing before it failed.
            os.makedirs(output_dir, exist_ok=True)
            raise self.raises
        compartments = list(dict.fromkeys(spec[0] for spec in specs))
        gpkg = os.path.join(output_dir, f"{area_name}_InternalValues_{syear}_{eyear}.gpkg")
        entries = []
        for comp in compartments:
            gdf = cells_gdf(polygon, polygon_crs, weighted)
            gdf.to_file(gpkg, layer=f"cells_{comp}", driver="GPKG")
            entries.append(CompartmentCellsEntry(comp, gdf, f"{area_name}_{comp}_cells"))
        return MaskInternalValuesResult(
            entries=entries,
            artefacts=[gpkg],
            polygon_total_paths={} if weighted else None,
        )
