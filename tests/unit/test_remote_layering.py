"""The import rule of the ``remote/`` L0 adapter (see ``docs/remote.md``).

- nothing outside ``remote/`` imports it (``cli/`` included);
- ``remote/`` imports from HTAS only ``ht.client``, ``config``,
  ``services.public``, the package root and itself;
- ``import HydrologicalTwinAlphaSeries.remote`` works without FastAPI / uvicorn.

Imports are read from the source (AST), absolute and relative alike.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[2] / "src" / "HydrologicalTwinAlphaSeries"
ROOT = "HydrologicalTwinAlphaSeries"
REMOTE = f"{ROOT}.remote"
ALLOWED_FROM_REMOTE = (
    f"{ROOT}.ht.client",
    f"{ROOT}.config",
    f"{ROOT}.services.public",
    REMOTE,
)


def _module_name(path: Path) -> str:
    parts = [ROOT, *path.relative_to(PKG).with_suffix("").parts]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _is_module(dotted: str) -> bool:
    rel = Path(*dotted.split(".")[1:]) if "." in dotted else Path()
    return (PKG / rel).with_suffix(".py").is_file() or (PKG / rel / "__init__.py").is_file()


def _targets(path: Path) -> list[str]:
    """Every HTAS module *path* imports, relative imports resolved."""
    package = _module_name(path)
    if path.name != "__init__.py":
        package = package.rpartition(".")[0]
    out = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names if a.name.split(".")[0] == ROOT]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = package.split(".")
                base_parts = base_parts[: len(base_parts) - (node.level - 1)]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            if base.split(".")[0] != ROOT:
                continue
            for alias in node.names:
                # ``from pkg import sub`` imports the submodule when there is one.
                candidate = f"{base}.{alias.name}"
                out.append(candidate if _is_module(candidate) else base)
    return out


def _within(target: str, prefix: str) -> bool:
    return target == prefix or target.startswith(prefix + ".")


def test_resolver_sees_relative_imports():
    # a sanity check of the scanner on a module we know
    targets = _targets(PKG / "remote" / "config.py")
    assert f"{ROOT}.ht.client" in targets
    assert f"{ROOT}.services.public" in targets


def test_nothing_outside_remote_imports_it():
    offenders = [
        f"{path.relative_to(PKG)} -> {target}"
        for path in sorted(PKG.rglob("*.py"))
        if "remote" not in path.relative_to(PKG).parts[:1]
        for target in _targets(path)
        if _within(target, REMOTE)
    ]
    assert not offenders, f"modules outside remote/ import it: {offenders}"


def test_remote_imports_only_its_allowed_targets():
    offenders = []
    for path in sorted((PKG / "remote").rglob("*.py")):
        for target in _targets(path):
            if target == ROOT:  # the package root (e.g. __version__)
                continue
            if not any(_within(target, allowed) for allowed in ALLOWED_FROM_REMOTE):
                offenders.append(f"{path.relative_to(PKG)} -> {target}")
    assert not offenders, f"remote/ imports outside its rule: {offenders}"


def test_remote_imports_without_server_libraries():
    code = (
        "import sys\n"
        "sys.modules['fastapi'] = None\n"
        "sys.modules['uvicorn'] = None\n"
        "import HydrologicalTwinAlphaSeries\n"
        "import HydrologicalTwinAlphaSeries.remote\n"
        "import HydrologicalTwinAlphaSeries.remote.wire\n"
        "import HydrologicalTwinAlphaSeries.remote.config\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
