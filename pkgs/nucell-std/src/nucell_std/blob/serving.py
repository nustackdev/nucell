"""``blob_routes``: the blobs of a system over http, for whoever has a server."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu

from .refs import Blobs, blobs


if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import Route

    from nustd.blob import BlobBackend


__all__ = ["blob_routes"]


def _harmless(
    serve: Callable[[Request], Awaitable[Response]],
) -> Callable[[Request], Awaitable[Response]]:
    """``serve``, but what is opened as a page of its own, as html or svg, is a stranger to the server.

    Its scripts don't run, and it can't ask the server for anything as an app
    does. Shown inside a page, as an image is, it looks as ever.
    """

    async def answer(request: Request) -> Response:
        response = await serve(request)
        response.headers["content-security-policy"] = "sandbox"
        return response

    return answer


@nu.host
def _Routes(store: BlobBackend) -> list[Route]:  # noqa: N802
    # Here, not at the top, as most who use blobs have no server.
    from starlette.routing import Route

    from nustd.blob.http.serving import routes

    return [
        Route(route.path, _harmless(route.endpoint), methods=["GET"])
        for route in routes(blobs, store)
        if "GET" in route.methods
    ]


def blob_routes() -> nu.List:
    """The Starlette routes that serve each blob at ``blobs.url(id)``, ranges too. They take no new ones.

    ::

        listen(session_cls=..., routes=blob_routes(), ...)

    They read the ``Blobs`` that is bound where this is, so that has to stay
    for as long as the server.
    """
    return nu.List(_Routes(nu.GetAttr(Blobs, "backend")))
