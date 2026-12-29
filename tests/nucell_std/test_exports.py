"""What ``nucell_std`` loads and when, and who may import whom."""

from __future__ import annotations

import ast
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

import nucell
import nucell_std


MODULES = {
    "blob": {"Blobs", "Stored", "blob_routes", "blobs"},
    "capture": {"CAP", "Printed", "capture", "printed", "save"},
    "entity": {
        "Entity",
        "SupportsForm",
        "SupportsMatch",
        "SupportsRender",
        "SupportsRepr",
        "SupportsSearchForm",
        "SupportsStr",
        "collection",
        "item",
        "kind_name",
        "search",
    },
    "orchestration": {"keep", "restart", "restart_child", "run_all", "stop", "supervise"},
    "pool": {"in_pool", "in_process", "mp", "pool"},
    "presets": {"presets"},
    "state": {"State", "clear", "state"},
    "sys": {"cron", "ctl", "init_sys", "reactions"},
}

#: The other modules that one uses.
USES = {
    "entity": {"state"},
    "orchestration": {"state"},
    "presets": {"capture", "pool"},
    "sys": {"orchestration", "state"},
}


def loaded_by(code):
    code += "\nimport json, sys; print(json.dumps(sorted(sys.modules)))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, check=True)  # noqa: S603
    return set(json.loads(out.stdout))


def test_importing_it_loads_nothing_and_a_module_loads_on_first_use():
    loaded = loaded_by("import nucell_std")
    assert not {name for name in loaded if name.split(".")[0] in ("nu", "nustd", "nucell")}
    assert not {name for name in loaded if name.startswith("nucell_std.")}
    loaded = loaded_by("import nucell_std; nucell_std.entity.search")
    used = {name.split(".")[1] for name in loaded if name.startswith("nucell_std.")}
    assert used == {"entity", "state"}


def test_a_cell_of_sys_loads_on_first_use_too():
    assert "nucell_std.sys.ctl" not in loaded_by("import nucell_std; nucell_std.sys")
    loaded = loaded_by("import nucell_std; nucell_std.sys.ctl.start")
    assert "nucell_std.sys.ctl" in loaded
    assert not loaded & {"nucell_std.sys.cron", "nucell_std.sys.reactions"}


def test_no_module_pulls_in_a_server():
    loaded = loaded_by(f"import nucell_std\nfor m in {list(MODULES)}: getattr(nucell_std, m)")
    assert not loaded & {"uvicorn", "starlette", "websockets", "redis", "lmdb", "nustd.ui"}


@pytest.mark.parametrize("name", MODULES)
def test_a_module_exports_what_is_public(name):
    module = getattr(nucell_std, name)
    assert set(module.__all__) == MODULES[name]
    assert all(hasattr(module, public) for public in module.__all__)


def test_there_is_nothing_else():
    assert set(nucell_std.__all__) == set(MODULES)
    with pytest.raises(AttributeError, match="no attribute 'assembly'"):
        nucell_std.assembly  # noqa: B018


def imported(path):
    """The packages and parts of ours that the module at ``path`` imports."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return {tuple(name.split(".")[:2]) for name in names}


@pytest.mark.parametrize("name", MODULES)
def test_a_module_uses_no_other_but_these(name):
    allowed = {("nucell_std", used) for used in {name} | USES.get(name, set())}
    file = Path(importlib.import_module(f"nucell_std.{name}").__file__)
    for path in file.parent.rglob("*.py") if file.name == "__init__.py" else [file]:
        assert {use for use in imported(path) if use[0] == "nucell_std"} <= allowed, path


def test_the_core_does_not_know_it():
    for path in Path(nucell.__file__).parent.rglob("*.py"):
        assert "nucell_std" not in {use[0] for use in imported(path)}, path
