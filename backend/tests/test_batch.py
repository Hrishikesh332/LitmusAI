import itertools
import json
from types import SimpleNamespace

import pytest

import app as batch
from agent.audit import apply_fixes, evidence, figures, ground_figures, known_figures, sentences
from agent.judge import guard, provisional
from agent.read import build_corpus
from agent.score import score
from agent.verify import stated
from config import settings
from models import Check, Claim, CompanyProfile, Document, Page, Run, Signal, Source
from runs import Budget, Tally
from services.claude import ClaudeService, ModelUnavailable, NotSignedIn, OutOfTime, failure


def positive(identifier: str) -> Signal:
    return Signal(
        id=identifier,
        statement=f"statement {identifier}",
        axis="real",
        direction=1,
        tier="T3",
        weight=3,
        status="confirmed",
        sources=[Source(url=f"https://press.example/{identifier}", quote="quote")],
    )


def lifecycle_signals(ending: bool) -> list[Signal]:
    counter = itertools.count(1)
    context = SimpleNamespace(next_id=lambda prefix: f"{prefix}{next(counter)}")
    claim = Claim(
        id="C1",
        type="lifecycle",
        text="Development ends after 2026" if ending else "Legacy page, see the successor",
        quote="quote",
        source_url="https://vendor.example/",
        concern=True,
        ending=ending,
    )
    return stated(context, [claim])


def test_announced_end_of_life_stays_red_but_a_legacy_page_does_not():
    loved = [positive(f"P{index}") for index in range(4)]
    ended = loved + lifecycle_signals(ending=True)
    legacy = loved + lifecycle_signals(ending=False)
    assert guard("HOLLOW", ended) == "HOLLOW"
    assert guard("HOLLOW", legacy) == "CAUTION"
    assert score(ended).overall <= 40
    assert not any("end has been announced" in cap for cap in score(legacy).caps)


def test_evidence_steps_leave_time_for_the_verdict():
    budget = Budget(limit=600, reserve=180)
    assert 400 < budget.left("verify") <= 420
    assert 580 < budget.left("judge") <= 600


def test_no_model_call_starts_after_the_deadline():
    claude = ClaudeService(Tally(), Budget(limit=0, reserve=0))
    with pytest.raises(OutOfTime):
        claude.run("judge", CompanyProfile, None, "never sent")
    assert issubclass(OutOfTime, ModelUnavailable)


def test_limits_degrade_but_a_missing_sign_in_fails_loudly():
    assert isinstance(failure("You've hit your 5-hour limit"), ModelUnavailable)
    assert isinstance(failure("Invalid API key. Please run /login"), NotSignedIn)
    rejected = failure("Invalid API key · Fix external API key")
    assert isinstance(rejected, NotSignedIn)
    assert "ANTHROPIC_API_KEY" in str(rejected)


def test_rubric_fallback_is_marked_provisional():
    signals = [positive("P1")] + lifecycle_signals(ending=True)
    verdict = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), signals, "limit")
    assert verdict.provisional and verdict.summary.startswith("Provisional:")
    assert len(verdict.lenses) == 5 and verdict.reasons
    assert {reason.flag for reason in verdict.reasons} == {"green", "red"}
    empty = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), [], "limit")
    assert empty.label == "CAUTION" and empty.reasons == []


def test_outputs_are_saved_early_and_only_final_runs_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(type(settings), "runs_dir", property(lambda _: tmp_path / "runs"))
    signals = [positive("P1")]
    fallback = provisional("https://b.example/", CompanyProfile(name="B"), signals, "limit")
    done = fallback.model_copy(update={"provisional": False})
    runs = [
        ("1", Run(id="a", url="https://a.example/", status="done", verdict=done)),
        ("2", Run(id="b", url="https://b.example/", status="done", verdict=fallback)),
        ("3", Run(id="c", url="https://c.example/")),
    ]
    for _, run in runs[:2]:
        folder = tmp_path / "runs" / run.id
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(run.model_dump_json())
    out = tmp_path / "verdicts.json"
    batch.write_outputs(out, runs)
    assert [item["id"] for item in json.loads(out.read_text())] == ["1", "2", "3"]
    pending = batch.read_rows(out.with_suffix(".xlsx"))[2]
    assert pending["overall"] == "Yellow" and "still being checked" in pending["reasoning"]
    assert out.with_suffix(".csv").exists() and not list(tmp_path.glob(".*.tmp"))
    assert list(batch.finished_runs(out)) == [("1", "https://a.example/")]


def test_rendered_page_is_read_even_when_the_extract_of_the_same_url_is_thin():
    url = "https://vendor.example/"
    page = Page(url=url, final_url=url, text="Development ends after 2026.")
    corpus = build_corpus(page, [Document(url=url, text="Imprint only.")])
    assert "Development ends after 2026." in corpus and "Imprint only." in corpus


def finished(identifier: str, label: str, signals: list[Signal]) -> Run:
    verdict = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), signals, "x")
    verdict = verdict.model_copy(update={"label": label, "provisional": False})
    return Run(id=identifier, url="https://vendor.example/", status="done", verdict=verdict)


def test_three_runs_pass_only_when_most_agree():
    same, other = [positive("P1")], [positive("P2")]
    result = batch.consistency([finished("a", "HOLLOW", same), finished("b", "HOLLOW", same), finished("c", "CAUTION", other)])
    assert result["passed"] and result["label"] == "Red" and result["label_count"] == 2
    assert result["stable"] == ["green | product | https://press.example/P1"]
    assert result["unstable"] == ["green | product | https://press.example/P2"]
    split = batch.consistency([finished("a", "HOLLOW", same), finished("b", "SOLID", same), finished("c", "CAUTION", same)])
    assert not split["passed"]


def test_fact_check_rewrites_or_drops_unsupported_sentences():
    verdict = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), [positive("P1"), positive("P2")], "x")
    fixed = apply_fixes(verdict, {"reason:P1": "", "reason:P2": "Only this is shown.", "lens:product": "", "summary": "New."})
    assert [reason.text for reason in fixed.reasons] == ["Only this is shown."]
    assert fixed.summary == "New." and fixed.lenses[0].line.startswith("Not enough checked evidence")
    assert "reason:P1" not in sentences(fixed)


def test_a_figure_missing_from_the_source_is_never_kept_in_a_reason():
    assert figures("808,930,998 users since 2015, 5 stars") == {"808930998", "2015"}
    signals = [positive("P1")]
    verdict = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), signals, "x")
    invented = verdict.model_copy(update={"reasons": [verdict.reasons[0].model_copy(update={"text": "Used by 4,000 firms."})]})
    context = SimpleNamespace(store=SimpleNamespace(get=lambda url: ""))
    grounded, notes = ground_figures(context, invented, signals)
    assert grounded.reasons[0].text == "statement P1"
    assert any("4000" in note for note in notes)


def test_fact_check_knows_what_was_searched_and_allows_the_following_year():
    assert "2027" in known_figures("Development ends after 2026.") and "4000" not in known_figures("Since 2026.")
    searched = Check(id="verify:reviews", step="verify", title="Do real users review it?", state="unverified")
    skipped = Check(id="verify:team", step="verify", title="Who runs it?", state="done")
    context = SimpleNamespace(
        handle=SimpleNamespace(run=SimpleNamespace(checks=[searched, skipped])),
        store=SimpleNamespace(get=lambda url: ""),
    )
    verdict = provisional("https://vendor.example/", CompanyProfile(name="Vendor"), [positive("P1")], "x")
    block = evidence(context, verdict, [positive("P1")])
    assert "searched, nothing found | Do real users review it?" in block and "Who runs it?" not in block
