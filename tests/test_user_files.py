"""Files people really upload: quoted thousands, European exports, long tables, odd encodings."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from campaign_forge import cli, cli_runs
from campaign_forge.agents.library import PerformanceAnalystAgent, RepurposerAgent
from campaign_forge.agents.schemas import BRIEF_KIND, SOURCES_KIND
from campaign_forge.agents.schemas_wave2 import (
    PerformanceReport,
    keyword_volumes,
    parse_performance_csv,
    totals,
)
from campaign_forge.domain.sources import MAX_SOURCE_CHARS, MAX_SOURCES, SourceBundle
from campaign_forge.exceptions import ConfigurationError
from campaign_forge.loaders import load_briefs
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.tools.sources import load_source_file, source_document
from campaign_forge.ui.views import EXAMPLE_BRIEF, user_sources

from .test_wave2 import BRIEF, _art, _ctx, _sources

HEADER = "channel,impressions,clicks,conversions,spend,revenue\n"


def _long_csv(rows: int) -> str:
    return HEADER + "".join(f"Channel {n:04d},1000,50,5,10.00,20.00\n" for n in range(rows))


# --------------------------------------------------------------------------- #
# CSV files keep their values
# --------------------------------------------------------------------------- #
def test_a_quoted_thousands_separator_survives_loading(tmp_path: Path) -> None:
    path = tmp_path / "ads.csv"
    path.write_text(HEADER + 'Instagram,"10,000","1,250",10,"$1,120.50",600\n', encoding="utf-8")
    (row,) = parse_performance_csv(load_source_file(path).content)
    assert (row.impressions, row.clicks, row.conversions) == (10_000, 1_250, 10)
    assert (row.spend, row.revenue) == (1120.50, 600.0)


def test_a_european_export_is_read_with_its_own_notation() -> None:
    text = (
        "Channel;Impressions;Clicks;Conversions;Cost;Revenue\n"
        "Instagram;10.000;250;10;12,50;1.600,00\n"
        "E-Mail;5.000;400;30;0;\n"
    )
    document = source_document("ads.csv", text.encode())
    instagram, email = parse_performance_csv(document.content)
    assert (instagram.impressions, instagram.spend, instagram.revenue) == (10_000, 12.5, 1600.0)
    assert (email.impressions, email.spend, email.revenue) == (5_000, 0.0, None)


def test_one_file_cannot_mix_two_number_notations() -> None:
    text = "channel;impressions;clicks;conversions;spend\nA;1000;10;1;12,50\nB;1000;10;1;12.50\n"
    with pytest.raises(ValueError, match="12,50.*12.50"):
        parse_performance_csv(text)


def test_an_ambiguous_number_follows_the_files_separator() -> None:
    comma_file = 'channel,impressions,clicks,conversions,spend\nA,900,10,1,"1,234"\n'
    semicolon_file = "channel;impressions;clicks;conversions;spend\nA;900;10;1;1.234\n"
    assert parse_performance_csv(comma_file)[0].spend == 1234.0
    assert parse_performance_csv(semicolon_file)[0].spend == 1234.0


def test_fractional_conversions_are_kept() -> None:
    text = HEADER + "Search,1000,100,12.5,100,\nSocial,1000,100,7,100,\n"
    rows = parse_performance_csv(text)
    assert [row.conversions for row in rows] == [12.5, 7]
    assert rows[0].cpa == 8.0
    total = totals(rows)
    assert total.conversions == 19.5
    report = PerformanceReport(
        source="ads.csv", rows=rows, total=total, summary="", insights=[], recommendations=[]
    ).to_markdown()
    assert "| 12.5 |" in report and "| 7 |" in report and "| 19.5 |" in report


def test_half_a_click_is_an_error_not_a_smaller_number() -> None:
    with pytest.raises(ValueError, match=r"row 2 .*clicks.*whole number"):
        parse_performance_csv(HEADER + "Search,1000,10.5,1,100,\n")


def test_a_total_row_of_an_export_is_not_counted_twice() -> None:
    rows = parse_performance_csv(
        HEADER + "Search,1000,100,1,100,\nTotal: Account,1000,100,1,100,\n"
    )
    assert [row.name for row in rows] == ["Search"]
    # A campaign may start with the word.
    kept = parse_performance_csv(HEADER + "Total Wine launch,1000,100,1,100,\n")
    assert [row.name for row in kept] == ["Total Wine launch"]


def test_keyword_volumes_of_a_semicolon_file() -> None:
    assert keyword_volumes("\ufeffKeyword;Volume\nTrinkflasche;1.200\nB;n/a\n") == {
        "trinkflasche": 1200
    }


# --------------------------------------------------------------------------- #
# Long files: whole rows, and the reader is told
# --------------------------------------------------------------------------- #
def test_a_csv_that_fits_is_used_completely() -> None:
    document = source_document("ads.csv", _long_csv(400).encode())
    assert len(parse_performance_csv(document.content)) == 400
    assert document.cut == ""


def test_a_long_csv_ends_after_a_whole_row_and_says_so() -> None:
    document = source_document("ads.csv", _long_csv(1000).encode())
    rows = parse_performance_csv(document.content)
    assert len(document.content) <= MAX_SOURCE_CHARS
    assert 200 < len(rows) < 1000
    assert document.cut == f"first {len(rows)} of 1,000 rows"


def test_long_text_says_how_much_was_used() -> None:
    document = source_document("notes.txt", b"x" * 25_000)
    assert len(document.content) == MAX_SOURCE_CHARS
    assert document.cut == "first 20,000 of 25,000 characters"


def test_totals_of_a_cut_file_are_labelled_in_the_report() -> None:
    document = source_document("ads.csv", _long_csv(1000).encode())
    sources = _art(SOURCES_KIND, SourceBundle(documents=(document,)))
    ctx, _ = _ctx()
    output = PerformanceAnalystAgent().run({"sources": sources}, ctx)
    report = output.artifact.as_model(PerformanceReport)
    assert report.source == f"ads.csv ({document.cut})"
    assert document.cut in report.to_markdown()


def test_a_step_says_when_it_reads_only_the_start_of_the_sources() -> None:
    ctx, _ = _ctx()
    long, short = (_sources(("post.md", "word " * n)) for n in (3_000, 10))
    brief = _art(BRIEF_KIND, BRIEF)
    notes = RepurposerAgent().run({"brief": brief, "sources": long}, ctx).notes
    assert "read the first 6,000 of 15,009 characters of your sources" in notes
    notes = RepurposerAgent().run({"brief": brief, "sources": short}, ctx).notes
    assert not any("characters of your sources" in note for note in notes)


def test_the_command_line_says_what_it_cut(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    monkeypatch.setattr(cli_runs, "build_engine", lambda settings: simulated_engine())
    (tmp_path / "ads.csv").write_text(_long_csv(1000), encoding="utf-8")
    (tmp_path / "brief.json").write_text(EXAMPLE_BRIEF.model_dump_json(), encoding="utf-8")
    argv = ["execute", "performance-review", "--brief", str(tmp_path / "brief.json")]
    cli.main([*argv, "--sources", str(tmp_path / "ads.csv"), "--json"])
    captured = capsys.readouterr()
    assert "ads.csv is too long: the run uses the first" in captured.err
    json.loads(captured.out)


# --------------------------------------------------------------------------- #
# Encodings
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_every_usual_encoding_keeps_header_and_umlauts(encoding: str) -> None:
    text = "channel,impressions,clicks,conversions,spend\nTürkei-Köln,1000,10,1,5\n"
    (row,) = parse_performance_csv(source_document("ads.csv", text.encode(encoding)).content)
    assert row.name == "Türkei-Köln"


def test_a_brief_saved_with_a_byte_order_mark_loads(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    path.write_text(EXAMPLE_BRIEF.model_dump_json(), encoding="utf-8-sig")
    assert load_briefs(path) == [EXAMPLE_BRIEF]


# --------------------------------------------------------------------------- #
# The dashboard uses the same reader
# --------------------------------------------------------------------------- #
def test_dashboard_files_go_through_the_same_reader() -> None:
    raw = ("\ufeff" + HEADER + 'Instagram,"10,000",250,10,12.50,\n').encode()
    bundle, messages = user_sources("  Hiking clubs  ", [("ads.csv", raw)])
    assert bundle is not None and messages == []
    notes, table = bundle.documents
    assert (notes.name, notes.content) == ("notes", "Hiking clubs")
    assert parse_performance_csv(table.content)[0].impressions == 10_000


def test_the_dashboard_says_what_it_cut_or_could_not_read() -> None:
    bundle, messages = user_sources(
        "", [("ads.csv", _long_csv(1000).encode()), ("bad.json", b"{"), ("empty.md", b"  ")]
    )
    assert bundle is not None and [d.name for d in bundle.documents] == ["ads.csv"]
    assert len(messages) == 3
    assert "ads.csv" in messages[0] and "of 1,000 rows" in messages[0]
    assert "bad.json is not valid JSON" in messages[1]
    assert "empty.md is empty" in messages[2]
    assert user_sources("  ", []) == (None, [])


def test_more_files_than_a_run_takes_are_named_not_a_crash() -> None:
    files = [(f"n{i}.txt", b"text") for i in range(MAX_SOURCES + 2)]
    bundle, messages = user_sources("", files)
    assert bundle is not None and len(bundle.documents) == MAX_SOURCES
    (message,) = messages
    assert "n10.txt, n11.txt" in message


def test_unsupported_types_are_still_refused() -> None:
    with pytest.raises(ConfigurationError, match="unsupported"):
        source_document("a.pdf", b"%PDF")
