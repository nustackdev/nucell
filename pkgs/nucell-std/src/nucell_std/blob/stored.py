"""``Stored``: a file that somebody keeps, its blob with a name, a type and a size."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset

from .refs import Blobs


if TYPE_CHECKING:
    from typing_extensions import Self


__all__ = ["Stored"]


@nu.host
def _HasWords(text: str, words: str) -> bool:  # noqa: N802
    """Whether ``words`` are in ``text`` as whole words, in any case. None are in nothing."""
    words = words.strip().lower()
    return bool(words and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text.lower()))


@nu.host
def _IsType(mime: str, asked: str) -> bool:  # noqa: N802
    """Whether ``mime`` is the type that is asked for, ``image/png``, or of that sort, ``image``."""
    asked = asked.strip().lower()
    held = mime.split(";", 1)[0].strip().lower()
    return held == asked or held.startswith(asked.rstrip("/") + "/")


@nu.host
def _Line(name: str, size: int | None) -> str:  # noqa: N802
    """A file on one line, ``report.pdf · 48.2 KB``."""
    name = name.strip() or "Unnamed file"
    if size is None:
        return name
    value, unit = float(size), "B"
    for larger in ("KB", "MB", "GB", "TB"):
        if round(value, 0 if unit == "B" or value >= 100 else 1) < 1000:
            break
        value, unit = value / 1000, larger
    return f"{name} · {value:.{0 if unit == 'B' or value >= 100 else 1}f} {unit}"


class Stored(nu.Shape):
    """What is kept of a file. A blob has a name and a type too, and here they can be others.

    It is no kind of entity by itself. One is made with it::

        class Photo(Stored, Entity, name="mine.Photo"):
            pass

        nu.let(lambda file: kv.atomic(item(Photo, "first").set(file)), file=Photo.of(blob))
    """

    #: The id of the blob. Without one there is no file.
    blob = kv.StrRef.slot()
    name = kv.StrRef.slot()
    mime = kv.StrRef.slot()
    #: In bytes.
    size = kv.IntRef.slot()

    @classmethod
    def of(cls, blob: nu.StrArg, name: nu.StrArg = "", mime: nu.StrArg = "") -> nu.Dict:
        """The fields for a blob that is there already.

        Args:
            blob: Its id.
            name: What to call the file, ``""`` for the name the blob has.
            mime: Its type, ``""`` for the one the blob has.

        Raises:
            BlobNotFound: There is no such blob.
        """

        def fields(read: nu.Ref) -> nu.Nu:
            meta = nu.Dict(read)
            return nu.Dict.of(
                blob=meta["id"],
                name=nu.If(nu.Str(name) == "", meta["name"], name),
                mime=nu.If(nu.Str(mime) == "", meta["mime"], mime),
                size=meta["size"],
            )

        return nu.Dict(nu.let(fields, read=Blobs.meta(blob)))

    @classmethod
    def match(
        cls, item: Self, *, text: nu.StrArg | Unset = UNSET, type: nu.StrArg | Unset = UNSET
    ) -> nu.Bool:
        """Whether there is a file, with ``text`` in its name as whole words, and of this ``type``.

        A type is one, ``image/png``, or all of a sort, ``image``.
        """
        asked = [item.blob.exists()]
        if text is not UNSET:
            asked.append(_HasWords(item.name.fallback(""), text))
        if type is not UNSET:
            asked.append(_IsType(item.mime.fallback(""), type))
        return nu.Bool(nu.And(*asked, True))

    @classmethod
    def repr(cls, item: Self) -> nu.Dict:
        """Its name, type and size."""
        return nu.Dict.of(
            name=item.name.fallback(""), mime=item.mime.fallback(""), size=item.size.fallback(None)
        )

    @classmethod
    def str(cls, item: Self) -> nu.Str:
        """Its name and size on one line."""
        return nu.Str(_Line(item.name.fallback(""), item.size.fallback(None)))
