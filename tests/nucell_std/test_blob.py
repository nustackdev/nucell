"""``Blobs`` and ``blobs``, bytes in, bytes and a url out. ``Stored``, a file, and ``blob_routes``, which serve them."""

from __future__ import annotations

import httpx
import pytest
from starlette.applications import Starlette

import nu
import nustd.blob
import nustd.kv as kv
from nu.lang import UNSET
from nucell_std.blob import Blobs, Stored, blob_routes, blobs
from nucell_std.entity import Entity


pytestmark = pytest.mark.timeout(30)


class Photo(Stored, Entity, name="testing.Photo"):
    """A kind of file."""


class Album(nu.Shape):
    first = kv.ShapeRef.slot(Photo)


async def with_blobs(tmp_path, body):
    held = nustd.blob.files(Blobs, str(tmp_path / "blobs"))
    return (await nu.arun(nu.With(held, kv.memory_navigator(tags=(Album,)), body=body)))[0]


async def test_what_is_put_is_read_back_and_has_a_url(tmp_path):
    kept = nu.let(
        lambda id: nu.List.of(id, Blobs.get(id), blobs.url(id)),
        id=Blobs.put(b"hi", mime="text/plain", name="hi.txt"),
    )
    id, content, url = await with_blobs(tmp_path, kept)
    assert (content, url) == (b"hi", f"/blobs/{id}")


@pytest.mark.parametrize(
    ("given", "name", "mime"),
    [({}, "cat photo.png", "image/png"), ({"name": "b.webp", "mime": "x/y"}, "b.webp", "x/y")],
)
async def test_a_file_has_the_name_and_type_of_its_blob_or_others(tmp_path, given, name, mime):
    put = Blobs.put(b"cat", mime="image/png", name="cat photo.png")
    made = nu.let(lambda id: nu.List.of(id, Photo.of(id, **given)), id=put)
    id, file = await with_blobs(tmp_path, made)
    assert file == {"blob": id, "name": name, "mime": mime, "size": 3}


async def test_there_is_no_file_without_a_blob(tmp_path):
    with pytest.raises(nustd.blob.BlobNotFound):
        await with_blobs(tmp_path, Photo.of("0" * 32))
    assert await with_blobs(tmp_path, kv.atomic(Photo.match(Album.first))) is False


@pytest.mark.parametrize(
    ("text", "type", "found"),
    [
        (UNSET, UNSET, True),
        ("PHOTO", UNSET, True),
        ("phot", UNSET, False),
        ("", UNSET, False),
        (UNSET, "image", True),
        (UNSET, "image/png", True),
        (UNSET, "image/pn", False),
        ("photo", "video", False),
    ],
)
async def test_a_file_is_found_by_the_words_of_its_name_and_its_type(tmp_path, text, type, found):
    file = {"blob": "a", "name": "cat photo.png", "mime": "Image/PNG; q=1", "size": 1}
    asked = kv.atomic(Photo.match(Album.first, text=text, type=type))
    kept = nu.let(lambda _: asked, _=kv.atomic(Album.first.set(file)))
    assert await with_blobs(tmp_path, kept) is found


@pytest.mark.parametrize(
    ("name", "size", "line"),
    [
        ("a.pdf", 812, "a.pdf · 812 B"),
        ("a.pdf", 48_213, "a.pdf · 48.2 KB"),
        ("a.pdf", 999_999, "a.pdf · 1.0 MB"),
        (" ", 250_000_000, "Unnamed file · 250 MB"),
    ],
)
async def test_a_file_is_one_line_of_text(tmp_path, name, size, line):
    file = {"blob": "a", "name": name, "mime": "", "size": size}
    kept = nu.let(lambda _: kv.atomic(Photo.str(Album.first)), _=kv.atomic(Album.first.set(file)))
    assert await with_blobs(tmp_path, kept) == line


async def test_blobs_are_served_and_can_not_act_as_the_app(tmp_path):
    @nu.host
    async def Asked(routes, id):  # noqa: N802
        app = httpx.ASGITransport(Starlette(routes=routes))
        async with httpx.AsyncClient(transport=app, base_url="http://it") as http:
            return [
                await http.get(f"/blobs/{id}"),
                await http.get(f"/blobs/{id}", headers={"Range": "bytes=1-2"}),
                await http.get(f"/blobs/{'0' * 32}"),
                await http.post("/blobs", content=b"new"),
            ]

    asked = nu.let(
        lambda id: Asked(blob_routes(), id), id=Blobs.put(b"<svg/>", mime="image/svg+xml")
    )
    whole, part, none, new = await with_blobs(tmp_path, asked)
    assert (whole.status_code, whole.content) == (200, b"<svg/>")
    assert whole.headers["content-type"] == "image/svg+xml"
    assert (part.status_code, part.content) == (206, b"sv")
    assert {said.headers["content-security-policy"] for said in (whole, part)} == {"sandbox"}
    assert (none.status_code, new.status_code) == (404, 404)
