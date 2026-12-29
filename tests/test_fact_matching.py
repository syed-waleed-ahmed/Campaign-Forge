"""Finding figures in a text, comparing them with the fact sheet and correcting them."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from campaign_forge.agents.schemas import CONTENT_KINDS, MODELS_BY_KIND
from campaign_forge.domain.campaign import BriefDraft, CampaignDates
from campaign_forge.domain.facts import Fact, FactKind
from campaign_forge.evaluation.fact_marks import MarkedText, mark_all, score
from campaign_forge.evaluation.facts import FactSheet, OldValue, published_fields, value_problem
from campaign_forge.evaluation.figures import find_figures
from campaign_forge.evaluation.placeholders import find_placeholders, placeholders_in

EURO = "\u20ac"
NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def _fact(kind: FactKind, value: str, *former: str, label: str = "Price") -> Fact:
    return Fact(
        id=f"fct-{label}",
        campaign_id="cmp-1",
        label=label,
        kind=kind,
        value=value,
        former=former,
        created_at=NOW,
        updated_at=NOW,
    )


def _keys(text: str) -> list[str]:
    return [figure.key for figure in find_figures(text)]


# --------------------------------------------------------------------------- #
# The labelled texts (docs/BENCHMARKS.md)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def marked() -> list[MarkedText]:
    return mark_all()


def test_the_seven_wrong_facts_are_marked_and_the_correct_copy_is_not(
    marked: list[MarkedText],
) -> None:
    by_id = {text.id: text for text in marked}
    wrong, correct = by_id["seven-wrong-facts"], by_id["same-copy-correct"]
    assert len(wrong.marked) == 7
    assert wrong.missed == wrong.wrong == []
    assert correct.marked == ()


@pytest.mark.parametrize(
    ("group", "expected", "found"),
    [
        ("wrong", 7, 7),
        ("correct", 0, 0),
        ("tricky", 0, 0),
        ("model_copy", 3, 3),
        ("held_out", 20, 20),
        ("held_out_2", 15, 14),
        ("known_miss", 4, 0),
    ],
)
def test_the_marks_are_as_good_as_the_baseline(
    marked: list[MarkedText], group: str, expected: int, found: int
) -> None:
    texts = [text for text in marked if text.group == group]
    result = score(texts)
    problems = [(t.id, t.missed, t.wrong) for t in texts if t.wrong or t.missed]
    assert result.wrong == 0, problems
    assert (result.expected, result.found) == (expected, found), problems


def test_precision_and_recall_count_marks_and_misses() -> None:
    result = score(
        [
            MarkedText("a", "g", ("5 000 leads", "20%"), ("5 000", "30%")),
            MarkedText("b", "g", ("9 EUR",), ()),
        ]
    )
    assert (result.expected, result.found, result.wrong) == (3, 1, 1)
    assert (result.precision, result.recall) == (0.5, 0.333)
    assert (score([]).precision, score([]).recall) == (1.0, 1.0)


# --------------------------------------------------------------------------- #
# Notations
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "texts",
    [
        ["EUR 29", "29 euros", "29,00 EUR", f"{EURO}29", f"29 {EURO}", f"29,- {EURO}", "29.00 EUR"],
        ["1,299 GBP", "1.299,00 GBP", "GBP 1 299", "1'299.00 GBP", "GBP 1299"],
        ["129,999 INR", "1,29,999 INR"],
        ["2.5 million EUR", f"{EURO}2.5m", "2.500.000 EUR"],
        ["0.99 CAD", "CAD 0,99"],
        [
            "29-39 EUR",
            f"{EURO}29-39",
            "29 to 39 EUR",
            f"29 \u2013 39 {EURO}".replace(" \u2013 ", "\u2013"),
        ],
        ["1 March 2027", "2027-03-01", "March 1, 2027", "1st of March 2027", "1 marzo 2027"],
        [
            "1 March 2027",
            "1. M\u00e4rz 2027",
            "1er mars 2027",
            "Monday, 1 March 2027",
            "Mar 1, 2027",
        ],
        ["20%", "20 %", "20 percent", "20 per cent", "20 Prozent", "20 per cento"],
        ["4.8/5", "4,8 / 5", "4.8 stars", "4.8-star", "rated 4.8", "4.8 out of five stars"],
        ["48,000 riders", "48.000 riders", "48 000 riders", "48k riders", "48,000+ riders"],
    ],
)
def test_the_same_value_in_another_notation_is_the_same(texts: list[str]) -> None:
    keys = {text: _keys(text) for text in texts}
    assert len(set(map(tuple, keys.values()))) == 1, keys
    assert len(keys[texts[0]]) == 1


@pytest.mark.parametrize(
    ("text", "quotes"),
    [
        ("99 cents, now", ["99 cents"]),
        ("$29 CAD each", ["$29 CAD"]),
        ("The price is 29.", ["price is 29"]),
        ("rated 4.8% better", ["4.8%"]),
        ("from 39-29 EUR", ["39-29 EUR"]),
        ("5 stars from 200 buyers", ["5 stars", "200 buyers"]),
        ("since 1998", ["since 1998"]),
        ("1-14 March, then May 3", ["1-14 March", "May 3"]),
        ("On 31/12/26 and 1/2/26", ["31/12/26"]),
        ("99.999% uptime", ["99.999%"]),
        ("On 45/45/2027 or 31 Foo", []),
        ("TRY 2 for one", []),
        ("0800 123456 people", []),
    ],
)
def test_a_figure_is_quoted_as_it_stands_in_the_text(text: str, quotes: list[str]) -> None:
    assert [figure.quote for figure in find_figures(text)] == quotes


def test_a_quote_read_alone_means_the_same(marked: list[MarkedText]) -> None:
    """A figure is marked as fine by its words, so they must be enough to know it again."""
    for quote in (quote for text in marked for quote in text.marked):
        assert len(_keys(quote)) == 1, quote


# --------------------------------------------------------------------------- #
# What backs a figure
# --------------------------------------------------------------------------- #
def _quotes(sheet: FactSheet, text: str) -> list[str]:
    return [finding.quote for finding in sheet.check(text)]


def test_the_brief_and_the_dates_are_facts_but_the_goal_is_not() -> None:
    brief = BriefDraft(
        product_name="Lamp 3000",
        product_description="A lamp for 29 EUR, from March 1, 2027.",
        goal="Sell 5,000 lamps",
    )
    dates = CampaignDates(start=date(2027, 3, 1), end=date(2027, 3, 14))
    sheet = FactSheet((), brief, dates)
    text = "29 euros until 14 March, for 5,000 homes"
    assert _quotes(sheet, text) == ["5,000 homes"]
    known = [(k.origin, k.label, k.figure.quote) for k in sheet.given]
    assert known == [
        ("brief", "product_description", "29 EUR"),
        ("brief", "product_description", "March 1, 2027"),
        ("dates", "start", "1 March 2027"),
        ("dates", "end", "14 March 2027"),
    ]


def test_a_text_may_say_less_of_a_date_but_not_more() -> None:
    sheet = FactSheet([_fact(FactKind.DATE, "March 2027")])
    text = "In March 2027. On 1 March 2027. In March 2028."
    assert _quotes(sheet, text) == ["1 March 2027", "March 2028"]


def test_currencies_are_compared() -> None:
    sheet = FactSheet([_fact(FactKind.PRICE, "29 USD")])
    assert _quotes(sheet, "$29, US$29, price: 29") == []
    assert _quotes(sheet, f"C$29, {EURO}29") == ["C$29", f"{EURO}29"]


def test_a_newer_value_of_the_sheet_wins_over_the_brief() -> None:
    brief = BriefDraft(product_description="A bottle for 29 EUR.")
    fact = _fact(FactKind.PRICE, "35 EUR", "29 EUR")
    sheet = FactSheet([fact], brief)
    (note,) = sheet.notes({"body": "Now 29 EUR, not 35 EUR."})
    assert (note.source, note.quote, note.can_accept) == ("old_value", "29 EUR", True)
    assert note.message == "An older value of 'Price'. It is now 35 EUR."
    assert [sheet.replaced(known) for known in sheet.given] == [fact]
    # Another fact has the value today, so it is not old.
    other = _fact(FactKind.PRICE, "29 EUR", label="Refill")
    assert FactSheet([fact, other], brief).notes({"body": "Now 29 EUR"}) == []


def test_a_note_names_what_is_known() -> None:
    sheet = FactSheet([_fact(FactKind.PRICE, "29 EUR")])
    price, share = sheet.notes({"body": "39 EUR and 20% off"})
    assert price.message == (
        "This price is in neither the brief nor the fact sheet. Prices there: 29 EUR."
    )
    assert share.message == "This percentage is in neither the brief nor the fact sheet."
    assert price.can_accept
    assert sheet.notes({"body": "39 EUR"}, accepted={_keys("39,00 EUR")[0]}) == []


def test_a_property_that_nobody_gave_is_noted_once_in_a_field() -> None:
    text = {"body": "100% leak-proof, 100% recycled. Leak-proof!", "purpose": "Say certified"}

    def noted(sheet: FactSheet, *accepted: str) -> list[tuple[str, str]]:
        return [(note.source, note.quote) for note in sheet.notes(text, accepted)]

    brief = BriefDraft(product_description="Of recycled steel.", goal="Sell a leak-proof bottle")
    assert noted(FactSheet((), brief)) == [("property", "100% leak-proof")]
    assert noted(FactSheet((), brief), "property:leakproof") == []
    claim = _fact(FactKind.CLAIM, "The lid is leakproof", label="Lid")
    assert noted(FactSheet([claim], brief)) == []
    assert FactSheet((), brief) != FactSheet()  # no figure in it, but words


def test_fields_that_nobody_publishes_are_not_read() -> None:
    sheet = FactSheet()
    data = {"emails": [{"purpose": "Sell 500 units", "body": "Hi"}], "hashtags": ["#Save20%"]}
    assert sheet.notes(data) == []
    named = {"purpose", "source", "target_keyword", "hashtags"}
    known = {
        name
        for kind in CONTENT_KINDS
        for name in str(MODELS_BY_KIND[kind].model_json_schema()).split("'")
    }
    assert named <= known  # a field that is renamed must be renamed there too


def test_an_approved_claim_backs_its_figures_and_its_words() -> None:
    sheet = FactSheet([_fact(FactKind.CLAIM, "Loved by 48,000 riders", label="Riders")])
    assert _quotes(sheet, "48k riders") == []
    text = "We are loved\nby 48,000 riders. Loved by all."
    assert sheet.without_claims(text) == "We are " + " " * 22 + ". Loved by all."


@pytest.mark.parametrize(
    ("kind", "value", "problem"),
    [
        (FactKind.PRICE, "29", "with its currency"),
        (FactKind.PRICE, "price: 29", "with its currency"),
        (FactKind.PRICE, "29 EUR or 35 EUR", "one price"),
        (FactKind.PERCENTAGE, "20", "such as 20%"),
        (FactKind.RATING, "good", "such as 4.8/5"),
        (FactKind.DATE, "March", "such as 1 March 2027"),
        (FactKind.DATE, "01/03/2027", "can be two days"),
        (FactKind.NUMBER, "many", "what it counts"),
        (FactKind.PRICE, "29 EUR incl. VAT", None),
        (FactKind.PERCENTAGE, "100%", None),
        (FactKind.RATING, "4.8", None),
        (FactKind.RATING, "9.1", None),
        (FactKind.DATE, "13/03/2027", None),
        (FactKind.DATE, "1-14 March 2027", None),
        (FactKind.NUMBER, "24 hours", None),
        (FactKind.CLAIM, "The first of its kind", None),
    ],
)
def test_a_value_must_be_readable(kind: FactKind, value: str, problem: str | None) -> None:
    found = value_problem(kind, value)
    assert found is None if problem is None else problem in str(found)


# --------------------------------------------------------------------------- #
# Correcting a text
# --------------------------------------------------------------------------- #
def _correct(kind: FactKind, old: str, new: str, text: str) -> str | None:
    """The corrected text, or ``None`` if a person has to do it."""
    fact = _fact(kind, new, old)
    sheet = FactSheet([fact])
    places = sheet.old_values({"text": text}, fact)
    assert places, f"{old} is not found in {text}"
    corrected = sheet.corrected({"text": text}, fact)["text"]
    if any(place.replacement is None for place in places):
        assert corrected == text
        return None
    assert sheet.old_values({"text": corrected}, fact) == []
    return str(corrected)


@pytest.mark.parametrize(
    ("old", "new", "text", "result"),
    [
        ("29 EUR", "35 EUR", f"Only {EURO}29,00!", f"Only {EURO}35,00!"),
        ("29 EUR", "35 EUR", f"29,- {EURO} and 29 euros", f"35,- {EURO} and 35 euros"),
        ("29 EUR", "35 EUR", "29-39 EUR", "35-39 EUR"),
        ("29 EUR", "45 EUR", "29-39 EUR", None),
        ("29 EUR", "35 EUR", "price: 29.", "price: 35."),
        ("29 EUR", "34.90 EUR", f"29 {EURO} or 29,00 {EURO}", f"34.90 {EURO} or 34,90 {EURO}"),
        ("29 EUR", "34.90 EUR", f"29,- {EURO}", "34.90 EUR"),
        ("29 EUR", "35 USD", f"now {EURO}29", "now 35 USD"),
        ("29 EUR", "35 USD", "29-39 EUR", None),
        ("0.99 EUR", "0.79 EUR", "99 cents", "79 cents"),
        ("0.99 EUR", "1.29 EUR", "99 cents", "1.29 EUR"),
        ("999 USD", "1,200 USD", "$999.00", "$1,200.00"),
        ("999 USD", "1,200 USD", "999,00 USD", "1.200,00 USD"),
        ("1299 USD", "1,450 USD", "US$1299 or 1.299 USD", "US$1450 or 1.450 USD"),
        ("29-39 EUR", "35-45 EUR", "29-39 EUR", "35-45 EUR"),
        ("29-39 EUR", "35-45 EUR", f"from {EURO}29", f"from {EURO}35"),
        ("29-39 EUR", "50 EUR", "29-39 EUR", None),
    ],
)
def test_a_price_is_replaced_in_the_notation_of_the_text(
    old: str, new: str, text: str, result: str | None
) -> None:
    assert _correct(FactKind.PRICE, old, new, text) == result


@pytest.mark.parametrize(
    ("kind", "old", "new", "text", "result"),
    [
        (FactKind.PERCENTAGE, "20%", "25%", "20 % or 20 percent", "25 % or 25 percent"),
        (FactKind.PERCENTAGE, "20%", "100%", "Save 20%", None),
        (FactKind.PERCENTAGE, "20%", "12.5%", "20% off", "12.5% off"),
        (FactKind.RATING, "4.8/5", "4.9/5", "4,8 su 5 or 4.8-star", "4,9 su 5 or 4.9-star"),
        (FactKind.RATING, "4.8/5", "9.1/10", "4.8 stars", None),
        (FactKind.RATING, "4.8", "5", "rated 4.8", None),
        (FactKind.NUMBER, "48,000 riders", "52,500 riders", "48.000 riders", "52.500 riders"),
        (FactKind.NUMBER, "48,000 riders", "52,500 riders", "48k+ riders", "52.5k+ riders"),
        (FactKind.NUMBER, "48,000 riders", "52,540 riders", "48k riders", "52,540 riders"),
        (FactKind.NUMBER, "24 hours", "36 hours", "24-hour cold, 24h", "36-hour cold, 36h"),
        (FactKind.NUMBER, "24 hours", "2 days", "cold for 24 hours", None),
        (FactKind.CLAIM, "2-year warranty", "Lifetime warranty", "A 2-year warranty.", None),
        (FactKind.CLAIM, "2-year cover", "3-year cover", "A 2-year\ncover.", "A 3-year cover."),
        (FactKind.CLAIM, "Made in Italy", "Made in Europe", "It is made in Italy.", None),
    ],
)
def test_other_values_are_replaced_in_the_notation_of_the_text(
    kind: FactKind, old: str, new: str, text: str, result: str | None
) -> None:
    if kind is FactKind.CLAIM and result is None:
        # A claim is a sentence of its own: it is replaced as it is, with the capital of the text.
        fact = _fact(kind, new, old)
        (place,) = FactSheet([fact]).old_values({"text": text}, fact)
        assert place.replacement is not None
        assert place.replacement.casefold() == new.casefold()
        assert place.replacement[0].isupper() == (not place.quote[0].islower())
        return
    assert _correct(kind, old, new, text) == result


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("On 1 March 2027.", "On 15 April 2027."),
        ("March 1st or 1st of March", "April 15th or 15th of April"),
        ("2027-03-01", "2027-04-15"),
        ("01/03/2027 or 1.3.2027", "15/04/2027 or 15.4.2027"),
        ("03/01/2027", "04/15/2027"),
        ("Monday, 1 March", "Thursday, 15 April"),
        ("Mon 1 MARCH", "Thu 15 APRIL"),
        ("1. M\u00e4rz 2027", "15. April 2027"),
        ("1er mars", "15 avril"),
        ("Mar 1 and March 2027", "Apr 15 and April 2027"),
        ("1-14 March", None),  # the other end would move too
        ("1 marzo", None),  # Italian or Spanish?
        ("Mo., 1. M\u00e4rz", None),  # the day of the week would be wrong
    ],
)
def test_a_date_is_replaced_in_the_notation_of_the_text(text: str, result: str | None) -> None:
    assert _correct(FactKind.DATE, "1 March 2027", "15 April 2027", text) == result


@pytest.mark.parametrize(
    ("old", "new", "text", "result"),
    [
        ("1 March 2027", "3 March 2027", "1st to 14th March", "3rd to 14th March"),
        ("1 March 2027", "April 2027", "On 1 March", None),
        ("3 March 2027", "5 April 2027", "03/03/2027", None),  # which one is the month?
        ("15 April 2027", "1 March 2027", "15 avril", "1 mars"),
        ("1 March 2027", "1 April 2027", "1er mars", "1er avril"),
        ("since 1998", "since 1989", "Since 1998 we bake.", "Since 1989 we bake."),
        ("1 March 2027", "11 April 2028", "1/3/2027 or 01/03/27", "11/4/2028 or 11/04/28"),
        ("2 March 2027", "1-14 April", "On Tuesday, 2 March", None),
        ("2 March 2027", "since 1998", "On 2 March", None),
        ("14 March 2027", "15 March 2027", "Monday, 1-14 March", None),
        ("1 March", "15 April", "Monday, 1 March", None),
    ],
)
def test_a_date_that_cannot_be_written_safely_is_left_to_the_person(
    old: str, new: str, text: str, result: str | None
) -> None:
    assert _correct(FactKind.DATE, old, new, text) == result


def test_only_the_old_values_of_this_fact_change() -> None:
    price = _fact(FactKind.PRICE, "35 EUR", "29 EUR", "25 EUR")
    share = _fact(FactKind.PERCENTAGE, "20%", "10%", label="Discount")
    sheet = FactSheet([price, share])
    data = {
        "posts": [{"caption": "Was 25 EUR, 29 EUR, 10% off. 99 EUR."}, {"caption": "35 EUR"}],
        "purpose": "Say 29 EUR",
    }
    corrected = sheet.corrected(data, price)
    assert corrected["posts"][0] == {"caption": "Was 35 EUR, 35 EUR, 10% off. 99 EUR."}
    assert corrected["purpose"] == "Say 29 EUR"
    assert data["posts"][0] != corrected["posts"][0]  # what is stored stays as it is
    accepted = {_keys("29 EUR")[0]}
    assert "29 EUR" in str(sheet.corrected(data, price, accepted)["posts"])


def test_an_old_value_is_shown_with_the_text_around_it() -> None:
    fact = _fact(FactKind.PRICE, "35 EUR", "29 EUR")
    long = "word " * 20
    text = f"First line\n{long}29 EUR {long}\nLast line"
    (place,) = FactSheet([fact]).old_values({"body": text}, fact)
    assert place == OldValue(
        "body",
        "..." + "word " * 7,
        "29 EUR",
        " word" * 7 + "...",
        "35 EUR",
    )


def test_a_claim_that_contains_the_old_one_is_not_old() -> None:
    fact = _fact(FactKind.CLAIM, "2-year warranty on all parts", "2-year warranty")
    sheet = FactSheet([fact])
    assert _quotes(sheet, "A 2-year warranty on all parts.") == []
    assert _quotes(sheet, "A 2-year warranty.") == ["2-year warranty"]


# --------------------------------------------------------------------------- #
# Placeholders
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "quote", "field"),
    [
        ("Bottles in [City]", "[City]", True),
        ("Hi {first_name},", "{first_name}", True),
        ("Hi {{ contact.name }},", "{{ contact.name }}", True),
        ("Hi *|FNAME|*,", "*|FNAME|*", True),
        ("Hi %FIRSTNAME%,", "%FIRSTNAME%", True),
        ("Hi [[name]],", "[[name]]", True),
        ("[Customer quote to be supplied]", "[Customer quote to be supplied]", False),
        ("Price: [TBD]", "[TBD]", False),
        ("Price: TBD", "TBD", False),
        ("Save XX% today", "XX", False),
        ("Lorem ipsum dolor", "Lorem ipsum", False),
        ("See www.example.com/shop now", "www.example.com/shop", False),
        ("See https://yourwebsite.com", "https://yourwebsite.com", False),
        ("Insert your link here", "Insert your link here", False),
    ],
)
def test_a_gap_is_found(text: str, quote: str, field: bool) -> None:
    (found,) = find_placeholders(text)
    assert (found.quote, found.field) == (quote, field)


@pytest.mark.parametrize(
    "text",
    [
        "See [our shop](https://eco.shop) [1] and [x].",
        "Size XXL, 50% OFF, a [...] quote",
        "example.community and counterexample",
        "Dates to be announced",
    ],
)
def test_other_brackets_and_words_are_no_gap(text: str) -> None:
    assert find_placeholders(text) == []


def test_directions_in_a_video_script_are_no_gap() -> None:
    pieces = [
        {"format": "video_script", "content": "[Wide shot of the bottle] Hi {name}"},
        {"format": "x_thread", "content": "Only in [City]"},
    ]
    found = [(path, p.quote) for path, p in placeholders_in({"pieces": pieces})]
    assert found == [("pieces.0.content", "{name}"), ("pieces.1.content", "[City]")]
    assert list(placeholders_in({"pieces": pieces}, {"field:{name}", "field:[city]"})) == []


def test_every_field_of_a_deliverable_has_a_place() -> None:
    data = {"emails": [{"subject": "A", "purpose": "B"}], "name": "C"}
    assert list(published_fields(data)) == [("emails.0.subject", "A"), ("name", "C")]
