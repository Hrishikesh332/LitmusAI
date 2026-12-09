from agent.context import quote_found, registrable_domain
from agent.evidence import needs_rejudge
from agent.factbook import question_for
from agent.facts import age_weight, latest_date
from agent.judge import agreement, banded, guard, majority, settled_flag
from agent.look import normalized, regions
from agent.read import classify
from agent.recipes import Task
from agent.score import borderline, decision_for, points, reconcile, score
from agent.verify import check_state, same_record
from app import case_id, normalize_url, read_rows, sheet_row, write_sheet
from models import AxisScore, Highlight, Link, Page, Reason, Run, Signal, Source, Verdict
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
    assert decision_for(70) == "green"
    assert decision_for(69) == "yellow"
    assert decision_for(45) == "yellow"
    assert decision_for(44) == "red"


def test_borderline_scores_sit_near_a_threshold():
    assert [overall for overall in (30, 39, 40, 50, 51, 64, 65, 75, 76, 90) if borderline(overall)] == [40, 50, 65, 75]


def test_majority_vote_falls_back_to_caution():
    assert majority(["SOLID"]) == "SOLID"
    assert majority(["SOLID", "CAUTION", "SOLID"]) == "SOLID"
    assert majority(["HOLLOW", "HOLLOW", "CAUTION"]) == "HOLLOW"
    assert majority(["SOLID", "CAUTION", "HOLLOW"]) == "CAUTION"
    assert majority(["SOLID", "HOLLOW"]) == "CAUTION"


def test_agreement_only_shows_after_a_revote():
    single = verdict([])
    assert agreement(single.model_copy(update={"votes": ["CAUTION"]})) == ""
    assert agreement(single.model_copy(update={"votes": ["CAUTION", "SOLID", "CAUTION"]})) == ", 2 of 3 judges agreed"


def test_strong_independent_evidence_scores_green():
    signals = [signal(f"S{n}", axis, 1, "T2", 3) for n, axis in enumerate(["real", "real", "alive", "alive", "trust", "trust"])]
    assert score(signals).decision == "green"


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
    assert result.decision == "red"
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
    assert low.decision == "red"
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


def test_nothing_found_never_earns_green():
    clear = signal("S1", "trust", 1, "T2", 1, coverage=True)
    assert points(clear) == 0.0
    assert guard("SOLID", [clear]) == "CAUTION"
    assert guard("SOLID", [clear, signal("S2", "real", 1, "T3", 2)]) == "SOLID"


def test_lens_scores_sit_inside_their_flag_band():
    assert banded(100, "yellow") == 69
    assert banded(2, "yellow") == 45
    assert banded(42, "green") == 70
    assert banded(88, "red") == 44
    assert banded(80, "green") == 80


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
    mark = marker([Highlight(phrase="do not rely", tone="danger"), Highlight(phrase="liquidation", tone="danger")])
    html = str(mark("Do not rely on it: the company is in liquidation. <script>"))
    assert '<span class="tag danger">Do not rely</span>' in html
    assert '<span class="tag danger">liquidation</span>' in html
    assert "&lt;script&gt;" in html
    assert readable("22 Jan 2026 | **Order of court** to [wind up](https://x)") == "22 Jan 2026 Order of court to wind up"


def test_playable_archive_urls():
    assert (
        playable("http://web.archive.org/web/20250623015457/https://www.builder.ai/")
        == "https://web.archive.org/web/20250623015457if_/https://www.builder.ai/"
    )
    assert playable("https://example.com/") == "https://example.com/"


def test_plain_rewrites_purchase_wording():
    from agent.wording import plain

    assert plain("A buyer in late 2026 would be buying a product with no updates.") == (
        "A customer in late 2026 would be adopting a product with no updates."
    )
    assert plain("Buy it, but plan your own support.") == "Rely on it, but plan your own support."
    assert plain("The case for buying is thin; buyers should ask.") == "The case for adopting is thin; customers should ask."
    assert plain("It would stop procurement.") == "It would stop vendor onboarding."
    assert plain("A private-equity buy-out in 2021 and a buyout later.") == "A private-equity buy-out in 2021 and a buyout later."


def test_plain_verdict_keeps_highlights_that_still_match():
    from agent.wording import plain_verdict

    original = verdict(["S1"]).model_copy(
        update={
            "summary": "Real product, but a buyer gets one month of updates.",
            "highlights": [
                Highlight(phrase="a buyer gets one month", tone="warning"),
                Highlight(phrase="Real product", tone="good"),
            ],
            "prosecution": "I would not tell a buyer to walk away.",
        }
    )
    cleaned = plain_verdict(original)
    assert cleaned.summary == "Real product, but a customer gets one month of updates."
    assert [item.phrase for item in cleaned.highlights] == ["a customer gets one month", "Real product"]
    assert "buyer" not in cleaned.prosecution


def compliance_ctx(domain: str = "vendor.com"):
    from types import SimpleNamespace

    return SimpleNamespace(
        domain=domain,
        owned_by_vendor=lambda url: registrable_domain(url) == domain,
    )


def test_legal_links_ignore_third_party_policies():
    from agent.comply import legal_links
    from models import Element

    page = Page(
        url="https://vendor.com/",
        final_url="https://vendor.com/",
        links=[
            "https://policies.google.com/privacy",
            "https://vendor.com/legal/terms",
            "https://app.iubenda.com/privacy-policy/42",
        ],
        elements=[
            Element(id="e1", tag="a", text="Privacy", href="https://policies.google.com/privacy", box=[0, 0, 1, 1]),
            Element(id="e2", tag="a", text="Privacy Policy", href="https://app.iubenda.com/privacy-policy/42", box=[0, 0, 1, 1]),
        ],
    )
    found = legal_links(compliance_ctx(), page, {"security": ["https://vendor.com/trust"]})
    assert found["privacy"] == "https://app.iubenda.com/privacy-policy/42"
    assert found["terms"] == "https://vendor.com/legal/terms"
    assert found["trust"] == "https://vendor.com/trust"
    assert "legal" not in found


def test_mixed_content_ignores_canonical_links():
    from agent.comply import MIXED

    html = '<link rel="canonical" href="http://vendor.com/"><img src="http://cdn.vendor.com/a.png"><script src="https://x.com/a.js"></script>'
    assert MIXED.findall(html) == ["http://cdn.vendor.com/a.png"]


def test_tracking_cookie_names():
    from agent.comply import TRACKING_COOKIE

    assert TRACKING_COOKIE.match("_ga")
    assert TRACKING_COOKIE.match("_fbp")
    assert TRACKING_COOKIE.match("hubspotutk")
    assert not TRACKING_COOKIE.match("session_id")
    assert not TRACKING_COOKIE.match("cookieconsent_status")


def test_new_checks_get_their_own_questions():
    assert question_for("TLS certificate") == "Is the TLS certificate valid and current?"
    assert question_for("Certificate history") == "How long have its certificates been issued?"
    assert question_for("Cookie consent") == "Does it ask before tracking visitors?"


def test_legal_links_follow_the_domain_the_site_redirects_to():
    from agent.comply import legal_links

    page = Page(
        url="https://www.oldname.de/",
        final_url="https://www.newname.de/software/",
        links=["https://datenschutz.newname.de/", "https://impressum.newname.de/", "https://agb.newname.de/"],
    )
    found = legal_links(compliance_ctx("oldname.de"), page, {})
    assert found == {
        "privacy": "https://datenschutz.newname.de/",
        "legal": "https://impressum.newname.de/",
        "terms": "https://agb.newname.de/",
    }


def consent_run(hosts: list[str], cookies: list[str], html: str = ""):
    import json as jsonlib
    from itertools import count
    from types import SimpleNamespace

    from agent.comply import consent_facts
    from agent.factbook import FactBook

    reported = []
    numbers = count(1)
    fetched = SimpleNamespace(ok=True, text=html)
    ctx = SimpleNamespace(
        site=SimpleNamespace(fetch=lambda url: fetched),
        store=SimpleNamespace(put=lambda url, text: None),
        next_id=lambda prefix: f"{prefix}{next(numbers)}",
        handle=SimpleNamespace(emit=lambda kind, payload: None),
        report=reported.append,
    )
    book = FactBook(ctx, "comply")
    page = Page(
        url="https://vendor.com/",
        final_url="https://vendor.com/",
        meta={"pre_consent_hosts": jsonlib.dumps(hosts), "pre_consent_cookies": jsonlib.dumps(cookies)},
    )
    consent_facts(ctx, book, page)
    return book.signals, reported


def test_consent_gap_needs_a_tracker_contacted_before_any_choice():
    signals, reported = consent_run(
        ["vendor.com", "fundingchoicesmessages.google.com", "pagead2.googlesyndication.com"], ["FCCDCF@vendor.com"]
    )
    assert signals == [] and reported[-1].state == "confirmed"

    signals, reported = consent_run(["vendor.com"], [], '<script src="https://www.googletagmanager.com/gtm.js"></script>')
    assert signals == [] and reported[-1].state == "confirmed"

    signals, _ = consent_run(["vendor.com", "connect.facebook.net"], [])
    assert [signal.statement for signal in signals] == [
        "Before any cookie choice, the homepage contacts Meta Pixel, and no cookie-consent tool or reject option was detected"
    ]

    signals, _ = consent_run(["vendor.com"], ["_ga@vendor.com", "session@vendor.com"])
    assert signals[0].statement == "The homepage sets tracking cookies (_ga) before the visitor makes any cookie choice"


def test_search_result_with_null_title_is_accepted():
    source = Source(url="https://example.com", title=None, quote=None, kind="search")
    link = Link(url="https://example.com", title=None)
    assert source.title == source.quote == link.title == ""
