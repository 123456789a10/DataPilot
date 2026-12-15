"""Run MS-Agent, evidence validation, exports, and the Streamlit entry point."""

from hashlib import sha256
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from agents.core import DataPilotAgent, _suggestions, analyze
from config.settings import Settings
from frontend.execution import execution_flow, summary_cards, trend_summary
from services.reports import make_html, make_pdf
from tools.analysis import Selection

ROOT = Path(__file__).resolve().parents[1]


def test_framework_offline_dispatch_and_report():
    frame = pd.DataFrame({"城市": ["甲", "甲", "乙"], "金额": [3, 7, 9]})
    result = analyze(frame, Selection(metric="金额", group="城市", goal="分组对比"), Settings())
    assert result["mode"] == "离线规划"
    assert [event["tool"] for event in result["trace"]] == ["quality", "groups", "distribution"]
    assert [event["ref"] for event in result["trace"]] == ["E01", "E02", "E03"]
    assert result["evidence"]["groups"]["result"]["points"][0] == {"x": "甲", "y": 10.0}
    result["meta"] = {
        "selection": {
            "goal": "分组对比",
            "metric": "金额",
            "group": "城市",
            "date": None,
            "secondary": None,
            "aggregation": "sum",
        },
        "prep": [],
        "filters": [],
        "rows": len(frame),
    }
    html = make_html("<script>文件</script>.csv", result)
    assert "<script>" not in html
    assert "E02" in html
    assert "执行摘要" in html
    assert "<svg" in html
    assert make_pdf("城市.csv", result).startswith(b"%PDF-")


def test_invalid_model_refs_and_measurements_are_rejected():
    raw = (
        '{"insights":[{"ref":"E20","action":"请核对样本范围"},'
        '{"ref":"E01","action":"增长了100元"},'
        '{"ref":"E01","action":"检查样本的覆盖时间"},'
        '{"ref":"E02","action":"核查甲导致了乙"}]}'
    )
    assert _suggestions(raw, {"quality": {"ref": "E01"}, "groups": {"ref": "E02"}}) == {
        "E01": "检查样本的覆盖时间",
    }


def test_online_failure_still_returns_trace_and_report(monkeypatch):
    original = DataPilotAgent.run

    async def fail_online(agent, *args, **kwargs):
        if agent.online:
            raise TimeoutError("simulated network timeout")
        return await original(agent, *args, **kwargs)

    monkeypatch.setattr(DataPilotAgent, "run", fail_online)
    frame = pd.DataFrame({"名称": ["一", "二"]})
    updates = []
    result = analyze(
        frame, Selection(), Settings(api_key="test-token"), online=True,
        progress=lambda mode, trace: updates.append((mode, trace)),
    )
    assert updates[:2] == [("DashScope", []), ("降级至本地规划", [])]
    assert updates[-1][1] == result["trace"]
    assert result["mode"] == "离线规划"
    assert "TimeoutError" in result["notice"]
    assert result["trace"][0]["ref"] == "E01"
    assert make_pdf("test.csv", result).startswith(b"%PDF-")


def test_streamlit_normal_entrypoint():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert any("数据预览" in block.value for block in app.markdown)
    app.radio[1].set_value("本地规划").run()
    next(button for button in app.button if button.label == "运行分析").click().run()
    assert not app.exception
    assert not app.error
    assert {"分析看板", "数据体检", "明细数据", "追问", "工具调用", "报告导出"} <= {
        tab.label for tab in app.tabs
    }
    assert len(app.get("download_button")) == 4
    assert app.session_state.active_record == 1
    record = app.session_state.archive[-1]
    assert record["figures"]["trend"].data[-1].line.dash == "dot"
    assert "仅截至 2026-07-01" in record["result"]["evidence"]["trend"]["fact"]
    # AppTest 1.45 represents expanders with a custom icon as status blocks.
    assert any(block.label == "调整分析参数" for block in [*app.expander, *app.status])
    page = "".join(block.value for block in app.markdown)
    assert "智能分析摘要" in page and "智能体执行流程" in page
    assert "报告已生成" in page and "E01" in page


def test_token_usage_on_archived_dashboard_and_tools():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    app.radio[1].set_value("本地规划").run()
    next(button for button in app.button if button.label == "运行分析").click().run()
    assert not any("tokens" in c.value for c in app.caption)
    result = app.session_state.archive[-1]["result"]
    result.update(mode="DashScope", model="qwen-plus", tokens={"input": 1234, "output": 56})
    app.run()
    assert not app.exception
    matches = [c.value for c in app.caption if "共 1,290 tokens（输入 1,234 · 输出 56）" in c.value]
    assert len(matches) == 2
    assert "DashScope" in matches[0] and "qwen-plus" in matches[1]
    result["tokens"] = {"input": 0, "output": 0}
    app.run()
    assert sum("Token 用量暂不可用" in c.value for c in app.caption) == 2


def test_streamlit_cleaning_filter_and_aggregation():
    key = sha256("sample".encode()).hexdigest()[:16]
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    app.checkbox(key=f"prep-dup-{key}").check().run()
    assert not app.exception
    app.selectbox(key=f"filter-cat-{key}").set_value("区域").run()
    values = next(
        item for item in app.multiselect if item.key.startswith("filter-values")
    )
    values.set_value(["华东", "华南"]).run()
    app.selectbox(key=f"agg-{key}").set_value("mean").run()
    next(button for button in app.button if button.label == "运行分析").click().run()
    assert not app.exception
    assert not app.error
    record = app.session_state.archive[-1]
    assert len(record["frame"]) == 364
    assert record["selection"].aggregation == "mean"
    cards = summary_cards(record["result"]["evidence"])
    assert "华东" in cards and "5,818.65" in cards
    assert "+13.8%" in cards and "末月仅至 7 月 1 日" in cards
    app.selectbox(key=f"agg-{key}").set_value("sum").run()
    assert cards in [block.value for block in app.markdown]
    assert any("历史任务" in notice.value for notice in app.info)
    assert record["result"]["evidence"]["groups"]["result"]["points"][0]["y"] == pytest.approx(
        5818.65, abs=0.01
    )


@pytest.mark.parametrize("previous, change", [("2026-01", 50), ("2026-02", None)])
def test_summary_skips_month_gap_and_zero_base(previous, change):
    data = {
        "metric": "销量", "aggregation": "sum", "last_date": "2026-03-31",
        "changes": [{"x": previous, "mom": None}, {"x": "2026-03", "mom": change}],
    }
    assert trend_summary(data)[1] == "暂不可比"


def test_progress_snapshots_and_escaped_group_label():
    frame = pd.DataFrame({"地区": ["<img>", "乙"], "金额": [7, 3]})
    updates = []
    result = analyze(
        frame, Selection(metric="金额", group="地区"), Settings(),
        progress=lambda mode, trace: updates.append(trace),
    )
    assert updates == [result["trace"][:i] for i in range(len(result["trace"]) + 1)]
    assert "报告已生成" not in execution_flow("本地规划", updates[1])
    assert "&lt;img&gt;" in summary_cards(result["evidence"])


def test_monthly_labels_are_not_partial_dates():
    frame = pd.DataFrame({"月份": ["2026-01", "2026-02"], "销售额": [100, 150]})
    result = analyze(frame, Selection(metric="销售额", date="月份"), Settings())
    assert "+50.0%" in summary_cards(result["evidence"])
