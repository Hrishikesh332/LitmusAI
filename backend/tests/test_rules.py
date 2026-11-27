from agent.context import quote_found, registrable_domain
from agent.evidence import needs_rejudge
from agent.factbook import question_for
from agent.facts import age_weight, latest_date
from agent.judge import guard, settled_flag
from agent.look import normalized, regions
from agent.read import classify
from agent.recipes import Task
from agent.score import decision_for, points, reconcile, score
from agent.verify import check_state, same_record
from app import case_id, normalize_url, read_rows, sheet_row, write_sheet
from models import AxisScore, Highlight, Page, Reason, Run, Signal, Source, Verdict
from report import marker, readable
from services.browser import quote_snippets
from services.wayback import playable


def signal(
    identifier: str, axis: str = "real", direction: int = 1, tier: str = "T2", weight: int = 2, status: str = "confirmed", **extra
) -> Signal:
    return Signal(
        id=identifier,
        statement=f"statement {identifier}",
        axis=axis,
        direction=direction,
        tier=tier,
        weight=weight,
        status=status,
        **extra,
    )


def verdict(reasons: list[str]) -> Verdict:
    axis = AxisScore(score=0.5, line="line")
    return Verdict(
        url="https://vendor.com/",
        company="Vendor",
        label="CAUTION",
        confidence=0.5,
        real=axis,
        alive=axis,
        trust=axis,
        summary="summary",
        reasons=[Reason(signal_id=identifier, text="text", direction=1, axis="real", tier="T2") for identifier in reasons],
    )


def test_quote_found_exact_markdown_and_fuzzy():
    source = "Personio SE & Co. KG is registered at the **District Court of Munich** HRA 115934."
    assert quote_found("District Court of Munich HRA 115934", source)
    assert quote_found("registered at the District Court of Munich", source)
    assert not quote_found("registered in Berlin since 1999", source)
    assert not quote_found("", source)


def test_registrable_domain_handles_multi_part_suffixes():
    assert registrable_domain("https://www.vendor.co.uk/pricing") == "vendor.co.uk"
    assert registrable_domain("https://app.vendor.com") == "vendor.com"


def test_normalize_url():
    assert normalize_url("vendor.com") == "https://vendor.com/"
    assert normalize_url("  https://Vendor.com/pricing ") == "https://vendor.com/pricing"
    assert normalize_url("") is None
    assert normalize_url("not a url") is None


def test_classify_prefers_section_roots():
    sections = classify(
        [
            "https://vendor.com/impressum",
            "https://vendor.com/customers/acme-case-study",
            "https://vendor.com/customers",
            "https://docs.vendor.com/getting-started",
            "https://vendor.com/blog/post-1",
        ]
    )
    assert sections["legal"][0] == "https://vendor.com/impressum"
    assert sections["customers"][0] == "https://vendor.com/customers"
    assert "docs" in sections and "blog" in sections


def test_same_record_collapses_encoding_and_tld_variants():
    urls = [
        "https://www.northdata.com/Personio%20SE%20&%20Co%C2%B7%20KG,%20M%C3%BCnchen/HRA%20115934",
        "https://www.northdata.com/Personio+SE+&+Co·+KG,+München/HRA+115934",
        "https://www.northdata.de/Personio%20SE%20&%20Co%C2%B7%20KG,%20M%C3%BCnchen/HRA%20115934",
    ]
    assert len({same_record(url) for url in urls}) == 1


def test_check_state_for_risk_and_claims():
    risk = Task(key="risk", question="q", axis="trust", priority=1, ladder=[], risk=True)
    claim = Task(key="customer:acme", question="q", axis="real", priority=1, ladder=[])
    assert check_state(risk, []) == "clear"
    assert check_state(risk, [signal("S1", "trust", -1)]) == "flagged"
    assert check_state(claim, [signal("S2", status="contradicted", direction=-1)]) == "contradicted"
    assert check_state(claim, [signal("S3")]) == "confirmed"
    assert check_state(claim, []) == "unverified"


def test_points_weigh_provenance():
    assert points(signal("S1", tier="T0", weight=2)) == 1.0
    assert points(signal("S2", tier="T3", weight=2)) == 4.0
    assert points(signal("S3", tier="T2", weight=2, status="contradicted", direction=-1)) == -4.5
    assert points(signal("S4", tier="T0", weight=2, status="unverified", direction=-1)) == -1.0


def test_decision_thresholds():
    assert decision_for(70) == "buy"
    assert decision_for(69) == "buy_with_care"
    assert decision_for(45) == "buy_with_care"
    assert decision_for(44) == "dont_buy"


def test_strong_independent_evidence_scores_buy():
    signals = [signal(f"S{n}", axis, 1, "T2", 3) for n, axis in enumerate(["real", "real", "alive", "alive", "trust", "trust"])]
    assert score(signals).decision == "buy"


def test_collapse_caps_score():
    signals = [
        signal("S1", "real", 1, "T2", 3),
        signal("S2", "alive", -1, "T3", 3),
        signal("S3", "alive", -1, "T3", 3),
        signal("S4", "alive", -1, "T2", 3),
        signal("S5", "trust", -1, "T2", 3, risk="insolvency"),
    ]
    result = score(signals)
    assert result.overall <= 30
    assert result.decision == "dont_buy"
    assert any("discontinued" in cap for cap in result.caps)


def test_vendor_own_contradiction_does_not_cap():
    strong = [signal(f"S{n}", axis, 1, "T2", 3) for n, axis in enumerate(["real", "real", "alive", "alive", "trust", "trust"])]
    own = signal("S9", "real", -1, "T0", 2, "contradicted")
    independent = signal("S10", "real", -1, "T3", 2, "contradicted")
    assert not score(strong + [own]).caps
    assert any("contradicted" in cap for cap in score(strong + [independent]).caps)


def test_layoffs_are_not_a_deal_breaker_but_breaches_are():
    strong = [signal(f"S{n}", axis, 1, "T2", 3) for n, axis in enumerate(["real", "real", "alive", "alive", "trust", "trust"])]
    layoffs = signal("S7", "trust", -1, "T2", 3, risk="layoffs")
    breach = signal("S8", "trust", -1, "T2", 3, risk="breach")
    assert not any("serious risk" in cap for cap in score(strong + [layoffs]).caps)
    assert any("serious risk" in cap for cap in score(strong + [breach]).caps)


def test_reconcile_only_moves_two_level_disagreements():
    low = score([signal("S1", "alive", -1, "T3", 3), signal("S2", "alive", -1, "T3", 3), signal("S3", "real", -1, "T3", 3)])
    assert low.decision == "dont_buy"
    assert reconcile("SOLID", low) == "CAUTION"
    assert reconcile("CAUTION", low) == "CAUTION"
    assert reconcile("HOLLOW", low) == "HOLLOW"


def test_guardrails():
    assert guard("SOLID", [signal("S1", tier="T0", status="observed")]) == "CAUTION"
    positives = [signal(f"S{n}", "real", 1, "T2", 2) for n in range(3)]
    assert guard("HOLLOW", positives) == "CAUTION"
    assert guard("HOLLOW", [signal("S1", "trust", -1, "T2", 3)]) == "CAUTION"
    assert guard("HOLLOW", [signal("S1", "real", -1, "T2", 3, "contradicted")]) == "HOLLOW"
    regulator = signal("S9", "trust", -1, "T3", 3, risk="legal")
    assert guard("HOLLOW", [*positives, regulator]) == "HOLLOW"
    assert guard("HOLLOW", [*positives, signal("S9", "trust", -1, "T3", 3, risk="breach")]) == "CAUTION"
    assert guard("HOLLOW", [*positives, signal("S9", "trust", -1, "T3", 2, risk="legal")]) == "CAUTION"


def test_flags_follow_direction():
    assert Reason(signal_id="S1", text="t", direction=1, axis="real", tier="T2").flag == "green"
    assert Reason(signal_id="S1", text="t", direction=-1, axis="real", tier="T2").flag == "yellow"
    assert settled_flag("red", 1) == "green"
    assert settled_flag("green", -1) == "yellow"
    assert settled_flag("red", -1) == "red"
    assert settled_flag("yellow", -1) == "yellow"


def test_sheet_matches_the_reviewers_layout(tmp_path):
    source = Source(url="https://regulator.example/order", quote="order")
    reasons = [
        Reason(signal_id="S1", text="Fined by a regulator.", direction=-1, axis="trust", tier="T3", flag="red", sources=[source]),
        Reason(signal_id="S2", text="Weekly releases.", direction=1, axis="alive", tier="T2", flag="green"),
    ]
    finished = verdict([]).model_copy(
        update={
            "label": "HOLLOW",
            "product": "Widget",
            "vendor": "Vendor Inc. (owned by Parent)",
            "reasoning": "Why.",
            "reasons": reasons,
        }
    )
    row = sheet_row("7", Run(id="r1", url="https://vendor.com/", verdict=finished))
    assert row["overall"] == "Red"
    assert row["red_flags"] == "Fined by a regulator. (https://regulator.example/order)"
    assert row["yellow_flags"] == "None identified."
    assert row["green_flags"] == "Weekly releases."
    assert row["reasoning"] == "summary Why."
    failed = sheet_row("8", Run(id="r2", url="https://down.example/", error="Site down"))
    assert failed["overall"] == "Yellow"
    assert failed["reasoning"].startswith("Provisional:") and "Site down" in failed["reasoning"]
    path = tmp_path / "verdicts.xlsx"
    write_sheet(path, [row, failed])
    rows = read_rows(path)
    assert [case_id(item["id"], 0) for item in rows] == ["7", "8"]
    assert rows[0]["overall"] == "Red" and rows[0]["vendor"] == "Vendor Inc. (owned by Parent)"
    assert (tmp_path / "verdicts.csv").read_text().startswith("id,url,product,vendor,overall,green_flags")
    assert case_id(3.0, 1) == "3" and case_id(None, 5) == "5"


def test_needs_rejudge_when_a_leading_reason_fails():
    original = verdict(["S1", "S2", "S3", "S4"])
    proven = verdict(["S2", "S3", "S4"])
    assert needs_rejudge(original, ["S1"], proven)
    assert not needs_rejudge(original, ["S4"], verdict(["S1", "S2", "S3"]))
    assert not needs_rejudge(original, [], original)


def test_regions_and_normalized_boxes():
    assert list(regions(Page(url="x", final_url="x", height=1800))) == ["top"]
    assert list(regions(Page(url="x", final_url="x", height=9000))) == ["top", "middle", "footer"]
    page = Page(url="x", final_url="x", width=1000, height=2000)
    assert normalized([100, 200, 300, 400], page) == [100.0, 100.0, 400.0, 300.0]
    assert normalized(None, page) == [0, 0, 0, 0]


def test_fact_helpers():
    assert age_weight(0.5) == (-1, 3)
    assert age_weight(12) == (1, 3)
    found = latest_date("Released 3 March 2024. Updated 2025-11-02. Old: 01.01.2019")
    assert found and found[0].isoformat() == "2025-11-02"
    assert question_for("Have I Been Pwned: Example") == "Any known data breaches?"
    assert question_for("Certificate history") == "How long have its certificates been issued?"


def test_quote_snippets_strip_markdown():
    snippets = quote_snippets("We've added Plausible to the [Basecamp](https://basecamp.com) sign-up pages")
    assert snippets[0].startswith("We've added Plausible to the Basecamp")
    assert all("](" not in snippet for snippet in snippets)


def test_report_marking_and_readable_quotes():
    mark = marker([Highlight(phrase="don't buy", tone="danger"), Highlight(phrase="liquidation", tone="danger")])
    html = str(mark("Don't buy: the company is in liquidation. <script>"))
    assert '<span class="tag danger">Don&#39;t buy</span>' in html
    assert '<span class="tag danger">liquidation</span>' in html
    assert "&lt;script&gt;" in html
    assert readable("22 Jan 2026 | **Order of court** to [wind up](https://x)") == "22 Jan 2026 Order of court to wind up"


def test_playable_archive_urls():
    assert (
        playable("http://web.archive.org/web/20250623015457/https://www.builder.ai/")
        == "https://web.archive.org/web/20250623015457if_/https://www.builder.ai/"
    )
    assert playable("https://example.com/") == "https://example.com/"
