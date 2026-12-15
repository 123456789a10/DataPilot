"""Run MS-Agent, evidence validation, exports, and the Streamlit entry point."""

from hashlib import sha256
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from agents.core import DataPilotAgent, _suggestions, analyze
from config.settings import Settings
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
    result = analyze(frame, Selection(), Settings(api_key="test-token"), online=True)
    assert result["mode"] == "离线规划"
    assert "TimeoutError" in result["notice"]
    assert result["trace"][0]["ref"] == "E01"
    assert make_pdf("test.csv", result).startswith(b"%PDF-")


def test_streamlit_normal_entrypoint():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    app.radio[1].set_value("本地规划").run()
    next(button for button in app.button if button.label == "运行分析").click().run()
    assert not app.exception
    assert not app.error
    assert {"分析看板", "数据体检", "明细数据", "追问", "工具调用", "报告导出"} <= {
        tab.label for tab in app.tabs
    }
    assert len(app.get("download_button")) == 4
    assert app.session_state.active_record == 1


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
    assert record["result"]["evidence"]["groups"]["result"]["points"][0]["y"] == pytest.approx(
        5818.65, abs=0.01
    )
