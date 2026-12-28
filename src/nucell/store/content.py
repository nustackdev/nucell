"""The shape of a content in the store, the same for a cell and a run."""

from __future__ import annotations

import nu
import nustd.kv as kv


__all__ = ["Content"]


class Content(nu.Shape):
    """What a cell holds of a Spec, or held when a run of it began."""

    #: The id of the Spec.
    spec = kv.StrRef.slot()
    #: Of the Spec, as it was given.
    version = kv.StrRef.slot()
    #: Python source that sets ``args``, a dict. ``""`` for none.
    args = kv.StrRef.slot()
