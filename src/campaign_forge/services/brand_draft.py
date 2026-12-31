"""A brand profile suggested from the brand's website, for a person to edit (ADR-055).

The page is untrusted text: it goes into one prompt as framed data, and the answer has to be
a brand profile. Nothing is stored but the run. Only the person who reads the draft can save
a brand.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from ..domain.brand import BrandProfile
from ..domain.scope import Scope
from ..domain.sources import SourceBundle
from ..exceptions import CapacityError, ConfigurationError, NotFoundError
from ..orchestration.brand_tasks import BRAND_DRAFT_ID, brand_draft
from ..orchestration.state import RunStatus
from ..security.url_safety import UnsafeURLError
from ..tools.fetch import PageReader
from ..tools.sources import load_source_url
from .runs import RunService

_STOPPED = "The server stopped before the draft was finished."
#: Websites that are read for one tenant, such as a team, at the same time. Each one keeps a
#: thread of the server waiting, for a minute if it is slow, and the other requests need
#: threads too.
MAX_READING = 2


@dataclass(frozen=True)
class BrandDraft:
    """``id`` is the run that writes the draft."""

    id: str
    running: bool
    profile: BrandProfile | None = None
    #: The page that was read, after its redirects.
    source: str | None = None
    #: How much of the page was used, if it was too long.
    cut: str = ""
    problem: str | None = None
    simulated: bool = False


class BrandDrafter:
    def __init__(self, runs: RunService, pages: PageReader) -> None:
        self._runs = runs
        self._pages = pages
        self._reading: Counter[Scope] = Counter()
        self._lock = threading.Lock()

    def start(self, scope: Scope, url: str) -> BrandDraft:
        """Read the page and let the brand strategist suggest a profile.

        Raises:
            ConfigurationError: if the page cannot be read.
            CapacityError: if too many runs are executing, or too many pages are being read.
        """
        address = url.strip()
        if "://" not in address:
            address = f"https://{address}"
        try:
            with self._place(scope):
                page = load_source_url(address, self._pages)
        except ConfigurationError as exc:
            if isinstance(exc.__cause__, UnsafeURLError):
                # Not the reason: it could say what a name means inside this network.
                raise ConfigurationError(
                    "This page cannot be read. Use the public address of a website."
                ) from exc
            raise
        bundle = SourceBundle(documents=(page,))
        run_id = self._runs.start(brand_draft(), {"sources": bundle}, scope=scope)
        return self.get(scope, run_id)

    @contextmanager
    def _place(self, scope: Scope) -> Iterator[None]:
        with self._lock:
            if self._reading[scope] >= MAX_READING:
                whom = "your team" if scope.person else "you"
                raise CapacityError(
                    f"{MAX_READING} websites are being read for {whom} already. "
                    "Try again in a minute."
                )
            self._reading[scope] += 1
        try:
            yield
        finally:
            with self._lock:
                self._reading[scope] -= 1

    def get(self, scope: Scope, draft_id: str) -> BrandDraft:
        # In this order: a run that has ended made its last checkpoint before.
        running = self._runs.is_running(draft_id, scope=scope)
        error = self._runs.error(draft_id, scope=scope)
        record = self._runs.record(draft_id, scope=scope)
        if record is None:
            if not running and error is None:
                raise NotFoundError(f"Draft {draft_id!r} not found.")
            return BrandDraft(draft_id, running, problem=error)
        if record.definition.id != BRAND_DRAFT_ID:
            raise NotFoundError(f"Draft {draft_id!r} not found.")
        if not running:
            # Not before: a lock has no scope, and an id from outside is no name for a file.
            running = self._runs.runs_elsewhere(draft_id)
            if not running and record.status is RunStatus.RUNNING:
                # The other server may have finished it since the record was read.
                record = self._runs.record(draft_id, scope=scope) or record
        result = record.outputs().get("brand")
        if result is None and not running:
            if record.status is RunStatus.RUNNING:
                # No server writes it any more. The reason of this status is a note such as
                # "resumed".
                error = error or _STOPPED
            else:
                step = next(iter(record.steps.values()))
                error = error or step.error or record.status_reason or _STOPPED
        page = record.inputs["sources"].as_model(SourceBundle).documents[0]
        return BrandDraft(
            draft_id,
            running and result is None,
            profile=result.as_model(BrandProfile) if result else None,
            source=page.origin,
            cut=page.cut,
            problem=error,
            simulated=result is not None and result.produced_by.provider == "fake",
        )
