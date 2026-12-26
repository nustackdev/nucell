"""The Specs of this package, listed as an entry point in its ``pyproject.toml``."""

from __future__ import annotations

from nuspace.spec import Spec

from .orchestration import run_all, supervise
from .sys.cron import cron
from .sys.ctl import ctl
from .sys.reactions import reaction


__all__ = ["SPECS"]


SPECS = (
    Spec("supervise", "0.1.0", supervise),
    Spec("run_all", "0.1.0", run_all),
    Spec("reaction", "0.1.0", reaction),
    Spec("sys.ctl", "0.1.0", ctl),
    Spec("sys.cron", "0.1.0", cron),
)
