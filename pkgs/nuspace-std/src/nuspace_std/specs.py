"""The Specs of this package, listed as an entry point in its ``pyproject.toml``."""

from __future__ import annotations

from nuspace.spec import Spec

from .orchestration import run_all, supervise


__all__ = ["SPECS"]


SPECS = (
    Spec("supervise", "0.1.0", supervise),
    Spec("run_all", "0.1.0", run_all),
)
