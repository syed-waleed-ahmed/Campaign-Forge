"""Editing a text: the limits of every field, problems at their field, and the check of a draft."""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.fields import COMPUTED_FIELDS, FOR_THE_TEAM
from campaign_forge.agents.schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    MODELS_BY_KIND,
    PLAN_KIND,
    PLATFORM_LIMITS,
    PLATFORM_NAMES,
    PRODUCT_COPY_KIND,
    REPURPOSE_LIMITS,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    VISUALS_KIND,
    platform_key,
)
from campaign_forge.api.v2.models import LimitsInfo
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, Scope
from campaign_forge.domain.brief import Budget
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.exceptions import EditProblem, InvalidEditError, NotFoundError
from campaign_forge.orchestration.edits import edited_artifact
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import ADOPTED_KINDS, Content
from campaign_forge.services.compare import compare
from campaign_forge.services.limits import CaseLimit, TextLimits, limits_of, text_limits
from campaign_forge.storage import CampaignStore, Database, Output

from .agent_helpers import artifact, offline_answer

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
AGENTS = {
    PLAN_KIND: "marketing_strategist",
    CORE_COPY_KIND: "copywriter",
    ADS_KIND: "ad_copy",
    SOCIAL_KIND: "social_media",
    EMAIL_KIND: "email_marketing",
    LANDING_KIND: "landing_page",
    PRODUCT_COPY_KIND: "product_description",
    REPURPOSED_KIND: "repurposer",
    VISUALS_KIND: "art_director",
}
KINDS = sorted(ADOPTED_KINDS)
#: One text of each kind with its limits, for the tests of the form in the web app.
WEB_TEXTS = Path(__file__).parents[1] / "web" / "src" / "components" / "editor" / "texts.json"
#: The only fields that take anything.
UNLIMITED = {"posts[].hashtags[]", "target_keyword"}


def text_of(kind: str) -> Artifact:
    """A valid text of ``kind``."""
    if kind == ARTICLE_KIND:
        sections = [{"heading": f"Part {n}", "body": "Some words."} for n in (1, 2)]
        data = {"title": "How to choose", "meta_description": "A guide.", "sections": sections}
        answer: dict[str, Any] = {**data, "target_keyword": "bottle"}
    else:
        answer = offline_answer(AGENTS[kind])
    return artifact(kind, MODELS_BY_KIND[kind].model_validate(answer))


def plan_with_a_budget() -> Artifact:
    """A plan as the model gives it when the brief has a budget, which code divides."""
    answer = offline_answer(AGENTS[PLAN_KIND])
    (first,) = answer["channels"]
    answer["channels"] = [
        {**first, "budget_weight": 6},
        {**first, "channel": "instagram", "budget_weight": 3},
        {**first, "channel": "referrals", "budget_weight": 0},
    ]
    brief = {"budget": Budget(amount=5000, currency="EUR")}
    return artifact(PLAN_KIND, MODELS_BY_KIND[PLAN_KIND].model_validate(answer, context=brief))


def changed(text: Artifact, path: str, value: Any) -> dict[str, Any]:
    """The data of ``text`` with another value at ``path``."""
    data: dict[str, Any] = json.loads(json.dumps(text.data))
    *parents, last = (int(part) if part.isdigit() else part for part in path.split("."))
    place: Any = data
    for part in parents:
        place = place[part]
    place[last] = value
    return data


def problems(text: Artifact, data: dict[str, Any], **context: Any) -> dict[str, str]:
    """What an edit would be refused for, by field."""
    try:
        edited_artifact(text, data, **context)
    except InvalidEditError as exc:
        assert exc.problems == [str(problem) for problem in exc.fields]
        return dict(exc.fields)
    return {}


def first(path: str) -> str:
    """The first field that a rule is about: ``emails[].subject`` is ``emails.0.subject``."""
    return path.replace("[]", ".0")


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", [*KINDS, "with a budget"])
def test_every_field_of_a_text_has_a_rule_or_is_computed(kind: str) -> None:
    def paths(value: Any, path: str) -> Iterator[str]:
        if path:
            yield path
        if isinstance(value, dict):
            for name, part in value.items():
                if name not in COMPUTED_FIELDS:
                    yield from paths(part, f"{path}.{name}" if path else name)
        elif isinstance(value, list):
            for part in value:
                yield from paths(part, f"{path}[]")

    text = plan_with_a_budget() if kind == "with a budget" else text_of(kind)
    rules = limits_of(text).fields
    containers = {path.rpartition(".")[0] for path in rules}
    # A plan without a budget has no use for the weights that would divide it.
    unused = set() if text.data.get("budget") else {"channels[].budget_weight"}
    assert set(paths(text.data, "")) - unused == set(rules) | (containers - {""})


@pytest.mark.parametrize("kind", KINDS)
def test_the_limits_are_those_of_the_contract(kind: str) -> None:
    text = text_of(kind)
    for path, rule in text_limits(kind).fields.items():
        place = first(path)
        wrong: list[Any] = []
        if rule.type == "text":
            wrong += [""] if rule.required else []
            wrong += ["x" * (rule.max + 1)] if rule.max else []
            wrong += ["no such choice"] if rule.choices else []
            wrong += ["does not match"] if rule.pattern else []
        elif rule.type == "number":
            wrong += [rule.min - 1] if rule.min is not None else []
            wrong += [rule.max + 1] if rule.max is not None else []
        else:
            items = changed(text, "x", None)
            for part in place.split("."):
                items = items[int(part) if part.isdigit() else part]  # type: ignore[index]
            one, count = items[0], (rule.max or 0) + 1  # type: ignore[index]
            many = [f"{one}{n}" if isinstance(one, str) else one for n in range(count)]
            wrong += [many[: rule.min - 1]] if rule.min else []
            wrong += [many] if rule.max else []
        assert wrong or path in UNLIMITED, path
        for value in wrong:
            found = problems(text, changed(text, place, value))
            assert any(p == place or p.startswith(f"{place}.") for p in found), (path, value, found)
        if rule.type == "text" and rule.max and not rule.choices:
            # Exactly at the limit is fine, unless a stricter rule applies to this item.
            found = problems(text, changed(text, place, "x" * rule.max))
            assert "at most" not in found.get(place, ""), (path, found)


@pytest.mark.parametrize("kind", [ADS_KIND, SOCIAL_KIND, REPURPOSED_KIND])
def test_the_limits_of_a_platform_are_those_that_the_server_enforces(kind: str) -> None:
    text = text_of(kind)
    cases = text_limits(kind).cases
    assert cases
    for case in cases:
        for value in (*case.names, *case.equals, *case.contains):
            chosen = Artifact(
                kind=kind,
                data=changed(text, first(case.field), value),
                produced_by=text.produced_by,
            )
            for path, limit in case.limits.items():
                if limit.max is None:
                    continue
                place = first(path)
                assert place in problems(chosen, changed(chosen, place, "x" * (limit.max + 1)))
                assert place not in problems(chosen, changed(chosen, place, "x" * limit.max))
                if limit.per == "paragraph":
                    posts = "\n\n".join(["x" * limit.max] * 2)
                    assert place not in problems(chosen, changed(chosen, place, posts))


def test_the_names_of_the_platforms_lead_to_their_limits() -> None:
    assert set(PLATFORM_NAMES) == set(PLATFORM_LIMITS)
    for key, platform in PLATFORM_NAMES.items():
        assert {platform_key(name) for name in platform.names} == {key}
    ads = {case.names: case for case in text_limits(ADS_KIND).cases}
    google = ads[("Google Search",)].limits["variants[].headline"]
    assert (google.max, google.recommended) == (30, None)
    meta = ads[("Facebook", "Instagram")].limits["variants[].primary_text"]
    assert (meta.max, meta.recommended) == (None, 125)
    formats = [case.equals for case in text_limits(REPURPOSED_KIND).cases]
    assert formats == [(name,) for name in REPURPOSE_LIMITS]


def test_a_caption_is_folded_where_the_text_of_an_ad_is() -> None:
    lengths = {
        (case.names or case.contains)[0]: case.limits.get("posts[].caption")
        for case in text_limits(SOCIAL_KIND).cases
    }
    assert lengths == {
        "google": None,
        "Facebook": CaseLimit(recommended=125),
        "LinkedIn": CaseLimit(recommended=150),
        "X": CaseLimit(max=280),
        "TikTok": CaseLimit(recommended=100),
    }


def test_the_form_in_the_web_app_is_tested_with_the_current_contracts() -> None:
    """After a change of a contract, run this test once with CF_WRITE_FIXTURES=1."""
    texts = {}
    for kind in KINDS:
        text = plan_with_a_budget() if kind == PLAN_KIND else text_of(kind)
        limits = LimitsInfo.model_validate(limits_of(text), from_attributes=True)
        texts[kind] = {"data": text.data, "limits": limits.model_dump(mode="json")}
    current = json.dumps(texts, indent=1) + "\n"
    if os.environ.get("CF_WRITE_FIXTURES"):
        WEB_TEXTS.write_text(current, encoding="utf-8", newline="\n")
    assert WEB_TEXTS.read_text(encoding="utf-8") == current, "run with CF_WRITE_FIXTURES=1"


def test_the_form_marks_the_same_fields_as_being_for_the_team() -> None:
    form = (WEB_TEXTS.parents[2] / "lib" / "forms.ts").read_text(encoding="utf-8")
    marked = re.findall(r'name: "(\w+)",(?:(?!name: ")[^{}])*?team: true', form)
    assert set(marked) == set(FOR_THE_TEAM) and form.count("team: true") == len(FOR_THE_TEAM)


def test_recommended_lengths_and_kinds_without_a_contract() -> None:
    subject = text_limits(EMAIL_KIND).fields["emails[].subject"]
    assert (subject.max, subject.recommended) == (150, 60)
    assert text_limits(ARTICLE_KIND).fields["title"].recommended == 60
    assert text_limits("plugin.note@1") == TextLimits()


# --------------------------------------------------------------------------- #
# Problems at their field
# --------------------------------------------------------------------------- #
def test_a_rule_about_many_fields_names_each_field() -> None:
    ads = text_of(ADS_KIND)
    data = changed(ads, "variants.1", {**ads.data["variants"][1], "platform": "Google Ads"})
    data["variants"][1].update(headline="h" * 31, description="d" * 91)
    assert problems(ads, data) == {
        "variants.1.headline": "headline is 31 characters; the limit is 30",
        "variants.1.description": "description is 91 characters; the limit is 90",
    }
    calendar = text_of(SOCIAL_KIND)
    data = changed(calendar, "posts.0.day", 15)
    data["posts"][2].update(platform="Twitter", caption="c" * 281)
    assert problems(calendar, data) == {
        "posts.0.day": "day is outside the 2-week calendar",
        "posts.2.caption": "caption is 281 characters; the limit is 280",
    }
    pieces = text_of(REPURPOSED_KIND)
    data = changed(pieces, "pieces.2.format", "x_thread")
    assert problems(pieces, data) == {"pieces.2.format": "each format may appear only once"}
    plan = text_of(PLAN_KIND)
    data = changed(plan, "channels", [*plan.data["channels"], plan.data["channels"][0]])
    last = f"channels.{len(data['channels']) - 1}.channel"
    assert problems(plan, data) == {last: "each channel may appear only once"}


def test_a_banned_term_is_named_at_every_field_that_has_it() -> None:
    copy = text_of(CORE_COPY_KIND)
    data = changed(copy, "headlines.1", "Cheap and cold")
    data["body_copy"] = "Not cheap."
    assert set(problems(copy, data, banned_terms=["cheap"])) == {"headlines.1", "body_copy"}
    ads = text_of(ADS_KIND)
    data = changed(ads, "variants.1.primary_text", "A cheap thrill.")
    assert problems(ads, data, banned_terms=["cheap"]) == {
        "variants.1.primary_text": "uses the banned term 'cheap'"
    }


def test_a_problem_without_a_field_is_about_the_whole_text() -> None:
    assert str(EditProblem("", "not a text")) == "the whole text: not a text"
    assert InvalidEditError(["at once"]).problems == ["at once"]


def test_a_person_replaces_a_placeholder_with_a_real_quote() -> None:
    page = text_of(LANDING_KIND)
    quote = "It kept my tea warm on a night train. - Sam, commuter"
    edited = edited_artifact(page, changed(page, "proof.0.text", quote))
    assert edited.data["proof"][0]["text"] == quote


def test_values_from_code_are_computed_again_and_never_lost() -> None:
    plan = text_of(PLAN_KIND)
    data = changed(plan, "channels.0.weight", 10)
    data["channels"].append({**data["channels"][0], "channel": "Radio", "weight": 1})
    del data["channels"][-1]["share_percent"]  # a new item comes without it
    shares = [c["share_percent"] for c in edited_artifact(plan, data).data["channels"]]
    assert sum(shares) == 100 and None not in shares
    ads = text_of(ADS_KIND)
    left_out = changed(ads, "left_out", ["Meta ad: too long"])
    kept = Artifact(kind=ADS_KIND, data=left_out, produced_by=ads.produced_by)
    edited = edited_artifact(kept, changed(kept, "variants.0.headline", "New"))
    assert edited.data["left_out"] == ["Meta ad: too long"]


def test_a_person_can_divide_the_budget_in_another_way_but_not_change_it() -> None:
    plan = plan_with_a_budget()
    amounts = [channel["budget_amount"] for channel in plan.data["channels"]]
    assert amounts == [3333, 1667, 0]
    data = changed(plan, "channels.0.budget_weight", 3)
    data["budget"]["amount"] = 9
    edited = edited_artifact(plan, data).data
    assert edited["budget"] == {"amount": 5000, "currency": "EUR"}
    assert edited["channels"][0]["budget_amount"] == edited["channels"][1]["budget_amount"] == 2500
    nothing = changed(plan, "channels.0.budget_weight", None)
    assert list(problems(plan, nothing)) == ["channels.0.budget_weight"]
    plain = text_of(PLAN_KIND)
    added = {**plain.data, "budget": {"amount": 9, "currency": "EUR"}}
    assert set(problems(plain, added)) == {"budget.amount", "budget.currency"}


def test_a_comparison_shows_what_a_person_changed_and_not_what_follows_from_it() -> None:
    plan = text_of(PLAN_KIND)
    radio = {**plan.data["channels"][0], "channel": "Radio"}
    plan = edited_artifact(plan, changed(plan, "channels", [*plan.data["channels"], radio]))
    edited = edited_artifact(plan, changed(plan, "channels.0.weight", 1))
    shares = [text.data["channels"][-1]["share_percent"] for text in (plan, edited)]
    assert shares[0] != shares[1]
    assert [c.path for c in compare(plan.data, edited.data).changes] == ["channels.0.weight"]
    article = text_of(ARTICLE_KIND)
    edited = edited_artifact(article, changed(article, "sections.0.body", "Many more words here."))
    assert edited.data["word_count"] > article.data["word_count"]
    assert [c.path for c in compare(article.data, edited.data).changes] == ["sections.0.body"]


def test_an_article_has_no_blank_heading_and_no_blank_section() -> None:
    article = text_of(ARTICLE_KIND)
    for path in ("title", "meta_description", "sections.1.heading", "sections.1.body"):
        assert path in problems(article, changed(article, path, "  "))


# --------------------------------------------------------------------------- #
# The check of a text that is not saved
# --------------------------------------------------------------------------- #
@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
        )
    )
    yield built
    built.close()


def stored(platform: Platform, text: Artifact) -> tuple[str, str]:
    """A campaign with this text. Returns the ids of both."""
    campaign = platform.campaigns.create(ME, name="A", workflow="ad-pack", brief=BriefDraft())
    with contextlib.closing(Database(platform.settings.memory_db)) as database:
        store = CampaignStore(database)
        run = store.link_run(ME, campaign.id, "run-1", revision=1, status="completed")
        store.adopt(ME, run, [Output("text", text)], status="completed", settled=True)
    (content,) = platform.campaigns.view(ME, campaign.id).content
    return campaign.id, content.item.id


def test_a_draft_is_checked_and_nothing_is_stored(platform: Platform) -> None:
    ads = text_of(ADS_KIND)
    ids = stored(platform, ads)
    clean = platform.campaigns.check(ME, *ids, ads.data)
    assert (clean.notes, clean.problems) == ((), ())

    data = changed(ads, "variants.1.primary_text", "Guaranteed to last.")
    data["variants"][0].update(platform="Google Ads", headline="The best bottle for every commuter")
    draft = platform.campaigns.check(ME, *ids, data)
    # A text that could not be saved has its notes too, at the place where they are typed.
    assert [(note.path, note.quote) for note in draft.notes] == [
        ("variants.0.headline", "The best"),
        ("variants.1.primary_text", "Guaranteed"),
    ]
    assert [problem.path for problem in draft.problems] == ["variants.0.headline"]
    content = platform.campaigns.content(ME, *ids)
    assert content.newest == 1 and content.version.artifact.data == ads.data


def test_a_draft_and_a_saved_text_get_their_notes_from_the_same_place(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = text_of(CORE_COPY_KIND)
    ids = stored(platform, copy)
    asked: list[Any] = []
    monkeypatch.setattr(Content, "notes", lambda self: asked.append(self) or [])
    platform.campaigns.check(ME, *ids, changed(copy, "tagline", "New"))
    assert [content.version.artifact.data["tagline"] for content in asked] == ["New"]


@pytest.mark.parametrize("data", [{}, {"variants": "none"}, {"variants": [1, None]}, {"x": {}}])
def test_a_draft_of_any_shape_gets_an_answer(platform: Platform, data: dict[str, Any]) -> None:
    ids = stored(platform, text_of(ADS_KIND))
    assert platform.campaigns.check(ME, *ids, data).problems


def test_a_draft_is_checked_only_for_its_owner(platform: Platform) -> None:
    ads = text_of(ADS_KIND)
    with pytest.raises(NotFoundError):
        platform.campaigns.check(OTHER, *stored(platform, ads), ads.data)


def test_the_patterns_are_the_same_in_a_browser() -> None:
    """Only what JavaScript reads like Python: classes, counts and anchors."""
    for kind in KINDS:
        for rule in text_limits(kind).fields.values():
            assert re.fullmatch(r"\^[\\d{},:0-9]+\$", rule.pattern or "^:$")
