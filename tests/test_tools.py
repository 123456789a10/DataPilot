"""Regression tests for the imported-table and statistics contracts."""

from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from services.files import excel_sheets, load_table
from services.prepare import PrepOptions, apply_filters, prepare
from tools.analysis import Analysis, Selection, suggest
from tools.qa import answer as qa_answer


SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_sales.csv"


@pytest.fixture
def frame():
    return load_table(SAMPLE.name, SAMPLE.read_bytes())


def test_sales_sample_has_expected_quality_and_aggregations(frame):
    selection = suggest(frame)
    analyzer = Analysis(frame, selection, top_k=5)
    _, quality, _ = analyzer.quality()
    assert (quality["rows"], quality["cols"], quality["score"]) == (731, 7, 99.7)
    assert (quality["missing"], quality["duplicate"]) == (10, 3)
    _, _, trend = analyzer.trend()
    assert trend["peak_month"] == "2026-06"
    assert trend["peak_total"] == pytest.approx(800_005.48)
    _, ranked, public = analyzer.groups()
    assert ranked["points"][0] == {"x": "华东", "y": pytest.approx(1_058_994.47)}
    assert "华东" not in str(public)
    _, anomaly, _ = analyzer.distribution()
    assert {"数据行": 227, "数值": 48100} in anomaly["examples"]


def test_gb18030_csv_and_selected_xlsx_sheet():
    chinese = "区域,金额\n华东,20\n".encode("gb18030")
    assert load_table("test.CSV", chinese).iloc[0].tolist() == ["华东", 20]
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame({"a": [1]}).to_excel(writer, index=False, sheet_name="原始")
        pd.DataFrame({"b": [2]}).to_excel(writer, index=False, sheet_name="汇总")
    workbook = buffer.getvalue()
    assert excel_sheets(workbook) == ["原始", "汇总"]
    assert load_table("test.xlsx", workbook, "汇总").iloc[0].to_dict() == {"b": 2}


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        ("test.csv", b"", "10 MB"),
        ("test.csv", b"a,b\n,\n", "数据为空"),
        ("test.csv", (".".join(["a"] * 101) + "\n1").encode(), "列名"),
        ("test.xlsx", b"invalid workbook", "无法解析"),
        ("test.txt", b"a,b\n1,2", "CSV 或 XLSX"),
        ("test.csv", b"a\n" + b"1\n" * 50001, "50,000"),
    ],
    ids=[
        "empty-file",
        "all-empty",
        "long-column-name",
        "broken-xlsx",
        "wrong-format",
        "too-many-rows",
    ],
)
def test_bad_uploads_are_actionable(name, data, reason):
    with pytest.raises(ValueError, match=reason):
        load_table(name, data)


def test_correlation_requires_variation():
    table = pd.DataFrame({"x": [1, 2, 3], "y": [5, 5, 5]})
    analyzer = Analysis(table, Selection(metric="x", secondary="y"), top_k=5)
    with pytest.raises(ValueError, match="有变化"):
        analyzer.correlation()


def test_target_selection_and_exact_correlation():
    table = pd.DataFrame({"x": [1, 2, 3], "y": [2, 4, 6], "区": ["一", "一", "二"]})
    selection = Selection(metric="x", group="区", secondary="y", goal="变量关系")
    analysis = Analysis(table, selection, top_k=5)
    assert analysis.preferred()[0] == "correlation"
    assert analysis.correlation()[2] == {"pearson_r": pytest.approx(1.0), "pairs": 3}


def test_prepare_and_scope_filters():
    raw = pd.DataFrame(
        {
            "城市": [" 甲 ", "乙", "甲"],
            "金额": [10, None, 10],
            "空列": [None, None, None],
        }
    )
    cleaned, log, stats = prepare(
        raw,
        PrepOptions(
            trim=True,
            drop_empty_columns=True,
            drop_duplicates=True,
            fill_numeric="median",
        ),
    )
    assert cleaned.shape == (2, 2)
    assert cleaned["城市"].tolist() == ["甲", "乙"]
    assert cleaned["金额"].tolist() == [10.0, 10.0]
    assert stats["after"]["duplicates"] == 0
    assert stats["after"]["missing"] == 0
    assert log

    dated = pd.DataFrame(
        {
            "城市": ["甲", "乙", "甲", "乙"],
            "日期": ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"],
            "金额": [1, 2, 3, 4],
        }
    )
    scoped, filters = apply_filters(
        dated,
        [
            {"kind": "category", "column": "城市", "values": ["甲"]},
            {"kind": "date", "column": "日期", "start": "2026-01-15", "end": "2026-03-15"},
        ],
    )
    assert scoped["金额"].tolist() == [3]
    assert len(filters) == 2
    with pytest.raises(ValueError, match="没有可分析"):
        apply_filters(dated, [{"kind": "category", "column": "城市", "values": ["丙"]}])


def test_v2_analysis_details(frame):
    selection = suggest(frame)
    analyzer = Analysis(frame, selection, top_k=5)
    _, quality, _ = analyzer.quality()
    assert any(issue["问题"] == "整行重复" for issue in quality["issues"])
    _, trend, _ = analyzer.trend()
    assert len(trend["changes"]) == len(trend["points"])
    assert trend["latest_mom"] is not None
    _, grouped, _ = analyzer.groups()
    assert grouped["detail"][0]["share"] == pytest.approx(28.21, abs=0.01)
    assert grouped["cr3"] is not None
    _, _, public = analyzer.correlation()
    assert public == {"pearson_r": pytest.approx(0.462, abs=0.001), "pairs": 728}
    _, correlation, _ = analyzer.correlation()
    assert len(correlation["matrix"]["columns"]) == 3
    assert len(correlation["matrix"]["values"]) == 3

    mean_selection = Selection(
        metric="销售额", group="区域", date="日期", goal="分组对比", aggregation="mean"
    )
    mean_analyzer = Analysis(frame, mean_selection, top_k=5)
    _, mean_groups, _ = mean_analyzer.groups()
    assert mean_groups["points"][0]["x"] == "华东"
    assert mean_groups["points"][0]["y"] == pytest.approx(5818.65, abs=0.01)


def test_follow_up_questions(frame):
    selection = suggest(frame)
    ranking = qa_answer("哪个区域销售额最高？", frame, selection)
    assert "华东" in ranking["text"]
    assert ranking["chart"]["tool"] == "groups"
    assert ranking["table"].iloc[0]["分组"] == "华东"

    compare = qa_answer("6月和5月销售额对比", frame, selection)
    assert "2026-05" in compare["text"] and "2026-06" in compare["text"]
    assert compare["chart"]["tool"] == "trend"

    missing = qa_answer("数据有哪些质量问题？", frame, selection)
    assert "缺失" in missing["text"]
    assert missing["table"].iloc[0]["字段"] in {"品类", "销售额", "订单量"}

    trend = qa_answer("按月看销售额趋势", frame, selection)
    assert "峰值" in trend["text"]
    assert len(trend["table"]) == 7

    filtered = qa_answer("华东的销售额是多少", frame, selection)
    assert "华东" in filtered["text"]
    assert "1,058,994.47" in filtered["text"]


def test_single_row_table():
    table = pd.DataFrame({"数值": [5]})
    analyzer = Analysis(table, Selection(metric="数值", goal="数据质量"), top_k=5)
    _, quality, _ = analyzer.quality()
    assert (quality["rows"], quality["cols"]) == (1, 1)

