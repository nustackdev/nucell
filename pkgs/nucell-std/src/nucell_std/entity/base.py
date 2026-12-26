"""``Entity``: the base of a kind of item. A plain Shape with a full name, nothing else.

A kind subclasses it and names itself in full, ``<package>.<Name>``::

    class File(Entity, name="nuverse.File"):
        blob = kv.StrRef.slot()
        name = kv.StrRef.slot()

The name is its identity in the store. It is kept off the class's ``name``
attribute, which a kind may want as a slot, as File does.

The base has no verbs, on purpose: a default ``match`` or ``render`` would
make every kind pass its capability check (:mod:`.protocols`). What a kind
can do is the classmethods it defines.
"""

from __future__ import annotations

from typing import ClassVar

import nu


__all__ = ["Entity", "kind_name"]


class Entity(nu.Shape):
    """A kind of item: a Shape with a full name. Subclass it with ``name="<package>.<Name>"``.

    Its items sit under ``State.entities`` when kept in the collection of a
    cell. Held inside another Shape it is a plain Shape, its capabilities
    still read off the class.

    Raises:
        TypeError: A subclass declares no name.
        ValueError: The name is not ``<package>.<Name>``.
    """

    _entity_name: ClassVar[str] = ""

    def __init_subclass__(cls, name: str | None = None, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        if name is None:
            msg = f"{cls.__qualname__} declares no name: class {cls.__name__}(Entity, name=...)"
            raise TypeError(msg)
        package, dot, word = name.partition(".")
        if not (package and dot and word) or "." in word:
            msg = f"{cls.__qualname__}: a kind's name is <package>.<Name>, not {name!r}"
            raise ValueError(msg)
        cls._entity_name = name


def kind_name(kind: type[Entity]) -> str:
    """The full name of ``kind``, ``nuverse.File``: what the store keys its items by.

    Raises:
        TypeError: ``kind`` is no :class:`Entity` subclass.
    """
    if not (isinstance(kind, type) and issubclass(kind, Entity)) or kind is Entity:
        msg = f"{kind!r} is no Entity subclass"
        raise TypeError(msg)
    return kind._entity_name
