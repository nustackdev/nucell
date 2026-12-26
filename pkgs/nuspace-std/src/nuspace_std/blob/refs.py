"""``Blobs`` and ``blobs``: the store, and where it is served.

Both are plain ``nustd.blob`` values, a ``StoreRef`` and a ``BlobMount``, so their
terms are described there. A blob belongs to no cell: a cell that puts one keeps
its id, in ``State`` for example.
"""

from __future__ import annotations

import nustd.blob
from nustd.blob.http import BlobMount


__all__ = ["Blobs", "blobs"]


#: The store, and what its backend is bound under.
Blobs = nustd.blob.StoreRef("blobs")

#: Its urls: ``blobs.url(id)`` to show a blob, ``blobs.url(id, download=True)`` to download it.
blobs = BlobMount("/blobs")
