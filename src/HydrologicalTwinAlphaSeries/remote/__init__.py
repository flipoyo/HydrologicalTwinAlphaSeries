"""remote — the HTTP server, an L0 adapter ring beside ``cli/``.

Ring: L0. Like the ``htas`` command line, it only translates a request into one
call of the L1 client gate (:class:`HydrologicalTwinClient`) and the typed
result back into a response. It is **independent of** ``cli/``: neither imports
the other.

Import rule (checked by ``tests/unit/test_remote_layering.py``):

- modules under ``remote/`` import from HTAS only ``ht.client``, ``config``,
  ``services.public`` (for :class:`FileGeoProvider`), the package root and other
  ``remote/`` modules — never ``cli``, ``ht.developer``, ``domain`` or ``tools``;
- no module outside ``remote/`` imports it;
- this ``__init__`` imports no server library, so the package imports where
  FastAPI and uvicorn are absent. FastAPI is imported by ``app.py`` only,
  uvicorn by ``__main__.py`` only.

Start it with ``python -m HydrologicalTwinAlphaSeries.remote --config
htas-server.toml``. See ``docs/remote.md``.
"""

from __future__ import annotations

from .config import DEFAULT_CONFIG_FILE, ServerConfig, build_client, load_server_config

__all__ = ["DEFAULT_CONFIG_FILE", "ServerConfig", "build_client", "load_server_config"]
