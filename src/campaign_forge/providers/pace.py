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
    """At most ``per_minute`` requests start in any minute. One more waits for its turn."""

    def __init__(self, per_minute: int, *, clock: Callable[[], float] | None = None) -> None:
        if per_minute < 1:
            raise ValueError("A pace needs at least one request a minute.")
        self.per_minute = per_minute
        self._clock = clock or time.monotonic
        #: When the last ``per_minute`` requests started, the earliest first.
        self._starts: deque[float] = deque(maxlen=per_minute)
        self._lock = threading.Lock()

    def turn(self) -> float:
        """Take a turn if there is one now. Returns 0 then, else the seconds until there is one.

        The turn counts from this moment, so ask right before the request is sent, after every
        other wait. A request that took its turn and then waited for something else would start
        later than its turn says, and the requests of the next minute could follow it too
        closely. While the answer is not 0 nothing is taken: wait and ask again.
        """
        with self._lock:
            now = self._clock()
            if len(self._starts) == self.per_minute:
                wait = self._starts[0] + MINUTE + MARGIN - now
                if wait > 0:
                    return wait
            self._starts.append(now)
            return 0.0
