"""The webhook for approved texts: signature, retries, restart, addresses and approvals."""

from __future__ import annotations

import base64
import importlib.util
import json
import logging
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.activity import ActivityKind
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.delivery import Delivery, DeliveryStatus, Destination
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    StorageError,
)
from campaign_forge.services import Platform
from campaign_forge.services import deliveries as queue_module
from campaign_forge.services.deliveries import RETRY_AFTER
from campaign_forge.services.webhooks import WebhookService
from campaign_forge.storage import CampaignStore, Database, DeliveryStore, deliveries
from campaign_forge.storage.database import applied_to
from campaign_forge.storage.migrations import MIGRATIONS
from campaign_forge.tools.webhook import Webhook, sign

ME = Scope.local()
OTHER = Scope(org_id="api", user_id="key-of-somebody")
SECRET = "whsec_" + base64.b64encode(b"a key of thirty-two bytes, not less").decode()
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
WAITING, DELIVERED, FAILED = (
    DeliveryStatus.WAITING,
    DeliveryStatus.DELIVERED,
    DeliveryStatus.FAILED,
)
TO_WEBHOOK = (Destination.WEBHOOK,)


# --------------------------------------------------------------------------- #
# A receiver on this computer
# --------------------------------------------------------------------------- #
class Receiver:
    """Notes what it gets, and answers with ``status``."""

    def __init__(self) -> None:
        self.status = 204
        self.location = ""
        self.delay = 0.0
        self.got: list[tuple[dict[str, str], bytes]] = []
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                receiver.got.append(({k.lower(): v for k, v in self.headers.items()}, body))
                time.sleep(receiver.delay)
                self.send_response(receiver.status)
                if receiver.location:
                    self.send_header("Location", receiver.location)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.02,))
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/hook/a-token-in-the-path"

    @property
    def ids(self) -> list[str]:
        return [headers["webhook-id"] for headers, _ in self.got]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    server = Receiver()
    yield server
    server.close()


class World:
    """A platform with one generated campaign, its approvals, and a clock."""

    def __init__(
        self,
        folder: Path,
        receiver: Receiver,
        scope: Scope = ME,
        language: str | None = None,
        **values: Any,
    ) -> None:
        self.scope = scope
        self.settings = Settings(  # type: ignore[call-arg]
            _env_file=None,
            **{
                "provider": "fake",
                "memory_db": folder / "campaign_forge.db",
                "runs_dir": folder / "runs",
                "webhook_url": receiver.url,
                "webhook_secret": SECRET,
                "webhook_private_hosts": "127.0.0.1",
                **values,
            },
        )
        self.platform = Platform(self.settings)
        self.now = NOW
        campaign = self.platform.campaigns.create(
            scope,
            name="Summer",
            workflow="email-sequence",
            brief=BriefDraft(
                product_name="EcoSip Bottle",
                product_description="An insulated bottle that keeps drinks cold.",
                target_audience="Commuters",
                goal="Orders",
                tone="Plain",
                channels=["email"],
                language=language,
            ),
        )
        self.platform.campaigns.generate(scope, campaign.id, revision=1)
        assert self.platform.runs.wait(60)
        texts = self.platform.campaigns.view(scope, campaign.id).content
        (content,) = (text for text in texts if text.item.name == "email")
        self.ids = (campaign.id, content.item.id)
        self.approved_at = self.approve()
        self.service = self.restarted()

    def restarted(self, settings: Settings | None = None) -> WebhookService:
        """The service as a new process has it, on the same database."""
        store = DeliveryStore(self.platform._database)
        return WebhookService(
            store,
            settings or self.settings,
            self.platform._approved_text,
            clock=lambda: self.now,
        )

    def approve(self) -> datetime:
        content = self.platform.launch.approve(self.scope, *self.ids, version=1)
        assert content.approval is not None
        return content.approval.approved_at

    def take_back(self) -> None:
        self.platform.launch.withdraw(self.scope, *self.ids, version=1)

    def change_brief(self, **changes: Any) -> None:
        campaign = self.platform.campaigns.view(self.scope, self.ids[0]).campaign
        brief = campaign.brief.model_copy(update=changes)
        self.platform.campaigns.update(
            self.scope, campaign.id, revision=campaign.revision, brief=brief
        )

    def send(self, version: int = 1) -> Delivery:
        return self.service.send(ME, *self.ids, version)

    def log(self) -> list[Delivery]:
        return self.service.page(ME, limit=50)[0]

    def history(self) -> list[tuple[ActivityKind, str]]:
        """What the campaign says about its deliveries, newest first."""
        entries, _ = self.platform.reviews.activity(ME, self.ids[0], limit=50)
        kinds = (ActivityKind.TEXT_DELIVERED, ActivityKind.DELIVERY_FAILED)
        found = [entry for entry in entries if entry.kind in kinds]
        assert all((e.by, e.item_id, e.version) == ("program", self.ids[1], 1) for e in found)
        return [(entry.kind, entry.note) for entry in found]


@pytest.fixture
def world(tmp_path: Path, receiver: Receiver) -> Iterator[World]:
    built = World(tmp_path, receiver)
    yield built
    built.platform.close()


def test_a_file_that_has_this_migration_still_gets_the_ones_before_it(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    some = tuple(migration for migration in MIGRATIONS if migration.number in (1, 7))
    Database(path, migrations=some).close()
    with closing(Database(path)) as database, database.read() as conn:
        assert applied_to(conn) == {migration.number for migration in MIGRATIONS}


def test_a_database_with_campaigns_gets_the_table_and_keeps_its_data(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(migration for migration in MIGRATIONS if migration.number < 7)
    brief = BriefDraft(product_name="EcoSip")
    with closing(Database(path, migrations=earlier)) as database, database.write() as conn:
        # As that version wrote it: the store of today knows columns that came later.
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) "
            "VALUES ('cmp-1', ?, ?, 'Summer', 'email-sequence', 'draft', ?, '[]', 1, ?, ?)",
            (ME.org_id, ME.user_id, brief.model_dump_json(), *["2026-12-01T08:00:00+00:00"] * 2),
        )
    with closing(Database(path)) as database:
        campaign = CampaignStore(database).get(ME, "cmp-1")
        assert (campaign.name, campaign.brief, campaign.revision) == ("Summer", brief, 1)
        assert DeliveryStore(database).page(ME, limit=1) == []
    (copy,) = tmp_path.glob("*.bak")
    assert copy.name.startswith(f"campaign_forge.db.v{earlier[-1].number}-")


# --------------------------------------------------------------------------- #
# The message
# --------------------------------------------------------------------------- #
def test_the_signature_is_that_of_the_specification() -> None:
    """The example of the Standard Webhooks libraries."""
    webhook = Webhook.configured("https://a.test", "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw")
    signature = sign(
        webhook.key, "msg_p5jXN8AQM9LWM0D4loKWxJek", 1614265330, b'{"test": 2432232314}'
    )
    assert signature == "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="


def test_the_receiver_learns_the_language_of_the_text(tmp_path: Path, receiver: Receiver) -> None:
    world = World(tmp_path, receiver, language="pt-BR")
    world.send()
    world.service.send_next()
    world.platform.close()
    assert json.loads(receiver.got[0][1])["data"]["language"] == "pt-BR"


def test_an_approved_text_is_sent_once(world: World, receiver: Receiver) -> None:
    delivery = world.send()
    assert (delivery.status, delivery.title) == (WAITING, "Email sequence")
    assert world.send() == delivery  # it is on its way already
    assert receiver.got == []  # nothing is sent while the person waits
    assert world.service.send_next() and not world.service.send_next()

    ((headers, body),) = receiver.got
    assert headers["webhook-id"] == delivery.id
    assert headers["webhook-timestamp"] == str(int(NOW.timestamp()))
    key = base64.b64decode(SECRET.removeprefix("whsec_"))
    signature = sign(key, delivery.id, int(NOW.timestamp()), body)
    assert headers["webhook-signature"] == signature
    message = json.loads(body)
    assert message["type"] == "text.approved"
    assert datetime.fromisoformat(message["timestamp"]) == world.approved_at
    assert message["timestamp"].endswith("+00:00")
    data = message["data"]
    assert (data["campaign_id"], data["content_id"]) == world.ids
    assert (data["campaign_name"], data["title"], data["version"]) == (
        "Summer",
        "Email sequence",
        1,
    )
    assert data["simulated"] is True
    assert data["language"] is None
    assert data["content"]["emails"][0]["subject"] in data["markdown"]

    (logged,) = world.log()
    assert (logged.status, logged.attempts, logged.http_status) == (DELIVERED, 1, 204)
    assert (logged.error, logged.next_attempt_at) == ("", None)
    assert "a-token-in-the-path" not in repr((world.service.state, logged))
    assert world.service.state.host == "127.0.0.1"


def test_only_a_text_that_a_person_approved_is_sent(world: World, receiver: Receiver) -> None:
    world.take_back()
    with pytest.raises(ConflictError, match="Version 1 is not approved"):
        world.send()
    world.approve()
    with pytest.raises(NotFoundError):
        world.send(version=2)
    with pytest.raises(NotFoundError):
        world.service.send(OTHER, *world.ids, 1)
    world.send()
    world.take_back()  # before it was sent
    assert world.service.send_next()
    assert receiver.got == []
    assert (world.log()[0].status, world.log()[0].attempts) == (FAILED, 1)
    assert "no longer approved" in world.log()[0].error
    with pytest.raises(NotFoundError):
        world.service.repeat(OTHER, world.log()[0].id)
    assert world.service.page(OTHER, limit=5) == ([], None)


def test_an_approval_for_an_older_brief_sends_nothing(world: World, receiver: Receiver) -> None:
    receiver.status = 503
    world.send()
    assert world.service.send_next() and len(receiver.got) == 1
    world.change_brief(tone="Loud")  # while the text waits for its next attempt
    world.now += RETRY_AFTER[0]
    assert world.service.send_next() and len(receiver.got) == 1
    assert (world.log()[0].status, world.log()[0].error[:9]) == (FAILED, "Not sent:")
    with pytest.raises(ConflictError, match="not approved for the campaign as it is now"):
        world.send()
    world.approve()  # it is still right
    receiver.status = 200
    world.service.repeat(ME, world.log()[0].id)
    assert world.service.send_next() and len(receiver.got) == 2


def test_an_approval_for_an_older_brand_sends_nothing(world: World, receiver: Receiver) -> None:
    brand = world.platform.brands.create(ME, BrandProfile(name="EcoSip", voice="Plain")).brand
    revision = world.platform.campaigns.view(ME, world.ids[0]).campaign.revision
    world.send()
    world.platform.campaigns.update(ME, world.ids[0], revision=revision, brand_id=brand.id)
    assert world.service.send_next() and receiver.got == []
    assert world.log()[0].error.startswith("Not sent:")
    world.approve()
    world.send()
    assert world.service.send_next() and len(receiver.got) == 1
    world.platform.brands.ban_term(ME, brand.id, "cheap")
    with pytest.raises(ConflictError, match="not approved for the campaign as it is now"):
        world.send()


def test_the_history_names_the_member_who_sent_it(world: World, receiver: Receiver) -> None:
    ada, bea = (ME.model_copy(update={"person": name}) for name in ("Ada", "Bea"))
    receiver.status = 400  # is not tried again
    sent = world.service.send(ada, *world.ids, 1)
    assert sent.sent_by == "Ada" and world.service.send_next()
    receiver.status = 200
    assert world.service.repeat(bea, sent.id).sent_by == "Bea" and world.service.send_next()
    assert world.service.repeat(ME, sent.id).sent_by is None and world.service.send_next()
    entries, _ = world.platform.reviews.activity(ME, world.ids[0], limit=3)
    assert [entry.person for entry in entries] == [None, "Bea", "Ada"]
    assert not any(name in body for _, body in receiver.got for name in (b"Ada", b"Bea"))


def test_the_archive_stops_no_delivery(world: World, receiver: Receiver) -> None:
    """It only hides the campaign. To stop a delivery, a person takes the approval back."""
    world.send()
    world.platform.manager.set_archived(ME, world.ids[0], True)
    assert world.service.send_next() and world.service.repeat(ME, world.log()[0].id)
    assert world.service.send_next() and len(receiver.got) == 2


def test_the_copy_of_a_campaign_has_no_deliveries(world: World, receiver: Receiver) -> None:
    world.send()
    copy = world.platform.manager.duplicate(ME, world.ids[0], texts=True)
    assert world.service.page(ME, limit=5, campaign_id=copy.id) == ([], None)
    assert len(world.log()) == 1


def test_a_deleted_campaign_takes_its_deliveries_along(world: World, receiver: Receiver) -> None:
    world.send()
    world.platform.manager.delete(ME, world.ids[0])
    assert world.log() == [] and not world.service.send_next() and receiver.got == []


# --------------------------------------------------------------------------- #
# Retries
# --------------------------------------------------------------------------- #
def test_a_failed_attempt_is_made_again_after_growing_pauses(
    world: World, receiver: Receiver
) -> None:
    receiver.status = 503
    delivery = world.send()
    pauses = []
    while world.service.send_next():
        (logged,) = world.log()
        if logged.next_attempt_at is None:
            break
        assert (logged.status, logged.error) == (WAITING, "The receiver answered HTTP 503.")
        pauses.append(logged.next_attempt_at - world.now)
        world.now = logged.next_attempt_at - timedelta(milliseconds=1)
        assert not world.service.send_next()  # not before its time
        world.now = logged.next_attempt_at
    assert tuple(pauses) == RETRY_AFTER and pauses == sorted(pauses)
    assert (logged.status, logged.attempts) == (FAILED, len(RETRY_AFTER) + 1)
    assert receiver.ids == [delivery.id] * (len(RETRY_AFTER) + 1)
    # Each attempt says when it was made, so a receiver can refuse an old one.
    assert len({headers["webhook-timestamp"] for headers, _ in receiver.got}) == len(receiver.got)

    receiver.status = 200
    repeated = world.service.repeat(ME, delivery.id)
    assert (repeated.status, repeated.error, repeated.http_status) == (WAITING, "", None)
    assert world.service.repeat(ME, delivery.id).id == delivery.id  # asked for twice
    assert world.service.send_next()
    assert [(d.id, d.status) for d in world.log()] == [(delivery.id, DELIVERED)]
    # What was delivered is a new message, so the receiver does not take it for the old one.
    again = world.service.repeat(ME, delivery.id)
    assert again.id != delivery.id and world.service.send_next()
    assert receiver.ids[-1] == again.id
    # The campaign keeps how each of them ended, and not every attempt.
    assert world.history() == [
        (ActivityKind.TEXT_DELIVERED, ""),
        (ActivityKind.TEXT_DELIVERED, ""),
        (ActivityKind.DELIVERY_FAILED, "The receiver answered HTTP 503."),
    ]


@pytest.mark.parametrize(
    ("status", "retried"), [(400, False), (404, False), (410, False), (408, True), (429, True)]
)
def test_an_answer_that_will_not_change_is_not_asked_for_again(
    world: World, receiver: Receiver, status: int, retried: bool
) -> None:
    receiver.status = status
    world.send()
    assert world.service.send_next()
    assert world.log()[0].status is (WAITING if retried else FAILED)
    assert world.log()[0].http_status == status


def test_nobody_answers(
    world: World, receiver: Receiver, monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr("campaign_forge.tools.webhook._TIMEOUT_S", 0.2)
    receiver.delay = 0.6
    world.send()
    assert world.service.send_next()
    assert "No answer within" in world.log()[0].error and world.log()[0].status is WAITING
    monkeypatch.undo()
    receiver.close()
    world.now += RETRY_AFTER[0]
    assert world.service.send_next()
    assert "No connection (Connect" in world.log()[0].error
    for secret in ("a-token-in-the-path", SECRET):
        assert secret not in caplog.text and secret not in repr(world.log())


def test_a_restart_goes_on_where_the_last_server_stopped(world: World, receiver: Receiver) -> None:
    receiver.status = 500
    world.send()
    assert world.service.send_next()
    receiver.status = 200
    world.now += RETRY_AFTER[0]
    assert world.restarted().send_next()
    assert world.log()[0].status is DELIVERED and len(set(receiver.ids)) == 1

    # A server that dies in the middle of an attempt: the next one makes it again.
    receiver.status = 500
    world.send()
    assert world.service.send_next() and world.log()[0].error
    receiver.status = 200
    world.now += RETRY_AFTER[0]
    store = DeliveryStore(world.platform._database)
    until = world.now + timedelta(minutes=2)
    assert store.claim(TO_WEBHOOK, at=world.now, until=until) is not None
    logged = world.log()[0]  # on its way, and no longer waiting because of an error
    assert (logged.status, logged.error, logged.http_status) == (WAITING, "", None)
    assert not world.restarted().send_next()  # it may still be running
    world.now += timedelta(minutes=2)
    assert world.restarted().send_next()
    assert world.log()[0].status is DELIVERED


def test_a_text_that_waited_for_a_day_is_not_sent(world: World, receiver: Receiver) -> None:
    world.send()
    world.now += timedelta(hours=25)
    assert world.restarted().send_next()
    assert receiver.got == [] and "more than a day" in world.log()[0].error
    world.service.repeat(ME, world.log()[0].id)
    assert world.service.send_next() and len(receiver.got) == 1


# --------------------------------------------------------------------------- #
# In the background
# --------------------------------------------------------------------------- #
def _until(condition: Any) -> None:
    end = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


def test_the_server_sends_by_itself(world: World, receiver: Receiver) -> None:
    world.send()  # left by an earlier server
    world.service.start()
    world.service.start()  # no second thread
    _until(lambda: world.log()[0].status is DELIVERED)
    receiver.delay = 0.5
    start = time.monotonic()
    world.send()
    assert time.monotonic() - start < 0.3  # the person does not wait for the receiver
    _until(lambda: len(receiver.got) == 2)
    world.service.close()
    assert [d.status for d in world.log()] == [DELIVERED, DELIVERED]


def test_a_problem_of_the_database_does_not_stop_the_sender(
    world: World, receiver: Receiver, monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    monkeypatch.setattr(queue_module, "_POLL_S", 0.01)
    failed = threading.Event()
    claim = DeliveryStore.claim

    def locked(self: DeliveryStore, *destinations: Any, **times: datetime) -> Any:
        if not failed.is_set():
            failed.set()
            raise StorageError("database is locked")
        return claim(self, *destinations, **times)

    monkeypatch.setattr(DeliveryStore, "claim", locked)
    world.send()
    world.service.start()
    _until(lambda: world.log()[0].status is DELIVERED)
    world.service.close()
    assert "The webhook could not send." in caplog.text


def test_sending_at_approval_is_off_unless_it_is_turned_on(
    world: World, receiver: Receiver, monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    world.approve()
    assert world.log() == []
    world.platform.webhooks._on_approval = True
    world.approve()
    assert [d.version for d in world.log()] == [1]

    # Whatever goes wrong, the approval stands.
    def full(*args: Any, **values: Any) -> Delivery:
        raise CapacityError("too many")

    world.take_back()
    monkeypatch.setattr(DeliveryStore, "add", full)
    assert world.approve() >= world.approved_at  # the clock of Windows moves in steps of 16 ms
    assert "could not be queued" in caplog.text


# --------------------------------------------------------------------------- #
# Where it may go
# --------------------------------------------------------------------------- #
def _answers(*addresses: str) -> Any:
    return lambda host, port: addresses


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"])
def test_a_private_address_needs_the_word_of_the_owner(receiver: Receiver, address: str) -> None:
    webhook = Webhook(f"https://hooks.test:{receiver.port}/x", b"k", resolver=_answers(address))
    answer = webhook.send("msg_1", 1, b"{}")
    assert "private address" in answer.error and not answer.temporary
    assert "/x" not in answer.error


def test_a_redirect_is_not_followed(world: World, receiver: Receiver) -> None:
    receiver.status, receiver.location = 307, f"http://127.0.0.1:{receiver.port}/internal"
    world.send()
    assert world.service.send_next()
    assert len(receiver.got) == 1
    assert (world.log()[0].status, world.log()[0].http_status) == (FAILED, 307)
    assert "not followed" in world.log()[0].error


def test_a_name_that_is_not_found_may_be_found_later() -> None:
    def fails(host: str, port: int) -> list[str]:
        raise socket.gaierror("no such host")

    answer = Webhook("https://hooks.test/x", b"k", resolver=fails).send("msg_1", 1, b"{}")
    assert answer.error == "hooks.test was not found." and answer.temporary


@pytest.mark.parametrize(
    ("url", "secret", "reason"),
    [
        ("http://hooks.test/token", SECRET, "must start with https://"),
        ("ftp://hooks.test/token", SECRET, "must start with https://"),
        ("https:///token", SECRET, "must start with https://"),
        ("https://[broken/token", SECRET, "is not an address"),
        ("https://hooks.test:port/token", SECRET, "is not an address"),
        ("https://me:pass@hooks.test/token", SECRET, "a user name or a password"),
        ("https://hooks.test/token", "", "CF_WEBHOOK_SECRET must be whsec_"),
        ("https://hooks.test/token", "whsec_c2hvcnQ=", "CF_WEBHOOK_SECRET must be whsec_"),
        ("https://hooks.test/token", "whsec_%%%", "CF_WEBHOOK_SECRET must be whsec_"),
        ("https://hooks.test/token", SECRET[6:], "CF_WEBHOOK_SECRET must be whsec_"),
    ],
)
def test_a_wrong_setting_turns_it_off_and_says_why(
    world: World, url: str, secret: str, reason: str, caplog: Any
) -> None:
    with pytest.raises(ConfigurationError, match=reason) as refused:
        Webhook.configured(url, secret)
    assert "token" not in str(refused.value)
    wrong = Settings(  # type: ignore[call-arg]
        _env_file=None, webhook_url=url, webhook_secret=secret or None
    )
    service = world.restarted(wrong)
    assert service.state.host is None and reason in str(service.state.problem)
    assert "The webhook is off" in caplog.text
    with pytest.raises(ConflictError, match=reason):
        service.send(ME, *world.ids, 1)
    service.start()
    assert not service.send_next()


# --------------------------------------------------------------------------- #
# The log
# --------------------------------------------------------------------------- #
def test_the_log_is_read_in_pages_and_has_an_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deliveries, "MAX_DELIVERIES_PER_SCOPE", 4)
    with closing(Database(tmp_path / "log.db")) as database:
        store = DeliveryStore(database)
        with database.write() as conn:  # the texts that are delivered
            conn.executemany(
                "INSERT INTO content_items VALUES (?, ?, ?, 'cmp-1', ?, 'content.ads@1', ?)",
                [
                    (f"item-{number}", scope.org_id, scope.user_id, str(number), NOW.isoformat())
                    for number, scope in ((0, ME), (1, ME), (9, OTHER))
                ],
            )

        def add(n: int, scope: Scope = ME) -> Delivery:
            at = NOW + timedelta(seconds=n)
            return store.add(
                scope,
                "cmp-1",
                f"item-{9 if scope == OTHER else n % 2}",
                n,
                campaign_name="S",
                title="E",
                at=at,
            )

        def finish(n: int) -> None:
            store.finish(
                ME, added[n - 1], FAILED, http_status=None, error="x", next_attempt_at=None
            )

        added = [add(n) for n in range(1, 5)]
        add(9, OTHER)
        with pytest.raises(CapacityError):  # nothing that waits is dropped
            add(5)
        finish(1)
        finish(3)
        add(5)
        assert [d.version for d in store.page(ME, limit=9)] == [5, 4, 3, 2]
        first = store.page(ME, limit=2)
        assert [d.version for d in store.page(ME, limit=9, before=first[-1].id)] == [3, 2]
        assert [d.version for d in store.page(ME, limit=9, item_id="item-0")] == [4, 2]
        assert store.page(ME, limit=9, campaign_id="cmp-2") == []
        with pytest.raises(NotFoundError):
            store.page(OTHER, limit=9, before=first[-1].id)
        # Neither another user nor a late answer changes a delivery.
        late = {"error": "", "next_attempt_at": None}
        assert not store.finish(OTHER, added[3], FAILED, http_status=1, **late)
        assert not store.finish(ME, added[2], DELIVERED, http_status=2, **late)
        assert store.get(ME, added[3].id).status is WAITING
        assert store.get(ME, added[2].id).status is FAILED

        CampaignStore(database).delete_scope(ME)
        assert store.page(ME, limit=9) == [] and len(store.page(OTHER, limit=9)) == 1


# --------------------------------------------------------------------------- #
# The receiver in examples/
# --------------------------------------------------------------------------- #
def _example() -> Any:
    path = Path(__file__).parents[1] / "examples" / "webhook_receiver.py"
    spec = importlib.util.spec_from_file_location("webhook_receiver", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_example_takes_a_genuine_message_only(monkeypatch: pytest.MonkeyPatch) -> None:
    is_genuine = _example().is_genuine
    monkeypatch.setattr(time, "time", lambda: 1_000_000.0)
    key = base64.b64decode(SECRET.removeprefix("whsec_"))

    def headers(moment: int = 1_000_000, **changed: str) -> dict[str, str]:
        signature = sign(key, "msg_1", moment, b"text")
        values = {"id": "msg_1", "timestamp": str(moment), "signature": signature, **changed}
        return {f"webhook-{name}": value for name, value in values.items()}

    assert is_genuine(SECRET, headers(), b"text")
    assert is_genuine(SECRET, headers(signature=f"v1,x {headers()['webhook-signature']}"), b"text")
    for wrong in (
        headers(id="msg_2"),
        headers(timestamp="1000001"),
        headers(timestamp="now"),
        headers(signature="v1,"),
        headers(moment=1_000_000 - 301),
        {},
    ):
        assert not is_genuine(SECRET, wrong, b"text")
    assert not is_genuine(SECRET, headers(), b"another text")
    assert not is_genuine("whsec_" + base64.b64encode(b"x" * 32).decode(), headers(), b"text")


def test_the_example_receives_a_text_once(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    example = _example()
    example.Receiver.secret = SECRET
    example.Receiver.log_message = lambda *args: None
    server = HTTPServer(("127.0.0.1", 0), example.Receiver)
    thread = threading.Thread(target=server.serve_forever, args=(0.02,))
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        webhook = Webhook.configured(url, SECRET, ["127.0.0.1"])
        world.now = datetime.now(timezone.utc)
        world.service._webhook = webhook
        delivery = world.send()
        assert world.service.send_next()
        assert (world.log()[0].status, world.log()[0].http_status) == (DELIVERED, 204)
        said = capsys.readouterr().out
        assert "Summer: Email sequence, version 1" in said
        moment, body = int(world.now.timestamp()), b'{"data": "again"}'
        assert webhook.send(delivery.id, moment, body).http_status == 204
        assert capsys.readouterr().out == ""
        stranger = Webhook.configured(
            url, "whsec_" + base64.b64encode(b"x" * 32).decode(), ["127.0.0.1"]
        )
        assert stranger.send("msg_x", moment, body).http_status == 401
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #
def test_the_endpoints(tmp_path: Path, receiver: Receiver) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from campaign_forge.api import create_app
    from campaign_forge.api.gate import scope_for

    mine, theirs = {"X-API-Key": "key-mine-0123456789"}, {"X-API-Key": "key-theirs-0123456789"}
    keys = f"{mine['X-API-Key']},{theirs['X-API-Key']}"
    world = World(tmp_path, receiver, scope=scope_for(mine["X-API-Key"]), api_keys=keys)
    with TestClient(create_app(world.settings, platform=world.platform)) as client:

        def ask(method: str, path: str, headers: Any = mine, **body: Any) -> Any:
            return client.request(method, f"/api/v2{path}", headers=headers, json=body or None)

        state = ask("GET", "/webhook").json()
        assert state == {"host": "127.0.0.1", "problem": None, "on_approval": False}
        assert ask("GET", "/webhook", headers={}).status_code == 401
        text = f"/campaigns/{world.ids[0]}/content/{world.ids[1]}"
        path = f"{text}/deliveries"
        assert ask("POST", path, headers=theirs, version=1).status_code == 404

        assert ask("DELETE", f"{text}/approval?version=1").status_code == 200
        refused = ask("POST", path, version=1)
        assert refused.status_code == 409 and "not approved" in refused.text
        assert ask("POST", path, version=0).status_code == 422
        assert ask("POST", f"{text}/approval", version=1).status_code == 200
        queued = ask("POST", path, version=1)
        assert queued.status_code == 202, queued.text
        assert (queued.json()["content_id"], queued.json()["status"]) == (world.ids[1], "waiting")
        _until(lambda: ask("GET", "/webhook/deliveries").json()["items"][0]["status"] != "waiting")
        listed = ask("GET", f"/webhook/deliveries?content_id={world.ids[1]}").json()
        assert [d["status"] for d in listed["items"]] == ["delivered"]
        assert listed["next_before"] is None

        repeated = ask("POST", f"/webhook/deliveries/{queued.json()['id']}/repeat")
        assert repeated.status_code == 202 and repeated.json()["id"] != queued.json()["id"]
        _until(lambda: len(receiver.got) == 2)
        page = ask("GET", "/webhook/deliveries?limit=1").json()
        assert page["next_before"] == page["items"][0]["id"] == repeated.json()["id"]
        following = ask("GET", f"/webhook/deliveries?before={page['next_before']}").json()
        assert [d["id"] for d in following["items"]] == [queued.json()["id"]]

        assert ask("GET", "/webhook/deliveries", headers=theirs).json()["items"] == []
        again = f"/webhook/deliveries/{queued.json()['id']}/repeat"
        assert ask("POST", again, headers=theirs).status_code == 404


def test_a_server_without_a_webhook_sends_nothing(world: World, receiver: Receiver) -> None:
    off = world.restarted(Settings(_env_file=None))  # type: ignore[call-arg]
    assert (off.state.host, off.state.problem) == (None, None)
    with pytest.raises(ConflictError, match="No webhook is set up"):
        off.send(ME, *world.ids, 1)
    off.start()
    off.close()
    assert receiver.got == []
