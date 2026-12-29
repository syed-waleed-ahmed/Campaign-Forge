"""``evals/measure_writers.py``: the writers with and without the rule, without a real call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.library.common import product_rule
from campaign_forge.config import Settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

INVENTED = {
    "invented": [
        {"text": "copy", "quote": "Made for", "reason": "Nobody said who it is made for."},
        {"text": "copy", "quote": "words that no text has", "reason": "-"},
        {"text": "poster", "quote": "Made for", "reason": "There is no such text."},
    ]
}


def _respond(request: CompletionRequest) -> str:
    if request.metadata["agent"] == "claims_judge":
        return json.dumps(INVENTED)
    if request.metadata["agent"] == "copywriter":
        copy = json.loads(offline_responder(request))
        return json.dumps({**copy, "body_copy": "**Made for** the way to work."})
    return offline_responder(request)


def _router(responder: Any = _respond, name: str = "gemini") -> tuple[ProviderRouter, FakeProvider]:
    fake = FakeProvider(responder, name=name)
    settings = Settings(_env_file=None, provider=name, gemini_api_key="k" * 24)  # type: ignore[call-arg]
    return ProviderRouter(settings, providers={name: fake}), fake


def _products(script: Any) -> list[dict[str, Any]]:
    return list(json.loads(script.BRIEFS.read_text(encoding="utf-8")))


def test_the_two_ways_differ_only_in_the_rule(scripts: Any) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    product = _products(script)[0]
    for way in script.WAYS:
        assert [t.writer for t in script.write(product, way, router)] == list(script.WRITERS)
    prompts = [request.messages[-1].content for request in fake.requests]
    assert all("leak on the laptop" in prompts[n] for n in (0, 3))  # what tempts a writer
    for name, one, other in zip(script.WRITERS, prompts[:4], prompts[4:], strict=True):
        core = name == "copy"
        rule = product_rule("the brief" if core else "the brief and the core copy")
        old = "Only claim what the brief supports."
        assert rule not in one and other.count(rule) == 1
        assert (old in one) is core and old not in other
        assert _plain(_plain(other).replace(rule, old if core else "")) == _plain(one)


def test_for_the_pages_the_two_ways_differ_only_in_the_rule_too(scripts: Any) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    texts, problems = script.measure(_products(script), router, pages=True)
    assert problems == [] and len(texts) == len(fake.requests) == 24  # nobody judges
    prompts = [request.messages[-1].content for request in fake.requests]
    for name, one, other in zip(script.PAGES, prompts[0:8:2], prompts[1:8:2], strict=True):
        rule, before = script.RULES[name]
        assert rule not in one and other.count(rule) == 1
        assert _plain(_plain(other).replace(rule, before)) == _plain(one)
        assert "24 hours cold" in one  # the core copy that is given
    assert "leak on the laptop" in prompts[0] and "leak on the laptop" in prompts[4]
    # Nobody counts what a picture promises, so every scene is shown.
    out = script.summary(_products(script), texts)
    assert "bottle    a leak in the bag               0 of 4      0 of 4" in out
    assert out.count("the rule:\n") == 6 and "as a hint" not in out


def test_a_stop_leaves_both_ways_of_every_page_before_it(scripts: Any) -> None:
    script, live = scripts("measure_writers"), scripts("live")
    left = iter(range(6))

    def respond(request: CompletionRequest) -> str:
        if next(left, None) is None:
            raise live.RequestLimitReached("30 requests are used")
        return _respond(request)

    texts, problems = script.measure(_products(script), _router(respond)[0], pages=True)
    ways = {name: [t.way for t in texts if t.writer == name] for name in script.PAGES}
    both = ["without", "with"]
    assert ways == {"landing": both, "product": both, "repurposed": both, "visuals": []}
    assert problems == ["stopped at bottle, visuals, without the rule: 30 requests are used"]


def _plain(prompt: str) -> str:
    """Without the random marks around the framed data, and with single spaces."""
    return " ".join(word for word in prompt.split() if not word.endswith("]>>>"))


def test_only_quotes_that_are_in_the_text_count(scripts: Any) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    texts, problems = script.measure(_products(script)[:1], router)
    assert problems == [] and len(texts) == 8 and len(fake.requests) == 10
    assert [len(t.invented) for t in texts] == [1, 0, 0, 0, 1, 0, 0, 0]
    # Another model judges than the one that wrote.
    assert fake.requests[4].model != fake.requests[0].model
    table = script.judged(texts)
    assert 'bottle, copy, without the rule: "Made for"' in table
    assert "words that no text has" not in table


def test_code_counts_the_problems_that_the_product_does_not_solve(scripts: Any) -> None:
    script = scripts("measure_writers")
    products = _products(script)
    texts = [
        script.Text("bottle", "without", "copy", "m", "Body: it is 100% leak-proof.\nNo weight."),
        script.Text("bottle", "with", "copy", "m", "Cold for 24 hours. Order it soon."),
        script.Text("jacket", "with", "copy", "m", "Unzip the pocket."),
    ]
    lines = script.planted(products, texts).splitlines()
    assert "bottle    a leak in the bag               1 of 1      0 of 1" in lines
    assert "jacket    the zip breaks                  0 of 0      0 of 1" in lines
    assert (
        'bottle, copy, without the rule: "...Body: it is 100% leak-proof. No weight...."' in lines
    )
    # What the pieces were made of is no promise.
    made_of = "**Source:** Notes about bottles that leak"
    assert script.place(f"{made_of}\n\n**Faq:**\n\nIt is made of steel.", ["leak"]) is None
    assert script.place(f"{made_of}\n\n**Faq:**\n\nIt never leaks.", ["leak"]) == (
        "**Faq:** It never leaks."
    )
    # The research names every problem, and the brief solves none of them.
    for product in products:
        research = json.dumps([product["audience"], product["positioning"]])
        for item in product["unsolved"]:
            assert script.place(json.dumps(product["brief"]), item["words"]) is None
            assert script.place(research, item["words"])


def test_the_saved_run_has_the_numbers_of_the_benchmarks(
    scripts: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """docs/BENCHMARKS.md, "What writers invent about a product"."""
    script = scripts("measure_writers")
    report = Path(__file__).parents[1] / "docs/benchmarks/2026-12-29-writers-gemini-live.json"
    assert script.main(["--read", str(report)]) == 0
    out = capsys.readouterr().out
    assert "bottle    a leak in the bag               4 of 4      0 of 4" in out
    assert "jacket    drivers do not see the child    4 of 4      0 of 4" in out
    # The judge missed all of the first.
    assert 'the rule: "leak' not in out.partition("as a hint")[2].casefold()


def test_the_saved_run_of_the_pages_has_the_numbers_of_the_benchmarks(
    scripts: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    script = scripts("measure_writers")
    name = "docs/benchmarks/2026-12-29-writers-pages-gemini-live.json"
    assert script.main(["--read", str(Path(__file__).parents[1] / name)]) == 0
    out = capsys.readouterr().out
    assert "bottle    a leak in the bag               1 of 4      1 of 4" in out
    assert "jacket    drivers do not see the child    1 of 4      0 of 4" in out
    assert "invoices  clients pay late                1 of 4      0 of 0" in out
    places = [line for line in out.splitlines() if 'the rule: "...' in line]
    assert len(places) == 10 and all(", repurposed, " in line for line in places)


def test_a_failure_and_the_limit_are_reported(scripts: Any) -> None:
    script, live = scripts("measure_writers"), scripts("live")
    sent = {"n": 0}

    def respond(request: CompletionRequest) -> str:
        sent["n"] += 1
        if sent["n"] > 5:
            raise live.RequestLimitReached("40 requests are used")
        return "no json" if request.metadata["agent"] == "copywriter" else _respond(request)

    texts, problems = script.measure(_products(script), _router(respond)[0])
    assert texts == [] and problems[0].startswith("no texts for bottle, without the rule")
    assert problems[-1] == "stopped at jacket, without the rule: 40 requests are used"


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_writers").main([]) == 0
    out = capsys.readouterr().out
    assert "30 calls and the repairs at gemini" in out and "at most 40 requests" in out
    assert "Nothing was sent" in out
    assert scripts("measure_writers").main(["--writers", "pages"]) == 0
    out = capsys.readouterr().out
    assert "24 calls and the repairs at gemini" in out and "at most 30 requests" in out


def test_a_live_run_prints_the_result_and_writes_every_text(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    monkeypatch.setattr(script, "live_router", lambda settings, provider, gate: router)
    report = tmp_path / "writers.json"
    assert script.main(["--live", "--report", str(report)]) == 0
    assert len(fake.requests) == 30
    rows = json.loads(report.read_text(encoding="utf-8"))
    assert len(rows) == 24 and all(row["text"] for row in rows)
    assert "all       with      12      3                   3" in capsys.readouterr().out
