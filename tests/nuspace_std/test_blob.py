"""``Blobs`` and ``blobs``: bytes in, bytes and a url out."""

from __future__ import annotations

import nu
import nustd.blob
from nuspace_std.blob import Blobs, blobs


async def test_what_is_put_is_read_back_and_has_a_url(tmp_path):
    kept = nu.let(
        lambda id: nu.List.of(id, Blobs.get(id), blobs.url(id)),
        id=Blobs.put(b"hi", mime="text/plain", name="hi.txt"),
    )
    program = nu.With(nustd.blob.lmdb(Blobs, str(tmp_path / "blobs")), body=kept)
    id, content, url = (await nu.arun(program))[0]
    assert (content, url) == (b"hi", f"/blobs/{id}")
