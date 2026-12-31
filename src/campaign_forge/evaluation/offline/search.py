"""A deterministic search tool, so that research runs offline with citable evidence."""

from __future__ import annotations

import hashlib

from ...domain.provenance import Evidence
from ...tools.base import ToolSpec

#: The competitor named in every simulated search result.
OFFLINE_COMPETITOR = "RivalCo"
OFFLINE_SEARCH_SPEC = ToolSpec(
    id="offline_search",
    name="Offline search (simulated)",
    description="Deterministic simulated search results for tests, evals and the offline demo.",
    network=False,
)


class OfflineSearch:
    """A deterministic search tool: two simulated reference results per query."""

    @property
    def spec(self) -> ToolSpec:
        return OFFLINE_SEARCH_SPEC

    def search(self, query: str, *, limit: int = 3) -> list[Evidence]:
        slug = hashlib.sha256(query.encode("utf-8")).hexdigest()[:8]
        results = [
            Evidence.create(
                source=f"offline://reference/{slug}/{n}",
                title=f"Simulated reference {n}: {query}",
                excerpt=(
                    f"Simulated background on {query}. Buyers in this category value durability "
                    f"and convenience. {OFFLINE_COMPETITOR} is a well-known alternative that "
                    "competes mainly on price."
                ),
            )
            for n in (1, 2)
        ]
        return results[:limit]
