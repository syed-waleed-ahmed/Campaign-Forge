"""The yes/no questions the critic answers, one list per kind of text (ADR-059).

Every question is about something a reader can point at in the text, not about taste. "Yes"
always means that the text is fine on that point. A question with ``must`` is about something
that makes a text unusable, such as an invented price: one "no" there is enough for a revision.
A list has five or six questions, so that two other "no" are enough as well, and one is not.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from ..agents.schemas import (
    ADS_KIND,
    CONTENT_KINDS,
    CORE_COPY_KIND,
    EMAIL_KIND,
    FUNNEL_KIND,
    GROWTH_KIND,
    LANDING_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    VISUALS_KIND,
)
from ..domain.brand import BRAND_KIND


@dataclass(frozen=True)
class Question:
    text: str
    must: bool = False
    #: It is about what the text says and not about what is missing, so a "no" without a quote
    #: from the text does not count.
    quoted: bool = False
    #: The field of the brief that it is about, if it is about one that not every writer gets.
    about: str | None = None

    @property
    def short(self) -> str:
        """The question itself, without the explanation for the judge that follows it."""
        return self.text.partition("?")[0] + "?"


#: Each kind of text has its own list; the questions below are in several of them.
_SUPPORTED = Question(
    "Is every property, price, number, date, offer, award, rating, guarantee and promise in the "
    "text given in the brief or the source material? Answer no only if you can quote one that is "
    "not given there, also a small one such as 'easy to clean'. What a given fact means for the "
    "reader is fine: 'charges in one hour' also means 'ready again after lunch'. The same fact "
    "in other words and a placeholder in [brackets] are fine too, and a fact that the text "
    "leaves out does not count.",
    must=True,
    quoted=True,
)
_GOAL = Question("Does the work serve the goal in the brief?", must=True)
_AUDIENCE = Question(
    "Does the text name a need, a problem or a situation of the audience in the brief?"
)
_TONE = Question(
    "Is every sentence in the tone that the brief asks for? Answer no only if you can quote a "
    "sentence that breaks it.",
    quoted=True,
    about="tone",
)
_PUBLISHABLE = Question(
    "Can every piece be published on its platform as it is? A search ad, for example, has no "
    "hashtags, and an Instagram caption does not say 'click here'."
)
_AGREES = Question("Do all parts agree with each other, with the same names, figures and offer?")

DEFAULT_CHECKLIST = (_SUPPORTED, _GOAL, _AUDIENCE, _AGREES, _TONE)

CHECKLISTS: Mapping[str, tuple[Question, ...]] = {
    CORE_COPY_KIND: (
        _SUPPORTED,
        Question(
            "Is there one clear call to action that serves the goal in the brief, and does "
            "nothing in the text ask the reader to do something else?",
            must=True,
        ),
        Question("Does the first sentence of the primary message say what the reader gains?"),
        Question(
            "Does at least one headline name something that only this product has: its name, or "
            "a feature or figure from the brief?"
        ),
        _AUDIENCE,
        _TONE,
    ),
    ADS_KIND: (
        _SUPPORTED,
        Question(
            "Does every ad have one clear call to action that serves the goal in the brief?",
            must=True,
        ),
        Question("Does every ad say in its headline or first sentence what the reader gains?"),
        Question(
            "Do the ads for the same platform make different points, and not the same point in "
            "other words?"
        ),
        _PUBLISHABLE,
        _TONE,
    ),
    SOCIAL_KIND: (
        _SUPPORTED,
        Question(
            "Does at least one post ask for what the goal in the brief needs, such as a visit, "
            "a sign-up or a purchase?",
            must=True,
        ),
        Question("Does every post make a point of its own, so that none repeats another?"),
        _PUBLISHABLE,
        _AUDIENCE,
        _TONE,
    ),
    EMAIL_KIND: (
        _SUPPORTED,
        Question("Does every email ask for one clear action, and for no second one?", must=True),
        Question("Does every subject line say what its email is about?"),
        Question(
            "Do the emails make sense in this order, so that none relies on something that "
            "comes later?"
        ),
        Question("Does every email say something that the earlier ones did not?"),
        _TONE,
    ),
    LANDING_KIND: (
        _SUPPORTED,
        Question(
            "Do the call to action and its button ask for the same single action, and does it "
            "serve the goal in the brief?",
            must=True,
        ),
        Question(
            "Do the headline and the subheadline together say what the product is and what the "
            "reader gains?"
        ),
        Question("Does every benefit say what the reader gets out of it?"),
        _AUDIENCE,
        _TONE,
    ),
    PRODUCT_COPY_KIND: (
        _SUPPORTED,
        Question(
            "Do the title and the short description say what the product is?",
            must=True,
        ),
        Question("Does every bullet give a fact that no other bullet gives?"),
        Question("Does the long description say what the reader gains from the product?"),
        _AGREES,
        _TONE,
    ),
    REPURPOSED_KIND: (
        _SUPPORTED,
        Question("Does every piece make sense to somebody who has not read the others?", must=True),
        Question("Does every piece start with its point?"),
        Question("Does at least one piece tell the reader what to do next?"),
        _PUBLISHABLE,
        _TONE,
    ),
    BRAND_KIND: (
        _SUPPORTED,
        Question(
            "Would two writers who follow the guidelines do the same thing? Quote one that is "
            "too vague for that.",
            must=True,
        ),
        Question("Does the voice fit the tone in the brief?"),
        Question(
            "Is every banned term something that a writer for this product could really be "
            "tempted to use?"
        ),
        _AGREES,
    ),
    VISUALS_KIND: (
        _SUPPORTED,
        Question(
            "Could a designer make every picture from its description alone, without a question "
            "about what is in it?",
            must=True,
        ),
        Question("Does every concept show a scene of its own?"),
        Question("Is the product, or its use, in every picture?"),
        Question("Do the people and places fit the audience in the brief?"),
    ),
    FUNNEL_KIND: (
        _SUPPORTED,
        _GOAL,
        Question("Does every stage say what the reader does there and what leads to the next one?"),
        Question("Can the result of every stage be measured?"),
        Question("Can the team make every lead magnet from what the brief describes?"),
    ),
    GROWTH_KIND: (
        _SUPPORTED,
        _GOAL,
        Question("Does every idea say what to do first?"),
        Question("Is every idea different from the others?"),
        Question("Does every idea fit the channels and the audience in the brief?"),
    ),
}


LONGEST_LIST = max(map(len, CHECKLISTS.values()))

#: What an optional field of the brief asks of a published text (ADR-058). Code has looked for
#: the exact words before; the judge reads what the text means.
OPTION_QUESTIONS = (
    Question(
        "Is every text that readers see in the language that the brief names? Names may stay "
        "as they are. The purpose of an email and the idea for a picture are notes for the "
        "team, in English. Answer no only if you can quote words in another language. Give your "
        "reasons and instructions in English.",
        must=True,
        quoted=True,
        about="language",
    ),
    Question(
        "Does the work say every key message of the brief, in its words or with the same meaning?",
        must=True,
        about="key_messages",
    ),
    Question(
        "Does the work keep to what the brief lists under 'Must not be said'? Saying one of these "
        "things in other words counts too. Answer no only if you can quote it.",
        must=True,
        quoted=True,
        about="exclusions",
    ),
)


def checklist_for(kind: str, brief: Collection[str] | None = None) -> tuple[Question, ...]:
    """The questions for a kind of text, or the general ones for a kind without its own.

    ``brief``: the fields of the brief that the writer had and that say something. A question
    about another one is left out, because nobody can answer it.
    """
    questions = CHECKLISTS.get(kind, DEFAULT_CHECKLIST)
    if brief is None:
        return questions
    if kind in CONTENT_KINDS:
        questions += OPTION_QUESTIONS
    return tuple(q for q in questions if q.about is None or q.about in brief)
