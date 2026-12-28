"""``run``: a run begins, a program is built from the content of its cell and evaluated, and the run ends."""

from __future__ import annotations

import traceback
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.errors import Unbuildable

from .here import Here
from .ops import begin, end
from .rules import transforms_for
from .run import Run
from .unbuildable import NO_STREAM, CellName, DoesNotBuild


if TYPE_CHECKING:
    from nu.core.errors.policies import CaughtError


__all__ = ["run"]


class _Run(nu.Shape):
    """What one run holds. The rest is read from what is written down of it."""

    id = nu.StrRef.slot()
    #: Where the cell was when it began, ``None`` when not under root.
    path = nu.StrRef.slot()
    #: What the :func:`~nucell.run.rules` that are for it do to its program.
    transforms = nu.ListRef.slot(object)
    #: How it ended and why, for :func:`~nucell.run.end`.
    exit = nu.StrRef.slot()
    error = nu.ObjectRef.slot()


#: What is written down of this run. Its content is what the cell held when it began.
_RECORD = Run(_Run.id)


def _begin(cell: nu.StrArg, into: nu.Ref | Unset) -> nu.Nu:
    """Write down that a run of ``cell`` began, and hold its id, path and transforms. One commit."""
    # Outside a run there is no ``Here``. No run is called "", and none of another system is found.
    around = nu.TryCatch(Here.run, errors=LookupError, catch=nu.Literal(""))
    parent = Run.from_id(around).fallback(None)
    began = (
        begin(cell, parent=parent, into=_Run.id)
        >> _Run.path.set(_RECORD.cell.path().fallback(None))
        >> _Run.transforms.set(transforms_for(_RECORD.cell))
    )
    if into is not UNSET:
        began = began >> into.set(_Run.id)
    return kv.atomic(began)


#: Comes after the args, so their lines keep their numbers. Its names are ones no args use.
_ENDING = """

from nucell.run.join import join as _nucell_join


def _nucell_program(spec):
    return _nucell_join(spec, args)
"""


@nu.host
def _SourceText(args: str) -> str:  # noqa: N802
    """The args and the ending. Args that are empty, comments aside, are ``{}``."""
    empty = all(line.lstrip()[:1] in ("", "#") for line in args.splitlines())
    return args + ("\nargs = {}" if empty else "") + _ENDING


def _program() -> nu.MProgram:
    """The program, built from the content of the run and transformed by the rules. ``Here`` is bound already."""
    built = (
        nu.MSource(_SourceText(_RECORD.args))
        .construct(
            entry="_nucell_program",
            scope={"spec": _RECORD.spec},
            filename=nu.Str("<args of ") + Here.cell + ">",
        )
        .transform(_Run.transforms)
        .compile()
        .validate()
        .validate(NO_STREAM)
    )
    name = CellName(Here.cell, Here.path)
    return nu.MProgram(
        nu.Require(
            _RECORD.spec.is_null().not_(),
            nu.TryCatch(
                built, catch=lambda error: DoesNotBuild(error, name, _RECORD.spec, _RECORD.args)
            ),
            name,
            " has no content",
            exc_cls=Unbuildable,
        )
    )


#: The most that is kept of an error.
_LONGEST = 1000


@nu.host
def _ErrorText(error: CaughtError) -> str:  # noqa: N802
    """The type and the message. The name of the type alone when the error can't be put into words."""
    try:
        text = "".join(traceback.format_exception_only(error.exception)).strip()
    except Exception:
        text = type(error.exception).__name__
    return text if len(text) <= _LONGEST else text[: _LONGEST - 3] + "..."


def _failed(error: nu.Ref) -> nu.Nu:
    """Note that the program failed and why, and pass its error on as it is."""
    return _Run.exit.set("failed") >> _Run.error.set(_ErrorText(error)) >> nu.Raise(error)


def _end() -> nu.Nu:
    """Write down how the run ended, unless somebody has.

    When that fails, it is told only if the program has no error of its own.
    """
    going = _RECORD.ended_at.is_null()
    write = kv.atomic(nu.IfDo(going, end(_Run.id, _Run.exit, error=_Run.error)))
    # Writing waits for its turn, and a cancel can end the wait. So look once more.
    written = nu.TryCatch(write, finally_=nu.IfDo(going, write))
    return nu.TryCatch(written, catch=lambda error: nu.IfDo(_Run.exit == "ok", nu.Raise(error)))


def run(cell: nu.StrArg, *, into: nu.Ref | Unset = UNSET) -> nu.Nu:
    """Run a cell: build its program and evaluate it here, as a part of the program around it.

    ::

        run(Cell.from_path("/team/helper"))
        nu.TryCatch(run(helper), catch=lambda error: nu.print("helper failed:", error))

    Every run is written down as a :class:`~nucell.run.Run`: when it began and
    with what content, and when it ended and how. One that is started by the
    program of another is its child. The end is written before this yields or
    raises.

    The program is built from the content the cell has now, by the Spec that is
    installed, whatever version the cell names. New content reaches the next
    run. It is built in this process, or in the ``nu.meta.PyBrace`` around it.

    It sees what is bound around it, and :class:`~nucell.run.Here`. The
    :func:`~nucell.run.rules` bound around it are applied to it. One that waits
    needs ``nu.arun``, and one that blocks holds up the event loop it is on.

    Don't put it in an ``atomic``: that one stays open, and keeps other writers
    out, until the program ends. To run several at once use ``nu.ParallelAsync``
    or ``nu.ParallelThreaded``, as ``|`` takes no program that is built on the way.

    Args:
        cell: The cell. It may be anywhere, also not under root.
        into: A ref set to the id of the run when it begins, before anything is built.

    Yields:
        What the program yields.

    Raises:
        Missing: No such cell. Nothing is written down.
        Unbuildable: It has no content, or its content or a rule gives no
            program. Then the error that says so is its cause, with a traceback
            in ``diagnostic`` when the args or the body raised.
        RuntimeError: It waits, and this is a sync run.
        Exception: Whatever the program raises, as it is.
    """
    evaluated = nu.let(Here, _program().eval(), run=_Run.id, cell=_RECORD.cell, path=_Run.path)
    ended = nu.TryCatch(evaluated, catch=_failed, else_=_Run.exit.set("ok"), finally_=_end())
    # A ``>>`` yields nothing. A ``let`` begins the run first, and yields what ``ended`` does.
    begun = nu.let(lambda _: ended, _=_begin(cell, into))
    # It is cancelled until the program ends by itself, as nothing runs when it never does.
    return nu.let(_Run, begun, exit="cancelled", error=None)
