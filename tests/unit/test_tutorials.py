"""The tutorial section: its index, its structure, and its Python blocks.

The names, paths and links in the tutorials are held to ``src/`` by
``test_docs_sync.py``, which reads ``tutorials/*.md`` too. This file checks
what is specific to a tutorial. Python blocks are compiled always, and run
when ``CWAQS_FIXTURE_ROOT`` is set.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TUTORIALS = ROOT / "tutorials"
INDEX = TUTORIALS / "README.md"
TEMPLATE = TUTORIALS / "_template.md"
_NUMBERED = re.compile(r"\d\d_[a-z0-9_]+\.md")


def _tutorials() -> list[Path]:
    return sorted(p for p in TUTORIALS.glob("*.md") if _NUMBERED.fullmatch(p.name))


def _indexed() -> set[str]:
    return set(re.findall(r"\]\(([^)\s#]+\.md)\)", INDEX.read_text())) - {"_template.md", "../README.md"}


def _python_blocks(path: Path) -> list[str]:
    return re.findall(r"^```python\n(.*?)^```", path.read_text(), flags=re.S | re.M)


def test_index_and_template_exist():
    assert INDEX.is_file() and TEMPLATE.is_file()


def test_every_tutorial_is_indexed_and_every_entry_exists():
    files = {p.name for p in _tutorials()}
    entries = {e for e in _indexed() if not e.startswith(("../", "http"))}
    assert files == entries, f"unindexed: {sorted(files - entries)}, missing: {sorted(entries - files)}"


@pytest.mark.parametrize("path", [TEMPLATE, *_tutorials()], ids=lambda p: p.name)
def test_tutorial_opens_with_abstract_graph_and_getting_started(path: Path):
    text = path.read_text()
    abstract = text.find("## Abstract — read this first")
    graph = text.find("```mermaid")
    start = text.find("## Getting started")
    assert 0 <= abstract < graph < start, f"{path.name}: needs an abstract, a graph, then Getting started"


@pytest.mark.parametrize("path", [TEMPLATE, *_tutorials()], ids=lambda p: p.name)
def test_python_blocks_compile(path: Path):
    for number, block in enumerate(_python_blocks(path), 1):
        compile(block, f"{path.name}#{number}", "exec")


@pytest.mark.skipif(not os.environ.get("CWAQS_FIXTURE_ROOT"), reason="CWAQS_FIXTURE_ROOT is not set")
@pytest.mark.parametrize("path", _tutorials(), ids=lambda p: p.name)
def test_python_blocks_run_on_the_fixture(path: Path):
    scope: dict[str, object] = {"__name__": "__tutorial__"}
    for number, block in enumerate(_python_blocks(path), 1):
        exec(compile(block, f"{path.name}#{number}", "exec"), scope)  # noqa: S102
