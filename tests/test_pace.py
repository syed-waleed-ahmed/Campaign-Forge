"""The turn of a request at a provider that counts requests by the minute (ADR-079)."""

from __future__ import annotations

import pytest

from campaign_forge.providers.pace import MARGIN, MINUTE, Pace

TURN = MINUTE + MARGIN


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _start(pace: Pace, clock: _Clock) -> float:
    """Wait for a turn as a request does. Returns when the request starts."""
    while (wait := pace.turn()) > 0:
        clock.now += wait
    return clock.now


def test_requests_within_the_limit_do_not_wait() -> None:
    pace = Pace(3, clock=_Clock())
    assert [pace.turn() for _ in range(3)] == [0, 0, 0]


def test_the_request_over_the_limit_waits_until_the_first_is_a_minute_old() -> None:
    clock = _Clock()
    pace = Pace(3, clock=clock)
    for _ in range(3):
        pace.turn()
        clock.now += 10
    # The first went 30 seconds ago, so the fourth goes when that is a minute and a margin.
    assert pace.turn() == pytest.approx(TURN - 30)


def test_a_request_that_waits_has_taken_no_turn() -> None:
    clock = _Clock()
    pace = Pace(1, clock=clock)
    assert pace.turn() == 0
    assert [pace.turn(), pace.turn()] == pytest.approx([TURN, TURN])
    clock.now += TURN
    # One turn is free now, and the request that asks first takes it.
    assert [pace.turn(), pace.turn()] == pytest.approx([0, TURN])


def test_a_burst_goes_out_in_groups_of_the_limit() -> None:
    clock = _Clock()
    pace = Pace(2, clock=clock)
    began = clock.now
    starts = [_start(pace, clock) - began for _ in range(7)]
    assert starts == pytest.approx([0, 0, TURN, TURN, 2 * TURN, 2 * TURN, 3 * TURN])


def test_no_minute_has_more_starts_than_the_limit() -> None:
    clock = _Clock()
    pace = Pace(4, clock=clock)
    starts = []
    for step in range(60):
        clock.now += (step % 7) * 1.5  # sometimes at once, sometimes after a pause
        starts.append(_start(pace, clock))
    assert starts == sorted(starts)
    for first, fifth in zip(starts, starts[4:], strict=False):
        assert fifth - first >= TURN


def test_a_turn_counts_from_the_moment_it_is_taken() -> None:
    """A request that waited for something else before it asked starts late, and that counts."""
    clock = _Clock()
    pace = Pace(2, clock=clock)
    began = clock.now
    assert pace.turn() == 0
    clock.now += 10
    assert pace.turn() == 0
    later = [_start(pace, clock) - began, _start(pace, clock) - began]
    assert later == pytest.approx([TURN, 10 + TURN])


def test_after_a_quiet_minute_nothing_waits() -> None:
    clock = _Clock()
    pace = Pace(2, clock=clock)
    assert [pace.turn(), pace.turn()] == [0, 0]
    clock.now += TURN
    assert [pace.turn(), pace.turn()] == [0, 0]


def test_a_pace_needs_a_request_a_minute() -> None:
    with pytest.raises(ValueError, match="at least one request"):
        Pace(0)
