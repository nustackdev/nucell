"""``set_content``: which Spec a cell holds, in which version and with what args."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nucell.store import Store

from .checks import Args, SpecArgs, SpecId, SpecVersion, change


if TYPE_CHECKING:
    from .checks import Change


__all__ = ["fill", "fill_given", "set_content"]


def fill(cell: nu.Ref, spec: nu.StrArg, version: nu.StrArg, args: nu.StrArg) -> nu.Nu:
    """Write the content of ``cell``, and list it under that Spec and no other."""
    held, by_spec = Store.cell_content[cell], Store.indexes.cells.by_spec
    leave = nu.IfDo(held.spec.exists(), by_spec[held.spec].ids.del_item(cell))
    enter = by_spec[spec].ids.set_item(cell, True)
    return (
        nu.IfDo(held.spec.fallback("") != spec, leave >> enter)
        >> held.spec.set(spec)
        >> held.version.set(version)
        >> held.args.set(args)
    )


def fill_given(cell: nu.Ref) -> nu.Nu:
    """Give ``cell`` the content in ``Args``."""
    return fill(cell, SpecId(Args.spec), SpecVersion(Args.version), SpecArgs(Args.args))


def set_content(
    cell: nu.StrArg, spec: nu.StrArg, version: nu.StrArg, args: nu.StrArg = ""
) -> Change:
    """Give a cell its content: a Spec, a version of it and args."""
    return change(cell, fill_given(Args.cell), spec=spec, version=version, args=args)
