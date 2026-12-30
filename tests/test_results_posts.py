"""The numbers of posts in Buffer and emails in Brevo, for the results of a campaign (ADR-075).

Everything here is asked of a stand-in. No published post and no sent email was read yet.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from campaign_forge.domain.delivery import Destination
from campaign_forge.exceptions import NotFoundError
from tests.campaign_data import ME, OTHER
from tests.fake_services import FakeServices, Trouble, fake_services
from tests.test_connectors import DELIVERED, UNKNOWN, World

BUFFER, BREVO = Destination.BUFFER, Destination.BREVO


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


@pytest.fixture
def world(tmp_path: Path, fake: FakeServices) -> Iterator[World]:
    built = World(tmp_path, fake)
    yield built
    built.platform.close()


# --------------------------------------------------------------------------- #
# What was sent from here
# --------------------------------------------------------------------------- #
def test_every_post_that_was_made_is_known_and_every_one_that_may_be_there(
    world: World, fake: FakeServices
) -> None:
    first = world.post()
    world.sent()
    world.now += timedelta(minutes=1)
    world.post(after=first.id)  # a second one for the same channel, on purpose
    world.sent()
    world.now += timedelta(minutes=1)
    fake.trouble += [Trouble(503, "busy"), Trouble(400, {})]
    world.post("fb", 4)
    world.sent()  # nobody knows
    world.post("x", 3)
    world.sent()  # refused
    world.post("ig", 2)  # still waits
    made = world.store.made(ME, world.campaign, BUFFER)
    assert [(d.part, d.target, d.remote_id, d.status) for d in made] == [
        (4, "fb", None, UNKNOWN),
        (1, "li", "post-2", DELIVERED),
        (1, "li", "post-1", DELIVERED),
    ]
    assert world.store.made(ME, world.campaign, BREVO) == []
    with pytest.raises(NotFoundError, match="Campaign"):
        world.store.made(OTHER, world.campaign, BUFFER)
