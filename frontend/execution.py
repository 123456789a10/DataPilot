"""Render compact, evidence-backed views of one analysis run."""

from html import escape

import pandas as pd

from tools.analysis import AGGREGATION_LABELS


def execution_flow(mode, trace, complete=False):
    """Display recorded calls only, in completion order."""
    steps = [("规划", mode, "plan")]
    for event in trace:
        detail = f"{event['ref'] or event['status']} · {event['ms']:.1f} ms"
        steps.append((event["title"], detail, "ok" if event["ref"] else "warn"))
    if complete:
        steps.append(("报告已生成", f"{sum(bool(e['ref']) for e in trace)} 项证据", "plan"))
    else:
        steps.append(("分析中", "等待后续结果" if trace else "正在规划", "pending"))
    nodes = "".join(
        f'<li class="dp-{state}"><b>{escape(title)}</b><small>{escape(detail)}</small></li>'
        for title, detail, state in steps
    )
    return f'<section class="dp-run"><strong>智能体执行流程</strong><ol>{nodes}</ol></section>'


def trend_summary(data):
    """Skip a trailing partial month and avoid comparing nonadjacent periods."""
    end = pd.Timestamp(data["last_date"])
    changes = data["changes"]
    note = ""
    if not data.get("month_only") and not end.is_month_end:
        changes = changes[:-1]
        note = f" · 末月仅至 {end.month} 月 {end.day} 日"
    label = data["metric"] + AGGREGATION_LABELS[data["aggregation"]]
    if len(changes) >= 2:
        prev, curr = changes[-2:]
        if pd.Period(prev["x"], "M") + 1 == pd.Period(curr["x"], "M") and curr["mom"] is not None:
            return (
                label + "环比",
                f'{curr["mom"]:+.1f}%',
                f'{curr["x"]} 对比 {prev["x"]}{note}',
            )
    return label + "环比", "暂不可比", f"需相邻月份且基期非零{note}"


def summary_cards(evidence):
    """Derive each card from the archived result and link it by evidence ID."""
    cards = []
    for name in ("groups", "trend", "correlation", "distribution", "quality"):
        if name not in evidence:
            continue
        item = evidence[name]
        data = item["result"]
        tone = "purple"
        if name == "groups":
            leader = data["points"][0]
            title = f'{data["group"]}排名第一'
            value = leader["x"]
            label = data["metric"] + AGGREGATION_LABELS[data["aggregation"]]
            detail = f'{label} {leader["y"]:,.2f}'
        elif name == "trend":
            title, value, detail = trend_summary(data)
            tone = "teal"
        elif name == "correlation":
            title, value = "皮尔逊相关系数", f'{data["r"]:.3f}'
            detail = f'{data["x"]} 与 {data["y"]} · 仅表示线性关联'
            tone = "teal"
        elif name == "distribution":
            count = data["count"]
            title = "异常值复核"
            value = f"{count:,} 个候选" if count is not None else "样本不足或分布集中"
            detail = f'{data["metric"]} · 四分位距法（IQR）'
            tone = "amber" if count else "teal"
        else:
            title = "数据质量"
            value = f'{data["score"]:.1f} / 100'
            detail = f'缺失 {data["missing"]:,} 个单元格 · 重复 {data["duplicate"]:,} 行'
            tone = "amber" if data["missing"] or data["duplicate"] else "teal"
        cards.append(
            f'<article class="dp-tile dp-{tone}"><header>{escape(title)}'
            f'<span>{escape(item["ref"])}</span></header><strong>{escape(value)}</strong>'
            f'<small>{escape(detail)}</small></article>'
        )
        if len(cards) == 3:
            break
    return '<div class="dp-digest"><b>智能分析摘要</b><div>' + "".join(cards) + "</div></div>"
