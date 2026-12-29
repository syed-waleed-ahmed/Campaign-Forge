"""Approving texts, the launch check, the status of a campaign and its log (ADR-049)."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.agents.schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    SOCIAL_KIND,
)
from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.campaign import BriefDraft, CampaignDates, CampaignStatus
from campaign_forge.domain.facts import Fact, FactKind
from campaign_forge.evaluation.facts import FactSheet
from campaign_forge.evaluation.launch import LaunchCheck, LaunchRule, LaunchText, check_launch
from campaign_forge.exceptions import ConflictError, InvalidEditError
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.campaigns import Content
from campaign_forge.services.limits import shown_lengths, text_limits
from campaign_forge.services.reviews import published

ME = Scope.local()
NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
DATES = CampaignDates(start=date(2027, 3, 1), end=date(2027, 3, 14))
BRIEF = BriefDraft(
    product_name="EcoSip Reusable Bottle",
    product_description="An insulated bottle for 29 EUR.",
    target_audience="commuters",
    goal="drive summer sales",
    tone="fresh, practical",
    channels=["instagram", "email"],
)


# --------------------------------------------------------------------------- #
# The rules
# --------------------------------------------------------------------------- #
def _launch_text(kind: str, data: dict[str, Any], **values: Any) -> LaunchText:
    return LaunchText(
        **{"id": "itm", "title": "Text", "approved": True, "outdated_by": (), **values},
        kind=kind,
        data=data,
    )


def _emails(*bodies: str, **fields: Any) -> dict[str, Any]:
    return {
        "name": "Launch",
        "emails": [
            {
                "send_day": number * 2,
                "purpose": "",
                "subject": "News",
                "preview_text": "",
                "body": body,
                "call_to_action": "Shop now",
                **fields,
            }
            for number, body in enumerate(bodies)
        ],
    }


def _rule(check: LaunchCheck, rule_id: str) -> LaunchRule:
    return next(rule for rule in check.rules if rule.id == rule_id)


def _places(rule: LaunchRule) -> list[tuple[str, str]]:
    return [(finding.path, finding.quote) for finding in rule.findings]


def _fact(kind: FactKind, value: str, *former: str) -> Fact:
    return Fact(
        id="fct",
        campaign_id="cmp",
        label="Price",
        kind=kind,
        value=value,
        former=former,
        created_at=NOW,
        updated_at=NOW,
    )


def test_a_finished_campaign_passes_every_rule() -> None:
    text = _launch_text(EMAIL_KIND, _emails("See https://eco.shop for 29 EUR.", "www.eco.shop"))
    check = check_launch([text], FactSheet((), BRIEF, DATES), DATES)
    assert {rule.id: rule.status for rule in check.rules} == {
        "approved": "passed",
        "current": "passed",
        "complete": "passed",
        "limits": "passed",
        "prices": "passed",
        "figures": "passed",
        "properties": "passed",
        "links": "passed",
        "dates": "passed",
    }
    assert check.open_points == 0


def test_the_texts_of_the_plan_are_caught() -> None:
    """The ads that passed every check before this one existed (addition B of the plan)."""
    ads = {
        "variants": [
            {
                "platform": "instagram",
                "headline": "Bottles in [City]",
                "primary_text": "Hi {first_name}, now 39 EUR at www.example.com. Ends TBD.",
                "description": "",
                "call_to_action": "Shop now",
            }
        ]
    }
    text = _launch_text(
        ADS_KIND, ads, id="itm-ads", title="Ads", approved=False, outdated_by=("brief",)
    )
    check = check_launch([text], FactSheet((), BRIEF, DATES), DATES)
    assert _places(_rule(check, "approved")) == _places(_rule(check, "current")) == [("", "")]
    assert _places(_rule(check, "complete")) == [
        ("variants.0.headline", "[City]"),
        ("variants.0.primary_text", "{first_name}"),
        ("variants.0.primary_text", "www.example.com"),
        ("variants.0.primary_text", "TBD"),
    ]
    assert _places(_rule(check, "prices")) == [("variants.0.primary_text", "39 EUR")]
    assert {f.title for rule in check.rules for f in rule.findings} == {"Ads"}
    assert check.open_points == 7


def test_what_a_person_marked_as_right_is_not_open() -> None:
    text = _launch_text(
        CORE_COPY_KIND,
        {"body_copy": "Hi {first_name}, 39 EUR"},
        accepted=frozenset({"field:{first_name}", "price:39:EUR"}),
    )
    assert check_launch([text], FactSheet((), BRIEF), CampaignDates()).open_points == 0


def _cut_off(kind: str, data: dict[str, Any]) -> list[tuple[str, str]]:
    text = _launch_text(kind, data, shown=shown_lengths(kind, data))
    rule = _rule(check_launch([text], FactSheet(), DATES), "limits")
    return [(finding.path, finding.message) for finding in rule.findings]


def test_a_text_that_is_cut_off_is_named_with_its_field() -> None:
    ad = {"platform": "Instagram Stories", "headline": "x" * 41, "primary_text": "y" * 125}
    other = {"platform": "billboard", "headline": "x" * 400, "primary_text": "y"}
    assert _cut_off(ADS_KIND, {"variants": [other, ad]}) == [
        ("variants.1.headline", "41 characters. After about 40 it is cut off."),
    ]
    emails = _emails("Hi", subject="s" * 61, preview_text="p" * 90)
    assert _cut_off(EMAIL_KIND, emails) == [
        ("emails.0.subject", "61 characters. After about 60 it is cut off."),
    ]
    assert _cut_off(ARTICLE_KIND, {"title": "t" * 61, "sections": []}) == [
        ("title", "61 characters. After about 60 it is cut off."),
    ]


def test_a_folded_caption_is_no_open_point() -> None:
    """The writer is asked for captions of up to 220 characters, and a feed shows 125. People
    open the rest, and a check that names every other post is not read any more."""
    post = {"platform": "instagram", "day": 1, "caption": "c" * 220}
    assert _cut_off(SOCIAL_KIND, {"weeks": 1, "posts": [post]}) == []
    assert text_limits(SOCIAL_KIND).cases  # it has lengths, and they are left out on purpose


def test_the_lengths_come_with_the_texts_of_a_campaign(
    platform: Platform, campaign_id: str
) -> None:
    text = next(t for t in _texts(platform, campaign_id) if t.item.kind == EMAIL_KIND)
    data = copy.deepcopy(text.version.artifact.data)
    data["emails"][1]["subject"] = "s" * 61
    platform.campaigns.edit(ME, campaign_id, text.item.id, base=1, data=data)
    check = platform.launch.view(ME, campaign_id).check
    assert check is not None
    assert _places(_rule(check, "limits")) == [("emails.1.subject", "")]


def test_there_is_one_price_everywhere() -> None:
    """The brief says 29 EUR and the fact sheet 35 EUR: a text can only have one of them."""
    texts = [_launch_text(CORE_COPY_KIND, {"tagline": "29 EUR"})]

    def prices(*facts: Fact) -> LaunchRule:
        return _rule(check_launch(texts, FactSheet(facts, BRIEF), DATES), "prices")

    assert prices().status == "passed"
    assert prices(_fact(FactKind.PERCENTAGE, "20%")).status == "passed"
    assert prices(_fact(FactKind.PRICE, "29,00 EUR")).status == "passed"
    (finding,) = prices(_fact(FactKind.PRICE, "35 EUR")).findings
    assert (finding.quote, finding.message) == (
        "29 EUR",
        "Only the brief has this price. The fact sheet has another one.",
    )
    (finding,) = prices(_fact(FactKind.PRICE, "35 EUR", "29 EUR")).findings
    assert finding.message == "An older value of 'Price'. It is now 35 EUR."


def test_other_figures_and_old_claims_are_a_rule_of_their_own() -> None:
    fact = _fact(FactKind.CLAIM, "3-year warranty", "2-year warranty")
    text = _launch_text(CORE_COPY_KIND, {"tagline": "40% lighter, 2-year warranty, 9 EUR"})
    check = check_launch([text], FactSheet([fact]), DATES)
    assert _places(_rule(check, "figures")) == [
        ("tagline", "40%"),
        ("tagline", "2-year warranty"),
    ]
    assert _places(_rule(check, "prices")) == [("tagline", "9 EUR")]


def test_a_property_without_a_source_is_open_until_a_person_marks_it() -> None:
    fact = _fact(FactKind.CLAIM, "BPA-free")
    data = {"tagline": "100% leak-proof and BPA-free", "body_copy": "A certified lid."}

    def check(*accepted: str) -> LaunchCheck:
        text = _launch_text(CORE_COPY_KIND, data, accepted=frozenset(accepted))
        return check_launch([text], FactSheet([fact]), DATES)

    rule = _rule(check(), "properties")
    assert _places(rule) == [("tagline", "100% leak-proof"), ("body_copy", "certified")]
    assert rule.name.startswith("English words")  # "passed" says nothing about other languages
    assert check().open_points == 2
    assert check("property:leakproof", "property:certified").open_points == 0


def test_the_words_for_properties_are_not_checked_when_no_text_is_in_english() -> None:
    def check(*texts: tuple[str, bool]) -> LaunchRule:
        found = [
            _launch_text(CORE_COPY_KIND, {"tagline": tagline}, english=english)
            for tagline, english in texts
        ]
        return _rule(check_launch(found, FactSheet(), DATES), "properties")

    italian = check(("Non perde una goccia", False))
    assert (italian.status, italian.unchecked) == (
        "not_checked",
        "None of the texts is in English.",
    )
    assert check(("Non perde una goccia", False), ("Cold all day", True)).status == "passed"
    assert _places(check(("100% acciaio, BPA-free", False))) == [("tagline", "BPA-free")]


def test_links_are_compared_between_the_emails() -> None:
    def links(*bodies: str) -> LaunchRule:
        texts = [_launch_text(EMAIL_KIND, _emails(*bodies))] if bodies else []
        return _rule(check_launch(texts, FactSheet(), DATES), "links")

    assert links().status == "passed"  # nothing to link from
    assert links("Hello", "Hello again").status == "not_checked"
    assert _places(links("See eco.shop/offer", "Hello")) == [("emails.1.body", "")]


def test_posts_emails_and_dates_are_inside_the_campaign() -> None:
    posts = [{"platform": "x", "day": day, "caption": "Hi"} for day in (1, 14, 15)]
    social = _launch_text(SOCIAL_KIND, {"weeks": 3, "posts": posts})
    emails = _launch_text(EMAIL_KIND, _emails("Hi", send_day=14))
    brief = BRIEF.model_copy(
        update={
            "product_description": "Since 1998. Out on 20 March, 2 March 2027, in April 2027, "
            "on 29 February and 1 March 2026."
        }
    )
    copy_text = _launch_text(CORE_COPY_KIND, {"tagline": brief.product_description})
    check = check_launch([social, emails, copy_text], FactSheet((), brief, DATES), DATES)
    rule = _rule(check, "dates")
    assert _places(rule) == [
        ("posts.2.day", ""),
        ("emails.0.send_day", ""),
        ("tagline", "20 March"),
        ("tagline", "29 February"),
        ("tagline", "1 March 2026"),
    ]
    assert rule.findings[0].message == (
        "This is on 15 March 2027, after the last day of the campaign."
    )
    assert rule.findings[2].message == "The campaign is from 1 March 2027 to 14 March 2027."
    for dates in (CampaignDates(), CampaignDates(start=DATES.start)):
        unknown = _rule(check_launch([social], FactSheet(), dates), "dates")
        assert (unknown.status, unknown.unchecked) == (
            "not_checked",
            "Enter the first and the last day.",
        )


def test_the_digest_changes_with_what_the_check_says() -> None:
    def digest(tagline: str) -> str:
        text = _launch_text(CORE_COPY_KIND, {"tagline": tagline})
        return check_launch([text], FactSheet(), DATES).digest()

    assert digest("Hello") == digest("Hello again")
    assert digest("TBD") != digest("Hello")


def test_a_campaign_does_not_end_before_it_starts() -> None:
    with pytest.raises(ValueError, match="ends before it starts"):
        CampaignDates(start=DATES.end, end=DATES.start)
    assert CampaignDates(start=DATES.start, end=DATES.start).end == DATES.start


# --------------------------------------------------------------------------- #
# The service
# --------------------------------------------------------------------------- #
@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
    )
    built = Platform(settings, background=False)
    yield built
    built.close()


@pytest.fixture
def campaign_id(platform: Platform) -> str:
    campaign = platform.campaigns.create(ME, name="Summer", workflow="email-sequence", brief=BRIEF)
    platform.campaigns.generate(ME, campaign.id, revision=1)
    return campaign.id


def _texts(platform: Platform, campaign_id: str) -> list[Content]:
    """The texts that people outside will read."""
    view = platform.campaigns.view(ME, campaign_id)
    return [content for content in view.content if published(content.item)]


def _approve_all(platform: Platform, campaign_id: str) -> None:
    for text in _texts(platform, campaign_id):
        platform.launch.approve(ME, campaign_id, text.item.id, version=text.newest)


def _change(platform: Platform, campaign_id: str, status: str, **values: Any) -> CampaignStatus:
    view = platform.launch.view(ME, campaign_id)
    given = {
        "revision": view.campaign.revision,
        "seen": view.check.digest() if view.check else None,
        **values,
    }
    changed = platform.launch.change(ME, campaign_id, CampaignStatus(status), **given)
    return changed.campaign.status


def test_an_edit_needs_a_new_approval(platform: Platform, campaign_id: str) -> None:
    text = _texts(platform, campaign_id)[0]
    approved = platform.launch.approve(ME, campaign_id, text.item.id, version=1)
    assert approved.approval is not None
    data = copy.deepcopy(text.version.artifact.data)
    data["name" if "name" in data else "tagline"] = "Another one"
    edited = platform.campaigns.edit(ME, campaign_id, text.item.id, base=1, data=data)
    assert edited.approval is None
    assert platform.campaigns.content(ME, campaign_id, text.item.id, 1).approval is not None
    with pytest.raises(ConflictError, match="Read it before you approve it"):
        platform.launch.approve(ME, campaign_id, text.item.id, version=1)
    platform.launch.approve(ME, campaign_id, text.item.id, version=2)
    withdrawn = platform.launch.withdraw(ME, campaign_id, text.item.id, version=2)
    assert withdrawn.approval is None


def test_approving_again_settles_a_changed_brief(platform: Platform, campaign_id: str) -> None:
    _approve_all(platform, campaign_id)
    changed = BRIEF.model_copy(update={"tone": "dry"})
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.update(ME, campaign_id, revision=revision, brief=changed)
    assert all(text.outdated and text.approval for text in _texts(platform, campaign_id))
    _approve_all(platform, campaign_id)
    assert not any(text.outdated for text in _texts(platform, campaign_id))
    (line,), _ = platform.campaigns.page(ME, limit=5)
    assert line.outdated == 0


def test_an_approval_holds_until_something_changes_that_the_text_depends_on(
    platform: Platform,
) -> None:
    """The brief of the approval is kept: no run ever had it, and it is compared by field."""
    campaign = platform.campaigns.create(ME, name="All", workflow="full-campaign", brief=BRIEF)
    platform.campaigns.generate(ME, campaign.id, revision=1)

    def change(**fields: Any) -> set[str]:
        """The texts that are behind the brief afterwards."""
        now = platform.campaigns.view(ME, campaign.id).campaign
        brief = now.brief.model_copy(update=fields)
        platform.campaigns.update(ME, campaign.id, revision=now.revision, brief=brief)
        behind = {t.item.name for t in _texts(platform, campaign.id) if t.outdated}
        (line,), _ = platform.campaigns.page(ME, limit=5)
        view = platform.campaigns.view(ME, campaign.id)
        assert line.outdated == sum(content.outdated for content in view.content)
        return behind

    assert change(tone="dry") == {"copy", "ads", "social", "email"}
    _approve_all(platform, campaign.id)
    # The channels are not behind the core copy and the email.
    assert change(channels=["linkedin", "email"]) == {"ads", "social"}
    assert change(tone="warm") == {"copy", "ads", "social", "email"}
    # Back to the brief of the approval, and to the one that the texts were written from.
    assert change(tone="dry", channels=BRIEF.channels) == set()
    assert change(tone=BRIEF.tone) == set()


def test_a_plan_needs_no_approval(platform: Platform) -> None:
    campaign = platform.campaigns.create(ME, name="All", workflow="full-campaign", brief=BRIEF)
    platform.campaigns.generate(ME, campaign.id, revision=1)
    view = platform.campaigns.view(ME, campaign.id)
    plan = next(t for t in view.content if t.item.name == "plan")
    with pytest.raises(ConflictError, match="not published"):
        platform.launch.approve(ME, campaign.id, plan.item.id, version=1)
    check = platform.launch.view(ME, campaign.id).check
    assert check is not None
    named = {finding.title for rule in check.rules for finding in rule.findings}
    assert named & {"Core copy", "Email sequence"}
    assert not named & {"Marketing plan", "Visual concepts"}


def test_going_live_with_open_points_needs_a_reason_that_is_kept(
    platform: Platform, campaign_id: str
) -> None:
    view = platform.launch.view(ME, campaign_id)
    assert view.check is not None and view.check.open_points > 0
    assert view.next == (CampaignStatus.ACTIVE,)
    for reason in ("", "   "):
        with pytest.raises(InvalidEditError, match="reason: Say why"):
            _change(platform, campaign_id, "active", reason=reason)
    assert _change(platform, campaign_id, "active", reason=" The shop opens today ") == "active"
    last = platform.launch.view(ME, campaign_id).last_change
    assert last is not None
    assert (last.status, last.note, last.open_points, last.by) == (
        "active",
        "The shop opens today",
        view.check.open_points,
        "person",
    )


def test_a_status_goes_only_where_it_can(platform: Platform, campaign_id: str) -> None:
    _approve_all(platform, campaign_id)
    with pytest.raises(ConflictError, match="planned cannot become completed"):
        _change(platform, campaign_id, "completed")
    assert _change(platform, campaign_id, "active") == "active"  # no open point, no reason
    with pytest.raises(ConflictError, match="active cannot become active"):
        _change(platform, campaign_id, "active")
    assert _change(platform, campaign_id, "completed") == "completed"
    assert _change(platform, campaign_id, "active") == "active"
    assert _change(platform, campaign_id, "planned") == "planned"
    draft = platform.campaigns.create(ME, name="New", workflow="email-sequence", brief=BRIEF)
    view = platform.launch.view(ME, draft.id)
    assert (view.check, view.next, view.blocked) == (None, (), "This campaign has no texts yet.")
    with pytest.raises(ConflictError, match="draft cannot become active"):
        _change(platform, draft.id, "active")


def test_nobody_goes_live_on_an_older_check(platform: Platform, campaign_id: str) -> None:
    _approve_all(platform, campaign_id)
    before = platform.launch.view(ME, campaign_id)
    assert before.check is not None
    text = _texts(platform, campaign_id)[0]
    platform.launch.withdraw(ME, campaign_id, text.item.id, version=1)
    with pytest.raises(ConflictError, match="Read it again"):
        _change(platform, campaign_id, "active", seen=before.check.digest())
    with pytest.raises(ConflictError, match="Read it again"):
        _change(platform, campaign_id, "active", seen=None)
    with pytest.raises(ConflictError, match="revision"):
        _change(platform, campaign_id, "active", revision=99, reason="x")
    assert platform.launch.view(ME, campaign_id).campaign.status == "planned"


def test_nobody_goes_live_while_a_run_writes_or_without_a_text(
    platform: Platform, campaign_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(platform.runs, "is_running", lambda *_, **__: True)
    assert "still writing" in str(platform.launch.view(ME, campaign_id).blocked)
    with pytest.raises(ConflictError, match="still writing"):
        _change(platform, campaign_id, "active", reason="x")
    monkeypatch.undo()
    monkeypatch.setattr("campaign_forge.services.launch.published", lambda item: False)
    with pytest.raises(ConflictError, match="has no texts yet"):
        _change(platform, campaign_id, "active", reason="x")


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    links = LoginLinks()
    app = create_app(platform.settings, platform=platform, links=links)
    with TestClient(app, headers={"X-CF-Client": "web"}) as test_client:
        link = {"X-CF-Login-Token": links.issue(ME)}
        assert test_client.post("/api/v2/session", headers=link).status_code == 200
        yield test_client


def _json(answer: Any, status: int = 200) -> dict[str, Any]:
    assert answer.status_code == status, answer.text
    return dict(answer.json())


def test_from_dates_to_live_over_http(client: TestClient, campaign_id: str) -> None:
    url = f"/api/v2/campaigns/{campaign_id}"
    campaign = _json(client.get(url))
    assert campaign["dates"] == {"start": None, "end": None}
    assert [text["review"] for text in campaign["content"]] == ["draft", "draft"]
    dates = {"start": "2027-03-01", "end": "2027-02-01"}
    refused = _json(client.patch(url, json={"revision": 1, "dates": dates}), 422)
    assert "ends before it starts" in refused["error"]["details"][0]
    dates["end"] = "2027-03-31"
    campaign = _json(client.patch(url, json={"revision": 1, "dates": dates}))
    assert (campaign["dates"], campaign["revision"]) == (dates, 2)

    launch = _json(client.get(f"{url}/launch"))
    assert (launch["status"], launch["next"], launch["blocked"]) == ("planned", ["active"], None)
    approved = next(rule for rule in launch["rules"] if rule["id"] == "approved")
    assert (approved["status"], len(approved["findings"])) == ("findings", 2)
    assert {f["content_id"] for f in approved["findings"]} == {t["id"] for t in campaign["content"]}

    text = campaign["content"][0]
    approval = f"{url}/content/{text['id']}/approval"
    content = _json(client.post(approval, json={"version": 1}))
    assert (content["review"], content["approved_at"] is not None) == ("approved", True)
    _json(client.post(approval, json={"version": 7}), 409)
    assert _json(client.get(url))["content"][0]["review"] == "approved"
    content = _json(client.delete(approval, params={"version": 1}))
    assert (content["review"], content["approved_at"]) == ("draft", None)

    launch = _json(client.get(f"{url}/launch"))
    change = {"status": "active", "revision": 2, "check": launch["digest"]}
    error = _json(client.post(f"{url}/status", json=change), 422)["error"]
    assert error["details"] == ["reason: Say why you go live with open points."]
    _json(client.post(f"{url}/status", json={**change, "check": "old", "reason": "x"}), 409)
    live = _json(client.post(f"{url}/status", json={**change, "reason": "We open today"}))
    assert (live["status"], live["revision"]) == ("active", 3)
    assert live["next"] == ["completed", "planned"]
    assert live["last_change"]["note"] == "We open today"
    assert _json(client.get(f"{url}/launch"))["last_change"] == live["last_change"]


def test_the_log_over_http_in_pages(client: TestClient, campaign_id: str) -> None:
    url = f"/api/v2/campaigns/{campaign_id}/activity"
    everything = _json(client.get(url))
    kinds = [entry["kind"] for entry in everything["entries"]]
    assert kinds == ["status_changed", "run_stopped", "run_started", "created"]
    assert everything["next"] is None
    first = _json(client.get(url, params={"limit": 3}))
    second = _json(client.get(url, params={"limit": 3, "before": first["next"]}))
    assert first["entries"] + second["entries"] == everything["entries"]
    assert second["next"] is None
    _json(client.get(url, params={"before": "x"}), 422)
