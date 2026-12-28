"""What is written down of a run. Every op is a term with its own commit.

- :mod:`.begin`: a run began.
- :mod:`.end`: a run ended, and how.

:func:`nucell.run.run` does both by itself. They are here for whoever runs a
cell in another way. Neither starts or stops anything.
"""

from .begin import begin
from .end import end


__all__ = ["begin", "end"]
