"""Where the optional fields of a brief (ADR-058) meet changes of a text and options (ADR-061),
and the assistant (ADR-062)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.assistant import LANGUAGE_RULE, QUESTION_MARK
from campaign_forge.agents.library.options import WRITERS
from campaign_forge.agents.schemas import EMAIL_KIND
from campaign_forge.config import isolated_settings
from campaign_forge.domain import Scope
from campaign_forge.domain.brief import OPTION_LABELS
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import ConflictError
from campaign_forge.providers import FakeProvider
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.services import Platform
from campaign_forge.services.assistant_context import BRIEF_LABEL, _brief, tokens
from campaign_forge.services.campaigns import CampaignView, Content

ME = Scope.local()
FULL: dict[str, Any] = {
    "objective": "sales",
    "budget": {"amount": 5000, "currency": "EUR"},
    "duration_weeks": 2,
    "key_messages": ["Free returns, for 30 days", "Made in Turin"],
    "exclusions": ["cheap"],
    "language": "it",
}
PLAIN: dict[str, Any] = {
    "product_name": "EcoSip Bottle",
    "product_description": "An insulated bottle that keeps drinks cold for 24 hours.",
    "target_audience": "commuters",
    "goal": "drive summer sales",
    "tone": "fresh",
    "channels": ["instagram", "email"],
}
IN_ITALIAN = " Write in Italian, also if the user writes in another language."


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = isolated_settings(
        provider="fake", memory_db=tmp_path / "memory.db", runs_dir=tmp_path / "runs"
    )
    built = Platform(settings, background=False)
    yield built
    built.close()


def _generated(
    platform: Platform, workflow: str = "email-sequence", **options: Any
) -> CampaignView:
    brief = BriefDraft.model_validate({**PLAIN, **options})
    campaign = platform.campaigns.create(ME, name="Summer", workflow=workflow, brief=brief)
    platform.campaigns.generate(ME, campaign.id, revision=1)
    return platform.campaigns.view(ME, campaign.id)


def _text(platform: Platform, view: CampaignView, name: str = "email") -> Content:
    now = platform.campaigns.view(ME, view.campaign.id)
    return next(content for content in now.content if content.item.name == name)


def _answers(platform: Platform, *answers: Any) -> FakeProvider:
    """These answers in this order, and after them the offline demo."""
    left = [json.dumps(answer) for answer in answers]

    def respond(request: CompletionRequest) -> str:
        return left.pop(0) if left else offline_responder(request)

    provider = FakeProvider(respond)
    platform.engine.router.add_provider("fake", provider)
    return provider


def _prompt(provider: FakeProvider, number: int = -1) -> str:
    return provider.requests[number].messages[-1].content


def _change(platform: Platform, text: Content, part: str, wish: str = "Shorter") -> None:
    ids = (text.item.campaign_id, text.item.id)
    platform.refine.refine(ME, *ids, base=text.newest, part=part, instruction=wish)


def _set(platform: Platform, view: CampaignView, **options: Any) -> None:
    now = platform.campaigns.view(ME, view.campaign.id).campaign
    brief = BriefDraft.model_validate({**now.brief.model_dump(), **options})
    platform.campaigns.update(ME, now.id, revision=now.revision, brief=brief)


# --------------------------------------------------------------------------- #
# A change of a text, and options
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("part", ["", "emails.0", "emails.0.subject"])
def test_a_changed_text_is_in_the_language_of_the_campaign(platform: Platform, part: str) -> None:
    """Whatever language the request is in, and with every other rule of the brief."""
    view = _generated(platform, **FULL)
    provider = _answers(platform)
    _change(platform, _text(platform, view), part, "Zara mukhtasar karo")
    prompt = _prompt(provider)
    assert "Write every text value in Italian" in prompt
    assert f"{IN_ITALIAN}\n\nReturn ONLY" in prompt
    assert "Send every email by day 13." in prompt and "Say every key message" in prompt
    text = _text(platform, view)
    assert (text.newest, text.version.artifact.language) == (2, "it")


def test_options_are_in_the_language_of_the_campaign(platform: Platform) -> None:
    view = _generated(platform, **FULL)
    text = _text(platform, view)
    provider = _answers(platform)
    ids = (view.campaign.id, text.item.id)
    platform.refine.offer(ME, *ids, base=1, part="emails.0.subject", instruction="Funnier")
    prompt = _prompt(provider)
    assert "Write every text value in Italian" in prompt and IN_ITALIAN in prompt
    (offer,) = platform.refine.about(ME, *ids).offers
    assert offer.options.artifact.language == "it"
    picked = platform.refine.pick(ME, *ids, offer.options.id, option=0, base=1)
    assert picked.version.artifact.language == "it"


def test_without_a_language_nothing_is_said_about_one(platform: Platform) -> None:
    view = _generated(platform)
    provider = _answers(platform)
    _change(platform, _text(platform, view), "emails.0.subject")
    assert "another language" not in _prompt(provider)
    assert _text(platform, view).version.artifact.language is None


def test_one_new_email_does_not_change_the_language_of_the_text(platform: Platform) -> None:
    """The brief asks for Italian by now. The new part is Italian, the other emails are not, and
    the text says so: it stays a text for the old brief."""
    view = _generated(platform, language="en")
    _set(platform, view, language="it")
    provider = _answers(platform, {"item": "La borraccia che tiene fredda l'acqua per te"})
    _change(platform, _text(platform, view), "emails.0.subject")
    assert IN_ITALIAN in _prompt(provider)
    text = _text(platform, view)
    assert text.version.artifact.language == "en" and text.outdated
    # The whole text again is another matter.
    _change(platform, text, "")
    assert _text(platform, view).version.artifact.language == "it"


def test_a_whole_text_keeps_its_language_when_the_brief_names_none_any_more(
    platform: Platform,
) -> None:
    view = _generated(platform, language="it")
    _set(platform, view, language=None)
    _answers(platform)
    _change(platform, _text(platform, view), "")
    assert _text(platform, view).version.artifact.language == "it"


def test_a_late_change_brings_its_language_only_if_it_is_the_whole_text(platform: Platform) -> None:
    view = _generated(platform, language="en")
    _set(platform, view, language="it")
    for part, language in (("emails.0", "en"), ("", "it")):
        text = _text(platform, view)
        ids = (view.campaign.id, text.item.id)

        def meanwhile(request: CompletionRequest, text: Content = text) -> str:
            """A person saves the text while the model writes."""
            data = {**text.version.artifact.data, "name": f"Mine {text.newest}"}
            platform.campaigns.edit(ME, *ids, base=text.newest, data=data)  # noqa: B023
            return offline_responder(request)

        platform.engine.router.add_provider("fake", FakeProvider(meanwhile))
        _change(platform, text, part)
        (offer,) = platform.refine.about(ME, *ids).offers
        base = _text(platform, view).newest
        picked = platform.refine.pick(ME, *ids, offer.options.id, option=0, base=base)
        assert picked.version.artifact.language == language


def test_a_part_cannot_say_what_the_brief_rules_out(platform: Platform) -> None:
    """Only the part is held to it: a person may have used the words somewhere else."""
    view = _generated(platform)
    text = _text(platform, view)
    data = {**text.version.artifact.data, "name": "The cheap sequence"}
    platform.campaigns.edit(ME, view.campaign.id, text.item.id, base=1, data=data)
    _set(platform, view, exclusions=["cheap"])
    provider = _answers(platform, {"item": "A cheap bottle"}, {"item": "A good bottle"})
    _change(platform, _text(platform, view), "emails.0.subject")
    assert "'cheap', which the brief rules out; rewrite it" in _prompt(provider)
    now = _text(platform, view).version.artifact.data
    assert (now["name"], now["emails"][0]["subject"]) == ("The cheap sequence", "A good bottle")


def test_options_with_words_that_are_ruled_out_are_dropped(platform: Platform) -> None:
    view = _generated(platform, exclusions=["cheap"])
    text = _text(platform, view)
    ids = (view.campaign.id, text.item.id)
    _answers(platform, {"options": ["A cheap one", "A cold one"]})
    platform.refine.offer(ME, *ids, base=1, part="emails.0.subject")
    (offer,) = platform.refine.about(ME, *ids).offers
    assert offer.options.options.options == ["A cold one"]
    assert offer.options.options.dropped.banned == 1


def test_every_writer_of_texts_for_readers_has_the_language() -> None:
    """The art director writes for the team."""
    without = {
        kind
        for kind, writer in WRITERS.items()
        for item in writer.spec.inputs
        if item.name == "brief" and "language" not in (item.fields or ())
    }
    assert without == {"creative.visual_concepts@1"} and EMAIL_KIND in WRITERS


# --------------------------------------------------------------------------- #
# The assistant
# --------------------------------------------------------------------------- #
def _ask(platform: Platform, view: CampaignView, *proposals: Any) -> tuple[Any, str]:
    provider = _answers(platform, {"answer": "Yes.", "proposals": list(proposals)})
    platform.assistant.ask(ME, view.campaign.id, "Is it good?")
    turn = platform.assistant.conversation(ME, view.campaign.id).turns[-1]
    return turn, _prompt(provider)


def _brief_block(prompt: str) -> list[str]:
    return prompt.split(f"DATA: {BRIEF_LABEL} [")[1].split("\n<<<END")[0].splitlines()[1:]


def test_the_assistant_reads_the_optional_fields_as_it_may_write_them(platform: Platform) -> None:
    _, prompt = _ask(platform, _generated(platform, **FULL))
    assert _brief_block(prompt)[5:] == [
        "channels: instagram, email",
        "objective: sales",
        'budget: {"amount": 5000, "currency": "EUR"}',
        "duration_weeks: 2",
        'key_messages: ["Free returns, for 30 days", "Made in Turin"]',
        'exclusions: ["cheap"]',
        "language: it",
    ]
    _, prompt = _ask(platform, _generated(platform))
    assert _brief_block(prompt)[6:] == [f"{name}: (empty)" for name in OPTION_LABELS]


def test_a_long_brief_loses_the_end_of_its_longest_field_only(platform: Platform) -> None:
    long = {
        "product_description": "A bottle for every day. " * 150,
        "target_audience": "commuters " * 48,
        "exclusions": [f"{number} {'word ' * 38}" for number in range(10)],
    }
    view = _generated(platform, **{**FULL, **long})
    assert tokens(_brief(view)) > 1000
    _, prompt = _ask(platform, view)
    told = _brief_block(prompt)
    assert "language: it" in told and "duration_weeks: 2" in told
    assert {line.partition(":")[0] for line in told[:-1]} == set(BriefDraft.model_fields)
    assert told[-1] == "[cut here: it goes on]"


def test_the_assistant_can_propose_every_optional_field(platform: Platform) -> None:
    view = _generated(platform)
    turn, _ = _ask(platform, view, {"action": "change_brief", "fields": FULL})
    (proposal,) = turn.proposals
    words = {c.field: (c.old_text, c.new_text) for c in proposal.proposal.change.changes}
    assert words == {
        "objective": ("", "Sales"),
        "budget": ("", "EUR 5,000"),
        "duration_weeks": ("", "2 weeks"),
        "key_messages": ("", "Free returns, for 30 days; Made in Turin"),
        "exclusions": ("", "cheap"),
        "language": ("", "Italian"),
    }
    ids = (view.campaign.id, proposal.proposal.id)
    platform.assistant.apply(ME, *ids, revision=view.campaign.revision)
    now = platform.campaigns.view(ME, view.campaign.id)
    assert now.campaign.brief == BriefDraft.model_validate({**PLAIN, **FULL})
    assert all(content.outdated for content in now.content)

    # And empty them again.
    nothing = dict.fromkeys(OPTION_LABELS)
    turn, _ = _ask(platform, view, {"action": "change_brief", "fields": nothing})
    (proposal,) = turn.proposals
    assert {c.new_text for c in proposal.proposal.change.changes} == {""}
    ids = (view.campaign.id, proposal.proposal.id)
    platform.assistant.apply(ME, *ids, revision=now.campaign.revision)
    now = platform.campaigns.view(ME, view.campaign.id)
    assert now.campaign.brief == BriefDraft.model_validate(PLAIN)


def test_a_proposal_for_another_budget_than_the_brief_has_by_now_is_refused(
    platform: Platform,
) -> None:
    view = _generated(platform, budget=FULL["budget"])
    wish = {"action": "change_brief", "fields": {"budget": {"amount": 9000, "currency": "EUR"}}}
    turn, _ = _ask(platform, view, wish)
    (proposal,) = turn.proposals
    _set(platform, view, budget={"amount": 6000, "currency": "EUR"})
    now = platform.campaigns.view(ME, view.campaign.id).campaign
    with pytest.raises(ConflictError, match="another budget"):
        platform.assistant.apply(ME, now.id, proposal.proposal.id, revision=now.revision)


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"language": "Klingon"}, "A new language that is not valid: 'Klingon' is not a language"),
        ({"budget": {"amount": 5000}}, "A new budget that is not valid: currency: field required."),
        ({"duration_weeks": 60}, "A new duration that is not valid: input should be less than"),
        ({"objective": "money"}, "A new objective that is not valid: input should be 'awareness'"),
        ({"key_messages": ["x" * 201]}, "A new list of key messages that is not valid: string"),
        ({"exclusions": ["x"] * 3 + [""] + [str(n) for n in range(10)]}, "what must not be said"),
        ({"goal": None}, "A new goal that is not valid"),
    ],
)
def test_a_value_that_is_not_valid_is_left_out_with_the_reason(
    platform: Platform, fields: dict[str, Any], reason: str
) -> None:
    turn, _ = _ask(platform, _generated(platform), {"action": "change_brief", "fields": fields})
    assert turn.proposals == ()
    (refused,) = turn.turn.refused
    assert reason in refused and not refused.endswith("..")


def test_the_answer_is_for_the_user_and_not_in_the_language_of_the_texts(
    platform: Platform,
) -> None:
    _, prompt = _ask(platform, _generated(platform, language="it"))
    brief, _, ending = prompt.partition(QUESTION_MARK)
    assert "\nlanguage: it\n" in brief and LANGUAGE_RULE in ending
    assert "language of this last message, even if" in LANGUAGE_RULE and "brief" in LANGUAGE_RULE
