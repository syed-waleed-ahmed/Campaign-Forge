"""The turn of a request at a provider that counts requests by the minute.

A free tier answers one request too many with HTTP 429. The request is sent again after a
wait, but by then it has used one of its tries, and so may the requests behind it. A request
over the limit therefore waits here for its turn, and the provider never has to refuse it.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

#: The time that a provider counts requests in, in seconds.
MINUTE = 60.0
#: A request takes a moment to arrive, and the minute of the provider starts at another second.
MARGIN = 5.0


class Pace:
    """At most ``per_minute`` requests start in any minute. One more gets a later turn."""

    def __init__(self, per_minute: int, *, clock: Callable[[], float] = time.monotonic) -> None:
        if per_minute < 1:
            raise ValueError("A pace needs at least one request a minute.")
        self.per_minute = per_minute
        self._clock = clock
        #: When the last ``per_minute`` requests start, the earliest first.
        self._starts: deque[float] = deque(maxlen=per_minute)
        self._lock = threading.Lock()

    def turn(self) -> float:
        """Take the next turn. Returns the seconds to wait for it: 0 if it is now.

        The turn is taken with the call, so the caller has to wait and then send, or the
        requests behind it wait for nothing.
        """
        with self._lock:
            now = self._clock()
            start = now
            if len(self._starts) == self.per_minute:
                start = max(now, self._starts[0] + MINUTE + MARGIN)
            self._starts.append(start)
        return start - now
