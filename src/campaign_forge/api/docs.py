"""``/docs``: the interactive documentation of the API, with the code of Swagger UI pinned.

FastAPI's own page loads "version 5" from a CDN, whatever that is today. The page has the
address of the web app, so that code could use the session of whoever is signed in. Here the
version is exact and the browser checks its hash, so a changed file does not run.
"""

from __future__ import annotations

import base64
import hashlib
import html

from fastapi import FastAPI
from starlette.responses import HTMLResponse

#: To update: change the version, and take the hashes from
#: ``curl -s <address> | openssl dgst -sha384 -binary | base64``.
_CDN = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0"
_SCRIPT = f"{_CDN}/swagger-ui-bundle.js"
_SCRIPT_HASH = "sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"
_STYLE = f"{_CDN}/swagger-ui.css"
_STYLE_HASH = "sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc"
#: The address is relative, so it also works behind a proxy that adds a prefix.
_START = 'SwaggerUIBundle({url: "openapi.json", dom_id: "#swagger-ui", deepLinking: true});'
_START_HASH = "sha256-" + base64.b64encode(hashlib.sha256(_START.encode()).digest()).decode()
_POLICY = (
    f"default-src 'none'; script-src {_SCRIPT} '{_START_HASH}'; "
    # Swagger UI writes styles into its elements.
    f"style-src {_STYLE} 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def add_docs(app: FastAPI) -> None:
    page = (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(app.title)}</title>\n"
        f'<link rel="stylesheet" href="{_STYLE}" integrity="{_STYLE_HASH}" '
        'crossorigin="anonymous">\n</head>\n<body>\n<div id="swagger-ui"></div>\n'
        f'<script src="{_SCRIPT}" integrity="{_SCRIPT_HASH}" crossorigin="anonymous"></script>\n'
        f"<script>{_START}</script>\n</body>\n</html>\n"
    )

    def docs() -> HTMLResponse:
        return HTMLResponse(page, headers={"Content-Security-Policy": _POLICY})

    app.add_api_route("/docs", docs, include_in_schema=False)
