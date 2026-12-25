"""Files people really upload: quoted thousands, European exports, long tables, odd encodings."""

from __future__ import annotations

import codecs
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from campaign_forge import cli, cli_runs
from campaign_forge.agents.library import PerformanceAnalystAgent, RepurposerAgent
from campaign_forge.agents.schemas import (
    BRIEF_KIND,
    SOURCES_KIND,
    PerformanceReport,
    keyword_volumes,
    parse_performance_csv,
    totals,
)
from campaign_forge.cli_memory import load_brand
from campaign_forge.config import Settings
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.sources import (
    MAX_SOURCE_CHARS,
    MAX_SOURCES,
    SourceBundle,
    SourceDocument,
)
from campaign_forge.domain.tables import read_table
from campaign_forge.exceptions import (
    CampaignForgeError,
    ConfigurationError,
    WorkflowValidationError,
)
from campaign_forge.loaders import load_briefs
from campaign_forge.orchestration import get_template, load_definition
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.services.lab import load_dataset
from campaign_forge.tools.sources import load_source_file, source_document
from campaign_forge.ui.views import (
    EXAMPLE_BRIEF,
    parse_brand_json,
    parse_brief_json,
    user_sources,
)

from .agent_helpers import BRIEF, artifact, run_context, sources_of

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


def test_a_channel_named_like_a_total_is_dropped_only_if_it_is_one() -> None:
    rows = "Search,1000,100,1,100,\nSocial,500,50,1,50,\n"
    kept = parse_performance_csv(HEADER + rows + "Total-Energies,700,70,1,70,\n")
    assert [row.name for row in kept] == ["Search", "Social", "Total-Energies"]
    summed = parse_performance_csv(HEADER + rows + "Total - all campaigns,1500,150,2,150,\n")
    assert [row.name for row in summed] == ["Search", "Social"]


def test_very_small_fractions_do_not_disappear_from_the_total() -> None:
    rows = parse_performance_csv(HEADER + "Search,1000,100,0.00001,100,\n")
    assert totals(rows).conversions == 0.00001
    assert totals(rows).cpa == rows[0].cpa
    noisy = parse_performance_csv(HEADER + "A,1,1,0.1,1,\nB,1,1,0.2,1,\n")
    assert totals(noisy).conversions == 0.3


@pytest.mark.parametrize(
    ("conversions", "shown"),
    [("1.999", "2"), ("0.001", "0"), ("12.50", "12.5"), ("1200.5", "1,200.5")],
)
def test_fractions_are_shown_without_a_bare_point(conversions: str, shown: str) -> None:
    rows = parse_performance_csv(HEADER + f"Search,1000,100,{conversions},100,\n")
    report = PerformanceReport(
        source="ads.csv", rows=rows, total=totals(rows), summary="", insights=[], recommendations=[]
    )
    assert f"| 100 | {shown} | 100.00 |" in report.to_markdown()


@pytest.mark.parametrize(
    ("spend", "value"), [("+12.50", 12.5), ("1.2e3", 1200.0), ("+1.234,50", 1234.5)]
)
def test_signs_and_exponents_show_the_decimal_mark_too(spend: str, value: float) -> None:
    text = f"channel;impressions;clicks;conversions;spend\nA;+1000;10;1;{spend}\n"
    (row,) = parse_performance_csv(text)
    assert (row.impressions, row.spend) == (1000, value)


def test_keyword_volumes_use_the_notation_of_the_file() -> None:
    assert keyword_volumes("keyword;volume\nA;1.200,0\nB;1,5\nC;300\n") == {"a": 1200, "c": 300}
    assert keyword_volumes('keyword,volume\nA,"1,200.0"\nB,1.5\n') == {"a": 1200}
    # Both notations in one file: only what means the same in either is used.
    mixed = "keyword;volume\nA;1,5\nB;2.5\nC;1.200\nD;40\n"
    assert keyword_volumes(mixed) == {"c": 1200, "d": 40}


def test_keyword_volumes_of_a_semicolon_file() -> None:
    assert keyword_volumes("\ufeffKeyword;Volume\nTrinkflasche;1.200\nB;n/a\n") == {
        "trinkflasche": 1200
    }


def test_a_stated_separator_is_kept_when_the_header_does_not_show_it() -> None:
    text = (
        'sep=;\n"metadata\nannotation";channel;impressions;clicks;conversions;spend\n'
        "x;A;1000;10;1;12,50\n"
    )
    (row,) = parse_performance_csv(source_document("ads.csv", text.encode()).content)
    assert (row.name, row.spend) == ("A", 12.5)


def test_a_tab_separated_table_keeps_its_empty_outer_cells() -> None:
    """An export with an unnamed first column, and a last column that is empty at the end."""
    text = (
        "\tchannel\timpressions\tclicks\tconversions\tspend\trevenue\n"
        "1\tSearch\t1000\t100\t10\t50.00\t90.00\n"
        "2\tSocial\t2000\t150\t5\t40.00\t\n"
    )
    for document in (
        source_document("ads.csv", text.encode()),
        source_document("ads.txt", b"\n" + text.encode()),
        SourceDocument(name="ads", content=f"\n{text}  \n"),
    ):
        _, table = read_table(document.content)
        assert [len(row) for row in table] == [7, 7, 7]
        search, social = parse_performance_csv(document.content)
        assert (search.name, search.impressions, search.revenue) == ("Search", 1000, 90.0)
        assert (social.name, social.spend, social.revenue) == ("Social", 40.0, None)


@pytest.mark.parametrize("content", ["", "  \n ", "\t\t\n\t"])
def test_a_source_without_any_text_is_refused(content: str) -> None:
    with pytest.raises(ValidationError, match="content"):
        SourceDocument(name="notes", content=content)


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


#: As many commas as semicolons: only the file's own "sep=;" line tells the separator.
UNCLEAR_HEADER = "Keyword;Volume, monthly\n"


@pytest.mark.parametrize("word", ["shoes", "running shoes", "a", "ab", "abc", "abcd", "abcde"])
def test_the_line_that_names_the_separator_counts_for_the_limit(word: str) -> None:
    rows = "".join(f"{word} {n:04d};{n % 90 + 10}\n" for n in range(4000))
    document = source_document("keywords.csv", ("sep=;\n" + UNCLEAR_HEADER + rows).encode())
    separator, (_, *kept) = read_table(document.content)
    assert (separator, kept[-1][0]) == (";", f"{word} {len(kept) - 1:04d}")
    assert document.cut == f"first {len(kept):,} of 4,000 rows"
    # No room for one more row, and never over the limit.
    assert MAX_SOURCE_CHARS - len(f"\n{word} 0000;10") < len(document.content) <= MAX_SOURCE_CHARS


@pytest.mark.parametrize("size", [19_994, 19_995, 19_996, 20_000])
@pytest.mark.parametrize("rows", [1, 2])
def test_a_table_with_such_a_line_is_whole_or_cut_but_never_refused(size: int, rows: int) -> None:
    first = "shoe;10\n" * (rows - 1)
    table = UNCLEAR_HEADER + first
    table += "x" * (size - len(table) - 4) + ";10\n"
    document = source_document("keywords.csv", ("sep=;\n" + table).encode())
    assert len(document.content) <= MAX_SOURCE_CHARS
    assert document.content.startswith(("sep=;\n" + UNCLEAR_HEADER + first).strip())
    # The last line break is not part of the content: 6 + 19,995 - 1 characters still fit.
    assert (document.cut == "") == (size <= 19_995)
    if rows == 2 and document.cut:
        assert document.cut == "first 1 of 2 rows"


@pytest.mark.parametrize(("size", "cut"), [(20_001, ""), (20_002, "first 1 of 2 rows")])
def test_a_clear_header_needs_no_such_line_and_no_room_for_it(size: int, cut: str) -> None:
    table = "Keyword;Volume\nshoe;10\n"
    table += "x" * (size - len(table) - 4) + ";10\n"
    document = source_document("keywords.csv", ("sep=;\n" + table).encode())
    assert document.cut == cut
    assert document.content == (table if not cut else "Keyword;Volume\nshoe;10\n").strip()


def test_a_header_too_long_for_a_csv_cell_in_the_wrong_reading_is_cut_as_text() -> None:
    # Two cells of 70,000 characters. Split at commas they are one, which csv refuses.
    raw = 'sep=;\n"a\n' + "x" * 70_000 + '";' + "y" * 70_000 + "\nshoe;10\n"
    document = source_document("keywords.csv", raw.encode())
    assert document.content == raw[: MAX_SOURCE_CHARS - 3] + "..."
    assert document.cut == f"first 20,000 of {len(raw) - 1:,} characters"


def test_a_file_with_nothing_but_separators_is_kept_as_text() -> None:
    assert source_document("keywords.csv", b"sep=;\n;;;\n").content == "sep=;\n;;;"


def test_long_text_says_how_much_was_used() -> None:
    document = source_document("notes.txt", b"x" * 25_000)
    assert len(document.content) == MAX_SOURCE_CHARS
    assert document.cut == "first 20,000 of 25,000 characters"


def test_totals_of_a_cut_file_are_labelled_in_the_report() -> None:
    document = source_document("ads.csv", _long_csv(1000).encode())
    sources = artifact(SOURCES_KIND, SourceBundle(documents=(document,)))
    ctx, _ = run_context()
    output = PerformanceAnalystAgent().run({"sources": sources}, ctx)
    report = output.artifact.as_model(PerformanceReport)
    assert report.source == f"ads.csv ({document.cut})"
    assert document.cut in report.to_markdown()


def _long_semicolon_csv(last_rows: str, impressions: str = "900") -> bytes:
    header = "channel;impressions;clicks;conversions;spend\n"
    rows = "".join(f"Channel {n:04d};{impressions};50;5;1.234\n" for n in range(1000))
    return (header + rows + last_rows).encode()


@pytest.mark.parametrize(
    ("last_row", "spend"),
    [
        ("Last;900;50;5;12.50\n", 1.234),  # a decimal point
        ("Last;1,234;50;5;2.345\n", 1.234),  # a comma that can only separate thousands
        ("Last;900;50;5;12,50\n", 1234.0),
        ("Last;900;50;5;2.345\n", 1234.0),  # nothing shows it: the separator decides
        ("Version 1.5;900;50;5;2.345\n", 1234.0),  # not a number of the table
    ],
)
def test_the_rows_left_out_still_show_how_numbers_are_written(last_row: str, spend: float) -> None:
    data = _long_semicolon_csv(last_row)
    document = source_document("ads.csv", data)
    assert document.cut
    cut = parse_performance_csv(document.content, document.notation)
    assert cut[0].spend == parse_performance_csv(data.decode())[0].spend == spend


def test_a_long_file_that_mixes_two_notations_is_refused_as_a_short_one_is() -> None:
    document = source_document("ads.csv", _long_semicolon_csv("A;9;5;5;12.50\nB;9;5;5;12,50\n"))
    with pytest.raises(ValueError, match="two ways"):
        parse_performance_csv(document.content, document.notation)


def test_the_notation_goes_along_when_the_first_row_alone_is_too_long() -> None:
    text = (
        "channel;impressions;clicks;conversions;spend;notes\n"
        f"A;900;50;5;1.234;{'word ' * 5000}\nB;900;50;5;12.50;short\n"
    )
    document = source_document("ads.csv", text.encode())
    assert document.cut.endswith("characters")
    (row,) = parse_performance_csv(document.content, document.notation)
    assert row.spend == parse_performance_csv(text)[0].spend == 1.234


def test_a_file_used_completely_needs_no_numbers_from_elsewhere() -> None:
    assert source_document("ads.csv", _long_csv(400).encode()).notation == ()
    # One example of each way to write numbers is enough, however long the file is.
    assert len(source_document("ads.csv", _long_csv(5000).encode()).notation) == 2


def test_the_examples_stay_small_whoever_sends_them() -> None:
    # A caller of the API can fill the field too, and a run stores its sources.
    with pytest.raises(ValidationError, match="at most 400"):
        SourceDocument(name="a.csv", content="x", notation=((0, "1.5"),) * 401)
    header = ",".join(f"c{n}" for n in range(1000))
    wide = "\n".join([header, *[",".join(["1.5"] * 1000)] * 10])
    assert len(source_document("wide.csv", wide.encode()).notation) == 400


def test_the_analyst_reads_a_cut_file_with_the_notation_of_the_whole_file() -> None:
    document = source_document("ads.csv", _long_semicolon_csv("Last;900;50;5;12.50\n"))
    sources = artifact(SOURCES_KIND, SourceBundle(documents=(document,)))
    ctx, _ = run_context()
    output = PerformanceAnalystAgent().run({"sources": sources}, ctx)
    assert output.artifact.as_model(PerformanceReport).rows[0].spend == 1.234


def test_a_step_says_when_it_reads_only_the_start_of_the_sources() -> None:
    ctx, _ = run_context()
    long, short = (sources_of(("post.md", "word " * n)) for n in (3_000, 10))
    brief = artifact(BRIEF_KIND, BRIEF)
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
    assert "ads.csv is too long: the run gets only the first" in captured.err
    json.loads(captured.out)


def test_the_command_line_shows_what_a_step_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    monkeypatch.setattr(cli_runs, "build_engine", lambda settings: simulated_engine())
    (tmp_path / "post.md").write_text("word " * 3_000, encoding="utf-8")
    (tmp_path / "brief.json").write_text(EXAMPLE_BRIEF.model_dump_json(), encoding="utf-8")
    argv = ["execute", "content-repurpose", "--brief", str(tmp_path / "brief.json")]
    cli.main([*argv, "--sources", str(tmp_path / "post.md")])
    shown = " ".join(capsys.readouterr().out.split())
    assert "read the first 6,000 of 15,009 characters of your sources" in shown


# --------------------------------------------------------------------------- #
# Encodings
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_every_usual_encoding_keeps_header_and_umlauts(encoding: str) -> None:
    text = "channel,impressions,clicks,conversions,spend\nT\u00fcrkei-K\u00f6ln,1000,10,1,5\n"
    (row,) = parse_performance_csv(source_document("ads.csv", text.encode(encoding)).content)
    assert row.name == "T\u00fcrkei-K\u00f6ln"


def test_a_brief_saved_with_a_byte_order_mark_loads(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    path.write_text(EXAMPLE_BRIEF.model_dump_json(), encoding="utf-8-sig")
    assert load_briefs(path) == [EXAMPLE_BRIEF]


UMLAUT_BRIEF = EXAMPLE_BRIEF.model_copy(update={"product_name": "M\u00fcller Flasche"})
UMLAUT_BRAND = BrandProfile(name="M\u00fcller", voice="Klar und freundlich")
#: As editors, Excel and a redirected Windows command line save text.
FILE_ENCODINGS = ["utf-8", "utf-8-sig", "utf-16", "cp1252"]


@pytest.mark.parametrize("encoding", FILE_ENCODINGS)
def test_json_files_load_in_every_usual_encoding(tmp_path: Path, encoding: str) -> None:
    def saved(name: str, text: str) -> Path:
        path = tmp_path / name
        path.write_text(text, encoding=encoding)
        return path

    brief = saved("brief.json", UMLAUT_BRIEF.model_dump_json(indent=2))
    assert load_briefs(brief) == [UMLAUT_BRIEF]
    brand = saved("brand.json", UMLAUT_BRAND.model_dump_json(indent=2))
    assert load_brand(str(brand), Settings(_env_file=None)) == UMLAUT_BRAND  # type: ignore[call-arg]
    definition = get_template("ad-pack").model_copy(
        update={"name": "Anzeigen f\u00fcr M\u00fcller"}
    )
    workflow = saved("workflow.json", definition.model_dump_json(indent=2))
    assert load_definition(workflow) == definition
    case = {"id": "one", "brief": UMLAUT_BRIEF.model_dump(mode="json")}
    dataset = saved("cases.json", json.dumps([case], ensure_ascii=False))
    assert load_dataset(dataset)[1][0].brief == UMLAUT_BRIEF


def test_utf_16_in_the_other_byte_order_loads_too(tmp_path: Path) -> None:
    path = tmp_path / "brief.json"
    path.write_bytes(codecs.BOM_UTF16_BE + UMLAUT_BRIEF.model_dump_json().encode("utf-16-be"))
    assert load_briefs(path) == [UMLAUT_BRIEF]


#: A letter that is in no encoding a JSON file may have, inside a value.
UNREADABLE = {
    "windows": lambda text: text.encode().replace(b"QQ", b"A\x81B"),
    "utf-16": lambda text: (
        codecs.BOM_UTF16_LE
        + text.replace("QQ", "A\ud800B").encode("utf-16-le", errors="surrogatepass")
    ),
}


_QQ_BRIEF = EXAMPLE_BRIEF.model_copy(update={"product_name": "QQ"})
#: Every JSON file a user gives, with "QQ" in a value, and what reads it.
JSON_FILES: dict[str, tuple[str, Callable[[Path], object]]] = {
    "brief.json": (_QQ_BRIEF.model_dump_json(), load_briefs),
    "brand.json": (
        BrandProfile(name="Clear", voice="calm", banned_terms=["QQ"]).model_dump_json(),
        lambda path: load_brand(str(path), Settings(_env_file=None)),  # type: ignore[call-arg]
    ),
    "workflow.json": (
        get_template("ad-pack").model_copy(update={"name": "QQ"}).model_dump_json(),
        load_definition,
    ),
    "cases.json": (
        json.dumps([{"id": "one", "brief": _QQ_BRIEF.model_dump(mode="json")}]),
        load_dataset,
    ),
    "facts.json": ('{"claim": "QQ"}', load_source_file),
}


@pytest.mark.parametrize("damage", list(UNREADABLE))
@pytest.mark.parametrize("name", list(JSON_FILES))
def test_json_with_an_unreadable_letter_is_refused_not_changed(
    tmp_path: Path, name: str, damage: str
) -> None:
    text, load = JSON_FILES[name]
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    load(path)  # nothing else is wrong with it
    path.write_bytes(UNREADABLE[damage](text))
    kind = WorkflowValidationError if load is load_definition else ConfigurationError
    with pytest.raises(kind, match=rf"{name} cannot be read as text"):
        load(path)


@pytest.mark.parametrize("damage", list(UNREADABLE))
def test_other_sources_keep_the_rest_of_such_a_text(damage: str) -> None:
    notes = source_document("notes.txt", UNREADABLE[damage]("Costs QQ in May"))
    assert notes.content == "Costs A\ufffdB in May"
    table = source_document("ads.csv", UNREADABLE[damage]("Channel,Clicks\nQQ,10\n"))
    assert table.content == "Channel,Clicks\nA\ufffdB,10"


def test_a_brand_exported_on_a_windows_command_line_can_be_saved_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    (tmp_path / "brand.json").write_text(UMLAUT_BRAND.model_dump_json(), encoding="utf-8")
    assert cli.main(["memory", "brand", "save", str(tmp_path / "brand.json"), "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["memory", "brand", "show", UMLAUT_BRAND.name, "--json"]) == 0
    export = tmp_path / "export.json"
    export.write_bytes(capsys.readouterr().out.encode("cp1252"))  # what "> export.json" writes
    assert cli.main(["memory", "brand", "save", str(export), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == UMLAUT_BRAND.name


@pytest.mark.parametrize(
    "command",
    [
        ["plan", "--rules", "--brief"],
        ["memory", "brand", "save"],
        ["workflows", "validate"],
        ["bench", "ad-pack", "--offline", "--dataset"],
    ],
    ids=lambda command: " ".join(command[:2]),
)
@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not JSON",
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x81\x8d",
        codecs.BOM_UTF16_LE + b"{\x00}",  # ends in the middle of a character
        codecs.BOM_UTF16_LE + b"\x00\xd8{\x00",  # half of a surrogate pair
        "{}".encode("utf-32"),
        b"[" * 100_000,
        b"1" * 5_000,
    ],
    ids=["empty", "text", "image", "utf-16 cut", "utf-16 broken", "utf-32", "nested", "number"],
)
def test_a_file_that_is_not_json_is_a_message_not_a_traceback(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: list[str],
    data: bytes,
) -> None:
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    path = tmp_path / "odd-file.json"
    path.write_bytes(data)
    assert cli.main([*command, str(path)]) == 2
    captured = capsys.readouterr()
    assert "Configuration error:" in captured.out and "Traceback" not in captured.err
    assert "odd-file" in "".join(captured.out.split())  # long lines are wrapped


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


def test_a_source_that_is_not_used_is_not_called_cut() -> None:
    files = [(f"n{i}.txt", b"text") for i in range(MAX_SOURCES)]
    _, messages = user_sources("", [*files, ("long.txt", b"x" * 25_000)])
    assert messages == [f"A run takes {MAX_SOURCES} sources. Not used: long.txt."]


@pytest.mark.parametrize("data", [b"[" * 100_000 + b"]" * 100_000, b"1" * 5_000])
def test_json_that_python_refuses_is_a_message_not_a_crash(data: bytes) -> None:
    with pytest.raises(ConfigurationError, match="not valid JSON"):
        source_document("data.json", data)
    with pytest.raises(CampaignForgeError, match="Not valid JSON"):
        parse_brief_json(data)
    with pytest.raises(CampaignForgeError, match="Not valid JSON"):
        parse_brand_json(data)


def test_unsupported_types_are_still_refused() -> None:
    with pytest.raises(ConfigurationError, match="unsupported"):
        source_document("a.pdf", b"%PDF")
