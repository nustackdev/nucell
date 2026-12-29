"""What ``nucell`` exports, and what importing it does not pull in."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from textwrap import dedent

import pytest

import nucell


SOURCE = Path(nucell.__file__).parent

#: Each layer, and what of nucell it may import.
LAYERS = {
    "errors": set(),
    "lang": {"lang", "errors"},
    "store": {"store", "lang", "errors"},
    "tree": {"tree", "errors"},
    "cell": {"cell", "tree", "store", "lang", "errors"},
    "utils": {"utils", "lang", "errors"},
    "spec": {"spec", "utils", "lang", "errors"},
    "recipe": {"recipe", "utils", "lang", "errors"},
    "run": {"run", "spec", "cell", "tree", "store", "lang", "errors"},
}

#: On top of it, and only what is public there. ``nucell`` never imports it by itself.
COMBINERS = {"combiners", "cell", "errors"}


#: What is public, by area.
AREAS = {
    "cell": {
        "AttributeArg",
        "Cell",
        "CellArg",
        "Cells",
        "CellsArg",
        "Change",
        "add",
        "known",
        "make",
    },
    "combiners": {
        "ANY",
        "ancestors_by_attribute",
        "ancestors_by_class",
        "children_by_attribute",
        "children_by_class",
        "descendants_by_attribute",
        "descendants_by_class",
    },
    "errors": {"Exists", "Missing", "NucellError", "Refused", "Unbuildable"},
    "recipe": {"GROUP", "Recipe", "find_recipe", "list_recipes", "use"},
    "run": {"Here", "Run", "Runs", "Rules", "RulesRef", "begin", "end", "rules", "run"},
    "spec": {"GROUP", "Spec", "find_spec"},
}


def test_the_combiners_use_only_what_is_public():
    paths = [*(SOURCE / "combiners").rglob("*.py")]
    assert paths
    for path in paths:
        names = {name for name in imported(path) if name.startswith("nucell.")}
        assert parts_of(names, "nucell") <= COMBINERS, path
        used = {name.removeprefix("nucell.cell.") for name in names if ".cell." in name}
        assert used <= AREAS["cell"], path


def test_nucell_exports_its_areas_and_each_these_names():
    assert set(nucell.__all__) == {*AREAS, "store"} - {"combiners"}
    for area, names in AREAS.items():
        assert set(import_module(f"nucell.{area}").__all__) == names
    assert {"ROOT", "Store", "init_store"} <= set(nucell.store.__all__)


MODULES = sorted(
    ".".join(("nucell", *path.relative_to(SOURCE).with_suffix("").parts)).removesuffix(".__init__")
    for path in SOURCE.rglob("*.py")
)


def test_any_module_can_be_the_first_one_imported():
    code = """
        import importlib, sys
        for name in sys.argv[1:]:
            for loaded in [name for name in sys.modules if name.partition(".")[0] == "nucell"]:
                del sys.modules[loaded]
            importlib.import_module(name)
            import nucell
            nucell.cell.add, nucell.run.run
    """
    subprocess.run([sys.executable, "-c", dedent(code), *MODULES], check=True)  # noqa: S603


@pytest.mark.parametrize(
    "layer",
    [
        "",
        *(f".{layer}" for layer in (*LAYERS, "combiners") if layer != "utils"),
        ".utils.packages",
        ".cell.ops",
        ".run.ops",
        ".run.rules",
    ],
)
def test_every_exported_name_is_there(layer):
    module = import_module("nucell" + layer)
    assert len(set(module.__all__)) == len(module.__all__)
    for name in module.__all__:
        assert hasattr(module, name)


def test_importing_nucell_pulls_in_no_server_and_no_package():
    code = "import sys, json, nucell; print(json.dumps(sorted(sys.modules)))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, check=True)  # noqa: S603
    loaded = json.loads(out.stdout)
    ours = {name.split(".")[1] for name in loaded if name.startswith("nucell.")}
    assert ours == set(LAYERS)
    for name in ("uvicorn", "starlette", "websockets", "redis", "nuverse"):
        assert name not in loaded
    for name in ("nustd.ui", "nustd.http", "nustd.service", "nustd.ws_server", "nustd.mp_pool"):
        assert name not in loaded


def imported(path):
    """The full names of what the module at ``path`` imports, also inside functions."""
    package = ["nucell", *path.relative_to(SOURCE).parts[:-1]]
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            start = package[: len(package) + 1 - node.level] if node.level else []
            module = ".".join([*start, *filter(None, [node.module])])
            names |= {f"{module}.{alias.name}" for alias in node.names}
    return names


def parts_of(names, package):
    """Those of ``names`` that are in ``package``, each by the part of it that it is in."""
    inside = (name.removeprefix(f"{package}.") for name in names if name.startswith(f"{package}."))
    return {name.partition(".")[0] for name in inside}


@pytest.mark.parametrize("layer", LAYERS)
def test_a_layer_imports_only_the_ones_below_it(layer):
    """In one direction: ``lang``, ``store``, ``cell``. ``tree``, ``spec`` and ``recipe`` are beside, ``run`` on top."""
    paths = [*SOURCE.glob(f"{layer}.py"), *(SOURCE / layer).rglob("*.py")]
    assert paths
    for path in paths:
        assert parts_of(imported(path), "nucell") <= LAYERS[layer], path


@pytest.mark.parametrize(
    ("part", "below"),
    [("reach", set()), ("ops", {"ops", "reach"})],
)
def test_a_part_of_cell_imports_only_the_ones_below_it(part, below):
    """In one direction: ``reach``, ``ops``, and ``Cell`` on top."""
    paths = [*(SOURCE / "cell").glob(f"{part}.py"), *(SOURCE / "cell" / part).rglob("*.py")]
    assert paths
    for path in paths:
        assert parts_of(imported(path), "nucell.cell") <= below, path


def test_what_reads_a_run_does_not_import_the_ops():
    for part in ("reach", "run"):
        assert "ops" not in parts_of(imported(SOURCE / "run" / f"{part}.py"), "nucell.run")
