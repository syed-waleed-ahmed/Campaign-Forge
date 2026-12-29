"""Editing a text: problems at their field, and what a person may write."""

from __future__ import annotations

import json
from typing import Any

from campaign_forge.agents.schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    MODELS_BY_KIND,
    PLAN_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    VISUALS_KIND,
)
from campaign_forge.domain import Artifact
from campaign_forge.exceptions import EditProblem, InvalidEditError
from campaign_forge.orchestration.edits import edited_artifact
from campaign_forge.services.compare import compare

from .agent_helpers import artifact, offline_answer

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


def text_of(kind: str) -> Artifact:
    """A valid text of ``kind``."""
    if kind == ARTICLE_KIND:
        sections = [{"heading": f"Part {n}", "body": "Some words."} for n in (1, 2)]
        data = {"title": "How to choose", "meta_description": "A guide.", "sections": sections}
        answer: dict[str, Any] = {**data, "target_keyword": "bottle"}
    else:
        answer = offline_answer(AGENTS[kind])
    return artifact(kind, MODELS_BY_KIND[kind].model_validate(answer))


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
