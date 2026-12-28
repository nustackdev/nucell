"""Rules: what goes around the program of a cell when it runs, by what the cell is.

- :mod:`.fabric`: ``Rules``, what is bound in the Context, and ``RulesRef``, which reads it.
- :mod:`.provider`: ``rules``, which binds them for a body.
- :mod:`.matching`: which ones are for a cell. ``run`` asks it.
"""

from .fabric import Rules, RulesRef
from .matching import transforms_for
from .provider import rules


__all__ = ["Rules", "RulesRef", "rules", "transforms_for"]
