"""The store it is opened on: read only, and what is said of one it can't show."""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import subprocess
import sys

import pytest
from virtuals import Navigator

import nu
import nustd.kv as kv
from nucell.cell import add
from nucell.store import FORMAT, ROOT, Store, init_store
from nucell_explorer import explorer
from nucell_explorer.pages import format_of
from nucell_explorer.serving import open_store, trouble
from nustd import ui
from nustd.kv import presets
from nustd.redis.server import server, url_for

from .conftest import Tab, looking, until


pytestmark = pytest.mark.timeout(120)


class Other(nu.Shape):
    """What another program keeps in a store."""

    count = kv.IntRef.slot()
    info = kv.StrRef.slot()


def made(path, term, *tags):
    """A sqlite store at ``path`` that ``term`` was run on."""
    nu.run(nu.With(kv.sqlite_navigator(str(path), tags=tags), body=term))
    return path


@pytest.fixture
def store(tmp_path):
    return made(tmp_path / "store.db", init_store() >> add(ROOT, "team"), Store)


def test_a_store_of_nucell_is_no_trouble(store):
    assert trouble(store) is None


def test_what_is_no_store_of_nucell_is_named(tmp_path, store):
    text, tables = tmp_path / "text", tmp_path / "tables"
    text.write_text("not a database, only a text that is long enough to be read as one" * 20)
    with sqlite3.connect(tables) as opened:
        opened.execute("create table a (b)")
    other = made(tmp_path / "other", kv.atomic(Other.count.set(1)))
    alike = made(tmp_path / "alike", kv.atomic(Other.info.set("x")))
    old = made(tmp_path / "old", kv.atomic(Store.info.format.set(FORMAT - 1)), Store)
    for path, why in {
        tmp_path: "is a folder",
        tmp_path / "nope": "There is nothing at",
        text: "is no store",
        tables: "is no store",
        other: "is a store, but not of nucell",
        alike: "is a store, but not of nucell",
        old: f"has format {FORMAT - 1}, and this explorer reads format {FORMAT}",
    }.items():
        assert why in trouble(path), path
    assert not (tmp_path / "nope").exists()


def test_the_command_says_it_and_ends(tmp_path):
    command = [sys.executable, "-m", "nucell_explorer", str(tmp_path / "nope")]
    ended = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    assert (ended.returncode, ended.stdout) == (1, "")
    assert ended.stderr.startswith("There is nothing at")


def test_it_opens_a_store_to_read_only(store):
    for write in (init_store(), Store.info.created_at.set(0.0)):
        with pytest.raises(Exception, match=r"read.only"):
            nu.run(nu.With(open_store(store), body=kv.atomic(write)))


async def test_looking_leaves_the_file_as_it_is(store):
    before = hashlib.sha256(store.read_bytes()).hexdigest()
    with presets.sqlite_storage(str(store), read_only=True) as storage:
        async with looking(bound(storage)) as tab:
            await until(tab, lambda: tab.rows("page.cells.right.cell.inside.table"))
            for uri in ("/runs", "/find", "/find?q=team"):
                tab.go(uri)
                await asyncio.sleep(0.2)
            assert tab.at("page.bar.heard", "label") == "Refreshes every 5 s"
    assert hashlib.sha256(store.read_bytes()).hexdigest() == before


def bound(storage):
    """A context with this storage and a feed of its changes that only this process hears."""
    from virtuals.observers.mem import InMemoryObserver
    from virtuals.tkv.transport import InMemoryTransport

    from nu.core.reactive import ObserverProtocol

    observer = InMemoryObserver(InMemoryTransport())
    observer.connect()
    ctx = nu.Context().bind(Navigator, Navigator(storage), Store)
    return ctx.bind(ObserverProtocol, observer, Store)


@pytest.mark.parametrize("found", [0, FORMAT - 1])
async def test_a_tab_says_what_is_wrong_and_goes_on_once_it_is_right(tmp_path, found):
    with presets.sqlite_storage(str(tmp_path / "store.db")) as storage:
        ctx = bound(storage)
        if found:
            await nu.arun(kv.atomic(Store.info.format.set(found)), ctx)
        async with looking(ctx) as tab:
            await until(tab, lambda: tab.at("page.wrong", "label"))
            said = "of another format" if found else "No nucell store here"
            assert said in tab.at("page.wrong", "label")
            assert not tab.sees("page.cells")
            await asyncio.sleep(0.1)
            assert (await nu.arun(format_of(), ctx))[0] == found, "nothing was written"
            await nu.arun(kv.atomic(Store.info.format.erase()) >> init_store(), ctx)
            tab.fire("page.bar.again", "click")
            await until(tab, lambda: tab.sees("page.cells.right.cell"))
            assert not tab.sees("page.wrong")


WRITER = """
import sys
import nu
import nustd.kv as kv
from nucell.run import begin
from nucell.store import ROOT, Store, init_store

path, url = sys.argv[1:]
store = kv.sqlite_navigator_redis(path, redis_url=url, tags=(Store,))
nu.run_in_loop(nu.With(store, body=init_store() >> begin(ROOT)))
"""


async def test_over_redis_it_hears_other_processes(tmp_path):
    folder, path = str(tmp_path / "redis"), tmp_path / "store.db"
    url, _ = nu.run(url_for(folder))

    async def write():
        command = [sys.executable, "-c", WRITER, str(path), url]
        await asyncio.to_thread(subprocess.run, command, check=True)

    async def body():
        await write()
        tab = Tab("/runs")
        program = nu.With(open_store(path, url), body=explorer())
        tab.task = asyncio.create_task(nu.arun(program, nu.Context().bind(ui.Session, tab)))
        await until(tab, lambda: tab.rows("page.runs.runs.table"))
        assert tab.at("page.bar.heard", "label") == "Live"
        await write()
        await until(tab, lambda: tab.sees("page.runs.filters.new"))
        tab.task.cancel()
        await asyncio.wait([tab.task])

    served = nu.With(server(folder), body=nu.host(body)())
    await nu.arun(served)
