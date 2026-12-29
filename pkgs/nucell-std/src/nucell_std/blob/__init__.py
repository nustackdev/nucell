"""The blobs of a system: bytes too big or too opaque for a kv store, as an image or a video.

Bind a ``nustd.blob`` backend under ``Blobs``, then use its terms in the program of
a cell::

    nustd.blob.files(Blobs, path)

    nu.let(lambda id: picture.set_src(blobs.url(id)), id=Blobs.put(content, mime="image/png"))

Whoever has a server serves them, with ``blob_routes``.

- :mod:`.refs`: ``Blobs``, the store, and ``blobs``, where it is served.
- :mod:`.stored`: ``Stored``, what is kept of a file: its blob, name, type and size.
- :mod:`.serving`: ``blob_routes``, which serve them.
"""

from .refs import Blobs, blobs
from .serving import blob_routes
from .stored import Stored


__all__ = ["Blobs", "Stored", "blob_routes", "blobs"]
