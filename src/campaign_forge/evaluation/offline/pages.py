"""A sample page in place of every website, so that a brand draft can be tried offline."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from ...providers.base import CompletionRequest
from ...security.url_safety import UnsafeURLError
from .request import prompt_of

_SAMPLE = "Simulated page of {site}. Nothing was read from the website."
_SITE_RE = re.compile(re.escape(_SAMPLE).replace(r"\{site\}", r"(\S+)"))


class OfflinePages:
    """Reads no website. It answers every address with the same short sample page."""

    def fetch_text(self, url: str) -> tuple[str, str, str]:
        try:
            site = (urlsplit(url).hostname or "example.org").removeprefix("www.")
        except ValueError as exc:
            raise UnsafeURLError(f"Invalid URL: {exc}") from exc
        text = _SAMPLE.format(site=site) + " We make things that last. We talk plainly."
        return url, f"Simulated page of {site}", text


def site_of(request: CompletionRequest) -> str | None:
    """The website whose sample page is in the request."""
    match = _SITE_RE.search(prompt_of(request))
    return match.group(1) if match else None
