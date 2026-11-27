from agent.score import LENS_WEIGHT, lens_of, score
from agent.stack import fingerprints, legacy_markers, modern_markers, visible_text
from app import SHEET_COLUMNS, read_rows, sheet_row, write_sheet
from models import AxisScore, LensVerdict, Reason, Run, Signal, Source, Verdict


def make_signal(identifier: str, **fields) -> Signal:
    base = {"statement": identifier, "axis": "real", "direction": 1, "tier": "T2", "weight": 3, "status": "confirmed"}
    return Signal(id=identifier, **{**base, **fields})


def test_fingerprints_read_versions_from_scripts_generator_and_headers():
    html = (
        '<meta name="generator" content="WordPress 5.2.1">'
        '<script src="/js/jquery-1.8.3.min.js"></script>'
        '<link href="https://cdn.example/bootstrap/3.3.7/css/bootstrap.min.css">'
    )
    found = {(item.name, item.version, item.where) for item in fingerprints(html, {"x-powered-by": "PHP/5.6.40"})}
    assert ("jQuery", "1.8.3", "library") in found
    assert ("Bootstrap", "3.3.7", "library") in found
    assert ("WordPress", "5.2.1", "generator") in found
    assert ("PHP", "5.6.40", "server") in found


def test_legacy_and_modern_markup_are_told_apart():
    legacy = '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Frameset//EN"><frameset rows="80,*"><frame src="top.htm">'
    names = [name for name, _, _ in legacy_markers(legacy)]
    assert "HTML frames" in names and "an HTML 4 or XHTML 1 doctype" in names
    assert modern_markers(legacy) == []
    modern = '<script id="__NEXT_DATA__" type="application/json">{}</script><script src="/_next/static/app.js"></script>'
    assert legacy_markers(modern) == []
    assert [name for name, _ in modern_markers(modern)] == ["Next.js"]
    assert visible_text("<div><script>var a=1</script><p>Hello   world</p></div>") == "Hello world"


def test_lens_falls_back_to_risk_kind_then_axis():
    assert lens_of(make_signal("S1", lens="technology")) == "technology"
    assert lens_of(make_signal("S2", axis="trust", risk="layoffs")) == "business"
    assert lens_of(make_signal("S3", axis="trust", risk="breach")) == "security"
    assert lens_of(make_signal("S4", axis="alive")) == "product"


def test_business_strength_alone_cannot_earn_a_buy():
    assert LENS_WEIGHT["business"] == min(LENS_WEIGHT.values())
    funded = [make_signal(f"B{index}", axis="trust", lens="business") for index in range(6)]
    assert score(funded).decision == "buy_with_care"
    working = funded + [
        make_signal("P1", lens="product"),
        make_signal("P2", lens="product"),
        make_signal("R1", lens="reputation", tier="T3"),
        make_signal("X1", axis="trust", lens="security"),
        make_signal("T1", axis="alive", lens="technology"),
    ]
    rubric = score(working)
    assert rubric.decision == "buy"
    assert set(rubric.lenses) == set(LENS_WEIGHT)


def test_sheet_tags_flags_with_lenses_and_adds_lens_columns(tmp_path):
    axis = AxisScore(score=0.5, line="line")
    reasons = [
        Reason(
            signal_id="S1",
            text="Development stops after 2026.",
            direction=-1,
            axis="alive",
            tier="T0",
            lens="product",
            flag="red",
            sources=[Source(url="https://vendor.example/eol", quote="last year")],
        )
    ]
    lenses = [
        LensVerdict(lens="technology", flag="red", score=20, line="Will not run on ARM.", action="Plan an exit."),
    ]
    finished = Verdict(
        url="https://vendor.example/",
        company="Vendor",
        label="HOLLOW",
        confidence=0.8,
        real=axis,
        alive=axis,
        trust=axis,
        summary="summary",
        reasons=reasons,
        lenses=lenses,
    )
    row = sheet_row("7", Run(id="r1", url="https://vendor.example/", verdict=finished))
    assert row["red_flags"] == "[Product and features] Development stops after 2026. (https://vendor.example/eol)"
    assert row["technology"] == "Red (20/100): Will not run on ARM.\nAction: Plan an exit."
    assert row["security"] == ""
    assert SHEET_COLUMNS[:9] == [
        "id",
        "url",
        "product",
        "vendor",
        "overall",
        "green_flags",
        "yellow_flags",
        "red_flags",
        "reasoning",
    ]
    path = tmp_path / "verdicts.xlsx"
    write_sheet(path, [row])
    assert read_rows(path)[0]["technology"].startswith("Red (20/100)")
