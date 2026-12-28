"""A system to look into, and a tab of a browser that is none."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest
from cell_model import PATIENCE, open_cells

import nu
import nustd.ui as ui
from nucell_explorer import explorer


@pytest.fixture
def cells(request, tmp_path):
    """An empty system, in memory unless a test asks for another storage."""
    with open_cells(getattr(request, "param", "memory"), tmp_path) as cells:
        yield cells


class Heard:
    """What a tab gives for a watch: it hands on the events of its kind."""

    def __init__(self, tab, path, event):
        self.tab, self.at, self.told = tab, (path, event), []
        tab.watches.append(self)

    def bind(self, told):
        self.told.append(told)

    def unbind(self, told):
        self.told.remove(told)

    def close(self):
        self.tab.watches.remove(self)


class Tab(ui.Session):
    """A tab: it holds what was drawn, as the page does, and can be clicked."""

    def __init__(self, uri="/"):
        self.props, self.hidden, self.watches = {}, set(), []
        self.history = [uri]
        #: How often something was drawn.
        self.frames = 0

    # --- what the program does ---

    async def send(self, frame):
        self.frames += 1
        path = tuple(frame.ref)
        if frame.op == "clear":
            self.props.clear()
        for depth, (_, _, props) in enumerate(frame.chain or (), 1):
            self.props.setdefault(path[:depth], dict(props or {}))
        if path == ("history",) and frame.op == "write":
            self._move(frame.payload)
        elif frame.op == "write":
            new = frame.payload if isinstance(frame.payload, dict) else {"value": frame.payload}
            self.props.setdefault(path, {}).update(new)
        elif frame.op == "hide":
            self.hidden.add(path)
        elif frame.op in ("display", "init"):
            self.hidden.discard(path)
        elif frame.op == "remove":
            for at in [at for at in self.props if at[: len(path)] == path]:
                del self.props[at]

    async def aread(self, path, field=None):
        if tuple(path) == ("history",):
            return self.history[-1]
        return self.props.get(tuple(path), {}).get(field or "value", [])

    def subscribe(self, path, event=None):
        return Heard(self, tuple(path), event)

    def _move(self, move):
        if move["action"] == "set_query":
            path, _, query = self.history[-1].partition("?")
            asked = {**ui.decode_query(query), **move["query"]}
            query = ui.encode_query(**{key: value for key, value in asked.items() if value})
            uri = f"{path}?{query}" if query else path
        else:
            uri = move["uri"]
        if uri == self.history[-1]:
            return
        if move["action"] == "push":
            self.history.append(uri)
        else:
            self.history[-1] = uri
        self.fire("history", "change", value=uri)

    # --- what a person does ---

    def fire(self, at, event, **what):
        """Something happened to what is ``at``, as ``"page.bar.again"``."""
        path = tuple(at.split("."))
        for watch in list(self.watches):
            if watch.at[0] == path and watch.at[1] in (None, "*", event):
                for told in list(watch.told):
                    told({"event": event, **what})

    def go(self, uri):
        """Follow a link."""
        self._move({"action": "push", "uri": uri})

    def back(self):
        """Go back, as the button of the browser does."""
        self.history.pop()
        self.fire("history", "change", value=self.history[-1])

    # --- what a person sees ---

    def sees(self, at):
        """Whether what is ``at`` is there, and neither it nor what it is in is hidden."""
        path = tuple(at.split("."))
        above = {path[:depth] for depth in range(1, len(path) + 1)}
        return path in self.props and not above & self.hidden

    def at(self, at, prop="value"):
        return self.props.get(tuple(at.split(".")), {}).get(prop)

    def rows(self, at):
        """The keys of the rows of a table, ``None`` when it is not on screen."""
        if not self.sees(at) or self.at(at, "rows") is None:
            return None
        return [row["id"] for row in self.at(at, "rows")]


@asynccontextmanager
async def looking(ctx, uri="/", program=None):
    """A :class:`Tab` with the explorer running in it."""
    tab = Tab(uri)
    tab.task = asyncio.create_task(nu.arun(program or explorer(), ctx.bind(ui.Session, tab)))
    try:
        yield tab
    finally:
        tab.task.cancel()
        await asyncio.wait([tab.task])


async def until(tab, holds):
    """Wait until ``holds``. The explorer raises here when it failed."""

    async def look():
        while not holds():
            if tab.task.done():
                tab.task.result()
            await asyncio.sleep(0.005)

    await asyncio.wait_for(look(), PATIENCE)
