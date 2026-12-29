"""Serves the built web app (``web/``) from the same address as the API it uses."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

#: Where ``npm run build`` puts the app. The folder is not in the repository.
WEB_ROOT = Path(__file__).resolve().parents[1] / "web_dist"
#: The addresses of the app. Every other unknown path keeps the API's 404.
_PAGES = ("/", "/login", "/campaigns/{rest:path}")
_HEADERS = {
    # The app needs nothing from elsewhere, and no page may put it in a frame.
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    # The page names the files of one build, so an old copy would ask for files that are gone.
    "Cache-Control": "no-cache",
}


class _Assets(StaticFiles):
    """Files with a hash of their content in the name: a browser never has to ask again."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def web_app_is_built(root: Path = WEB_ROOT) -> bool:
    return (root / "index.html").is_file()


def add_web_app(app: FastAPI, root: Path) -> None:
    if not web_app_is_built(root):
        return

    def page() -> FileResponse:
        return FileResponse(root / "index.html", headers=_HEADERS)

    for path in _PAGES:
        app.add_api_route(path, page, include_in_schema=False)
    app.mount("/assets", _Assets(directory=root / "assets"))
