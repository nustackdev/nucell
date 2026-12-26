"""``pool``: workers that hold the same bindings, and what a program can send them by hand."""

from __future__ import annotations

import multiprocessing
import os

import pytest

import nu
import nustd.blob
import nustd.kv as kv
from nuspace.cell import Cell, add
from nuspace.store import ROOT, Space, init_space
from nuspace_std.blob import Blobs
from nuspace_std.pool import mp, pool
from nuspace_std.state import State, state


pytestmark = pytest.mark.timeout(60)


class Seen(nu.Shape):
    pids = kv.PrimitiveListRef.slot()


Pid = nu.host(os.getpid)


async def test_a_worker_and_one_it_starts_read_and_write_the_same_stores(tmp_path):
    a = Cell.from_path("/a")
    seen = state(Seen, a).pids
    note = kv.atomic(seen.set(nu.List(seen) + nu.List.of(Pid())))
    stores = nu.With(
        kv.sqlite_navigator(str(tmp_path / "space.db"), tags=(Space,)),
        kv.sqlite_navigator(str(tmp_path / "state.db"), tags=(State,)),
    )
    program = (
        init_space()
        >> add(ROOT, "a")
        >> kv.atomic(seen.set([]))
        >> note
        >> mp.teleport(note >> add(a, "made") >> mp.teleport(note))
    )
    found = nu.let(lambda _: nu.List.of(kv.atomic(seen), a.at("made").exists()), _=program)
    pids, made = (await nu.arun(nu.With(stores, pool(stores, spares=1), body=found)))[0]
    assert pids[0] == os.getpid()
    assert len(set(pids)) == 3
    assert made
    assert not [pid for pid in pids[1:] if alive(pid)]
    assert not multiprocessing.active_children()


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Broken(nu.Fabric):
    def setup(self, ctx):
        raise ZeroDivisionError("does not open")


@pytest.mark.parametrize("spares", [0, 1])
async def test_a_binding_that_fails_in_the_worker_raises_in_who_sends_work(spares):
    bindings = nu.With(nu.Bind(Broken))
    caught = nu.TryCatch(mp.teleport(Pid()), errors=ZeroDivisionError, catch=nu.Literal("caught"))
    assert (await nu.arun(pool(bindings, spares=spares, body=caught)))[0] == "caught"
    assert not multiprocessing.active_children()


async def test_a_blob_put_in_a_worker_is_read_here(tmp_path):
    store = nu.With(nustd.blob.files(Blobs, str(tmp_path / "blobs")))
    put = mp.teleport(lambda content: Blobs.put(content), content=b"hi")
    found = nu.let(lambda id: Blobs.get(id), id=put)
    assert (await nu.arun(nu.With(store, pool(store), body=found)))[0] == b"hi"


class Tag(nu.Fabric):
    def __init__(self, text):
        self.text = text


class TagRef(nu.FabricRef):
    fabric = Tag


async def test_two_pools_are_told_apart_by_tag_also_in_a_worker():
    def tagged(tag):
        return pool(nu.With(nu.Bind(Tag, kwargs={"text": tag})), tags=(tag,), limit=1)

    a, b = mp.Pool("a"), mp.Pool("b")
    text = nu.GetAttr(TagRef(), "text")
    found = nu.List.of(a.teleport(text), b.teleport(text), b.teleport(b.teleport(text)))
    both = nu.With(tagged("a"), tagged("b"), body=found)
    assert (await nu.arun(both))[0] == ["a", "b", "b"]
