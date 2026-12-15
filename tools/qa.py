"""Offline follow-up questions over the analyzed table.

The main planning loop stays in MS-Agent. Follow-ups use a small, deterministic
intent parser so the demo keeps working without a network or API key, and every
number still comes from Pandas rather than from a model.
"""

import re
import unicodedata

import numpy as np
import pandas as pd

from .analysis import (
    AGGREGATION_LABELS,
    Analysis,
    Selection,
    date_columns,
    numeric_columns,
    parse_dates,
)

_TOP = re.compile(r"(?:前|top)\s*(\d+)", re.IGNORECASE)
_COUNT_UNIT = re.compile(r"(\d+)\s*(?:个|名|组|区域|渠道|品类|城市)")
_YEAR_MONTH = re.compile(r"(20\d{2})\s*[-/年]\s*(\d{1,2})\s*月?")
_MONTH_ONLY = re.compile(r"(?<![\d年])(\d{1,2})\s*月")
_GREATER = re.compile(r"(?:大于|超过|高于|不少于|至少|>=|>)\s*(\d+(?:\.\d+)?)")
_LESS = re.compile(r"(?:小于|低于|少于|不超过|至多|<=|<)\s*(\d+(?:\.\d+)?)")


def suggestions(frame, selection, top_k=5):
    """Return a few question chips that are known to work on this table."""
    group = selection.group
    metric = selection.metric
    date = selection.date
    chips = []
    if group and metric:
        chips.append(f"哪个{group}的{metric}最高？")
        chips.append(f"各{group}的平均{metric}")
    if date and metric:
        chips.append(f"按月看{metric}趋势")
    if metric:
        chips.append(f"{metric}的异常值有哪些？")
    if metric and selection.secondary:
        chips.append(f"{metric}和{selection.secondary}相关吗？")
    chips.append("数据有哪些质量问题？")
    return chips[:4]


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).split())


def _mentions(question, names):
    hits = []
    for name in names:
        text = str(name)
        if text and text in question:
            hits.append((len(text), text))
    return [name for _, name in sorted(hits, reverse=True)]


def _pick_metric(question, frame, selection):
    numbers = numeric_columns(frame)
    hits = _mentions(question, numbers)
    if hits:
        return hits[0]
    if selection.metric in numbers:
        return selection.metric
    return numbers[0] if numbers else None


def _pick_group(question, frame, selection):
    dates = date_columns(frame)
    numbers = numeric_columns(frame)
    candidates = [
        col
        for col in frame.columns
        if col not in dates
        and col not in numbers
        and 2 <= frame[col].nunique(dropna=True) <= 150
    ]
    hits = _mentions(question, candidates)
    if hits:
        return hits[0]
    if selection.group in candidates:
        return selection.group
    return candidates[0] if candidates else None


def _pick_date(question, frame, selection):
    dates = date_columns(frame)
    hits = _mentions(question, dates)
    if hits:
        return hits[0]
    if selection.date in dates:
        return selection.date
    return dates[0] if dates else None


def _pick_second(question, frame, metric, selection):
    numbers = [col for col in numeric_columns(frame) if col != metric]
    hits = _mentions(question, numbers)
    if hits:
        return hits[0]
    if selection.secondary in numbers:
        return selection.secondary
    return numbers[0] if numbers else None


def _detect_aggregation(question):
    if any(word in question for word in ("平均", "均值", "avg", "mean")):
        return "mean"
    if "中位" in question:
        return "median"
    if any(word in question for word in ("数量", "条数", "记录数", "多少条", "多少行", "几条", "count")):
        return "count"
    return "sum"


def _detect_top(question, top_k):
    match = _TOP.search(question)
    if match is None:
        match = _COUNT_UNIT.search(question)
    if match is None:
        return max(3, min(8, top_k))
    return max(3, min(12, int(match.group(1))))


def _intent(question, group, date):
    lowered = question.lower()
    if any(word in lowered for word in ("缺失", "缺值", "空值", "质量", "missing", "null")):
        return "missing"
    if any(word in lowered for word in ("重复", "去重", "duplicate")):
        return "duplicate"
    if any(word in lowered for word in ("相关", "关系", "关联", "correlation")):
        return "correlation"
    if any(word in lowered for word in ("异常", "离群", "极端", "outlier")):
        return "outlier"
    if date and any(word in lowered for word in ("趋势", "走势", "按月", "每月", "月度", "逐月", "时间变化")):
        return "trend"
    if any(word in lowered for word in ("对比", "比较", "相比", "环比", "同比", "差异")):
        return "compare"
    if any(word in lowered for word in ("占比", "份额", "比例", "集中度", "贡献")):
        return "share"
    ranking = any(word in lowered for word in ("排名", "排行", "最高", "最低", "最多", "最少", "top"))
    if (ranking or _TOP.search(lowered)) and group:
        return "ranking"
    if group and any(
        word in lowered for word in ("平均", "均值", "合计", "总和", "总额", "中位", "数量", "多少", "统计")
    ):
        return "aggregate"
    return "summary"


def _extract_filters(question, frame, metric):
    filters = []
    log = []
    matched = []
    numbers = numeric_columns(frame)
    dates = date_columns(frame)

    for col in frame.columns:
        if col in numbers or col in dates or pd.api.types.is_bool_dtype(frame[col]):
            continue
        values = frame[col].dropna().astype(str).unique()
        if not 2 <= len(values) <= 100:
            continue
        found = [value for value in values if len(value) >= 2 and value in question]
        if not found:
            continue
        # Avoid matching a shorter value when a longer value contains it.
        found = [
            value
            for value in found
            if not any(other != value and value in other for other in found)
        ]
        filters.append({"kind": "category", "column": col, "values": found})
        matched.append({"column": col, "values": found})
        log.append(f"{col} 为「{'、'.join(found)}」")

    year_months = [f"{year}-{int(month):02d}" for year, month in _YEAR_MONTH.findall(question)]
    month_only = [] if year_months else [
        int(month) for month in _MONTH_ONLY.findall(question) if 1 <= int(month) <= 12
    ]
    if len(year_months) == 1:
        date_col = _pick_date(question, frame, Selection())
        if date_col:
            filters.append({"kind": "month", "column": date_col, "period": year_months[0]})
            log.append(f"{date_col} 限定为 {year_months[0]}")
    elif len(month_only) == 1:
        date_col = _pick_date(question, frame, Selection())
        if date_col:
            filters.append({"kind": "month", "column": date_col, "month": month_only[0]})
            log.append(f"{date_col} 限定为 {month_only[0]} 月")

    if metric in numbers:
        for regex, op, label in ((_GREATER, "gt", "大于"), (_LESS, "lt", "小于")):
            match = regex.search(question)
            if match:
                threshold = float(match.group(1))
                filters.append(
                    {"kind": "range", "column": metric, "op": op, "value": threshold}
                )
                log.append(f"{metric} {label} {threshold:g}")
                break
    return filters, log, matched, year_months, month_only


def _apply_filters(frame, filters):
    work = frame
    for item in filters:
        kind, column = item.get("kind"), item.get("column")
        if column not in work:
            raise ValueError("字段不存在")
        if kind == "category":
            work = work[work[column].astype(str).isin(item["values"])]
        elif kind == "month":
            periods = parse_dates(work[column]).dt.to_period("M")
            if "period" in item:
                mask = periods.astype(str).eq(item["period"])
            else:
                mask = periods.dt.month.eq(item["month"])
            work = work[mask.fillna(False)]
        elif kind == "range":
            values = pd.to_numeric(work[column], errors="coerce")
            if item["op"] == "gt":
                mask = values > item["value"]
            else:
                mask = values < item["value"]
            work = work[mask]
        else:
            raise ValueError("追问筛选条件无效")
    if work.empty:
        return None
    return work.reset_index(drop=True)


def _fmt(value, digits=2):
    if value is None or not np.isfinite(value):
        return "—"
    return f"{value:,.{digits}f}"


def _series(frame, metric, group, aggregation):
    table = frame[[group, metric]].dropna().copy()
    if table.empty:
        return None, None
    table[group] = table[group].astype(str)
    grouped = table.groupby(group)[metric]
    values = grouped.count() if aggregation == "count" else grouped.agg(aggregation)
    values = values.sort_values(ascending=False, kind="stable")
    counts = table.groupby(group).size()
    return values, counts


def _periods(frame, metric, date, aggregation):
    table = pd.DataFrame(
        {"period": parse_dates(frame[date]).dt.to_period("M"), "value": frame[metric]}
    ).dropna()
    if table.empty:
        return None
    grouped = table.groupby("period")["value"]
    values = grouped.count() if aggregation == "count" else grouped.agg(aggregation)
    return values.sort_index()


def _note(metric, aggregation, filter_log, extra=""):
    parts = []
    if filter_log:
        parts.append("筛选：" + "；".join(filter_log))
    if metric:
        parts.append(f"指标：{metric}")
    parts.append(f"聚合：{AGGREGATION_LABELS[aggregation]}")
    if extra:
        parts.append(extra)
    return " · ".join(parts) + "。结果由本机 Pandas 计算。"


def _groups_chart(metric, group, values, top):
    shown = values.head(top)
    return {
        "tool": "groups",
        "result": {
            "points": [{"x": str(key), "y": float(value)} for key, value in shown.items()],
            "metric": metric,
            "group": group,
            "total": len(values),
        },
    }


def _trend_chart(metric, date, values):
    return {
        "tool": "trend",
        "result": {
            "points": [{"x": str(key), "y": float(value)} for key, value in values.items()],
            "metric": metric,
            "date": date,
        },
    }


def _ranking(frame, metric, group, aggregation, top, filter_log, note_extra=""):
    values, counts = _series(frame, metric, group, aggregation)
    if values is None:
        return {
            "text": f"「{group}」与「{metric}」没有可用的配对记录，无法排名。",
            "note": _note(metric, aggregation, filter_log),
            "table": None,
            "chart": None,
        }
    shown = values.head(top)
    total = float(values.sum()) if aggregation in ("sum", "count") else None
    rows = []
    for index, (key, value) in enumerate(shown.items(), start=1):
        row = {
            "排名": index,
            "分组": str(key),
            "指标值": round(float(value), 2),
            "记录数": int(counts.get(key, 0)),
        }
        if total is not None:
            row["占比"] = f"{100 * float(value) / total:.1f}%"
        rows.append(row)
    label = AGGREGATION_LABELS[aggregation]
    text = (
        f"按「{group}」统计「{metric}」的{label}，共 {len(values)} 组。"
        f"「{shown.index[0]}」最高，为 {_fmt(float(shown.iloc[0]))}"
    )
    if rows[0].get("占比"):
        text += f"，占 {rows[0]['占比']}"
    if len(shown) > 1:
        text += f"；其次是「{shown.index[1]}」（{_fmt(float(shown.iloc[1]))}）"
    text += "。"
    return {
        "text": text,
        "note": _note(metric, aggregation, filter_log, note_extra),
        "table": pd.DataFrame(rows),
        "chart": _groups_chart(metric, group, values, top),
    }


def _trend(frame, metric, date, aggregation, filter_log):
    values = _periods(frame, metric, date, aggregation)
    if values is None or values.empty:
        return {
            "text": f"「{date}」与「{metric}」没有可用的时间配对，无法生成趋势。",
            "note": _note(metric, aggregation, filter_log),
            "table": None,
            "chart": None,
        }
    previous = values.shift(1)
    change = ((values - previous) / previous.abs()).replace([np.inf, -np.inf], np.nan)
    rows = []
    for period, value in values.items():
        mom = change[period]
        rows.append(
            {
                "周期": str(period),
                "指标值": round(float(value), 2),
                "环比": "—" if pd.isna(mom) else f"{float(mom) * 100:+.1f}%",
            }
        )
    peak = values.idxmax()
    latest = values.index[-1]
    latest_mom = change.iloc[-1]
    text = (
        f"按月统计「{metric}」的{AGGREGATION_LABELS[aggregation]}，共 {len(values)} 个周期。"
        f"峰值出现在 {peak}（{_fmt(float(values.max()))}），最近月 {latest} 为 "
        f"{_fmt(float(values.iloc[-1]))}"
    )
    if pd.notna(latest_mom):
        text += f"，环比 {float(latest_mom) * 100:+.1f}%"
    text += "。"
    return {
        "text": text,
        "note": _note(metric, aggregation, filter_log),
        "table": pd.DataFrame(rows),
        "chart": _trend_chart(metric, date, values),
    }


def _share(frame, metric, group, aggregation, top, filter_log):
    if aggregation not in ("sum", "count"):
        return _ranking(frame, metric, group, aggregation, top, filter_log, "均值不计算占比")
    values, counts = _series(frame, metric, group, aggregation)
    if values is None:
        return _ranking(frame, metric, group, aggregation, top, filter_log)
    total = float(values.sum())
    shares = values / total * 100 if total else None
    shown = values.head(top)
    rows = [
        {
            "分组": str(key),
            "指标值": round(float(value), 2),
            "占比": "—" if shares is None else f"{float(shares[key]):.1f}%",
        }
        for key, value in shown.items()
    ]
    if shares is None:
        return {
            "text": f"「{metric}」的{AGGREGATION_LABELS[aggregation]}合计为 0，无法计算占比。",
            "note": _note(metric, aggregation, filter_log),
            "table": pd.DataFrame(rows),
            "chart": _groups_chart(metric, group, values, top),
        }
    cr3 = float(shares.iloc[:3].sum())
    text = f"「{shown.index[0]}」的{AGGREGATION_LABELS[aggregation]}占 {float(shares.iloc[0]):.1f}%"
    if len(values) > 1:
        text += f"，前二组合计 {float(shares.iloc[:2].sum()):.1f}%"
    if cr3 is not None:
        text += f"，前三组集中度 {cr3:.1f}%"
    text += "。"
    return {
        "text": text,
        "note": _note(metric, aggregation, filter_log),
        "table": pd.DataFrame(rows),
        "chart": _groups_chart(metric, group, values, top),
    }


def _missing(frame, filter_log):
    fields = frame.isna().sum()
    rows = [
        {"字段": str(name), "缺失": int(count), "缺失率": f"{100 * count / len(frame):.2f}%"}
        for name, count in fields.sort_values(ascending=False).items()
    ]
    missing = int(fields.sum())
    text = (
        f"当前范围共 {len(frame):,} 行，缺失单元格 {missing:,} 个，"
        f"涉及 {int((fields > 0).sum())} 个字段。"
    )
    top = next((item for item in rows if item["缺失"]), None)
    if top:
        text += f"缺失最多的是「{top['字段']}」（{top['缺失']:,} 个，{top['缺失率']}）。"
    return {
        "text": text,
        "note": "缺失率以当前筛选范围的行数为分母。",
        "table": pd.DataFrame(rows),
        "chart": None,
    }


def _duplicate(frame, filter_log):
    duplicated = frame[frame.duplicated(keep=False)]
    count = int(frame.duplicated().sum())
    table = None
    if count:
        table = duplicated.head(12).reset_index(drop=True)
        table.insert(0, "数据行", duplicated.head(12).index + 1)
    text = (
        f"当前范围有 {count:,} 条整行重复（占 {100 * count / len(frame):.1f}%）。"
        if count
        else "当前范围没有整行完全重复的记录。"
    )
    if count:
        text += "重复行默认保留在统计中，可在侧边栏清洗后复跑。"
    return {
        "text": text,
        "note": "重复按整行所有字段完全一致判断。",
        "table": table,
        "chart": None,
    }


def _outlier(frame, metric, filter_log, top):
    values = frame[metric].dropna().astype(float)
    if len(values) < 4:
        return {
            "text": f"「{metric}」有效值不足四个，无法使用 IQR 判断异常。",
            "note": _note(metric, "sum", filter_log),
            "table": None,
            "chart": None,
        }
    q1, q3 = values.quantile([0.25, 0.75])
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    if iqr <= 0 or not np.isfinite([lower, upper]).all():
        return {
            "text": f"「{metric}」的四分位距为 0，无法使用 1.5×IQR 标记异常。",
            "note": _note(metric, "sum", filter_log),
            "table": None,
            "chart": None,
        }
    flagged = values[(values < lower) | (values > upper)].sort_values(ascending=False)
    rows = [
        {"数据行": int(index) + 1, metric: round(float(value), 2)}
        for index, value in flagged.head(max(top, 5)).items()
    ]
    text = (
        f"按 1.5×IQR 标记「{metric}」的 {len(flagged):,} 个候选异常"
        f"（下界 {_fmt(lower)}，上界 {_fmt(upper)}）。"
    )
    if rows:
        text += f"最大的是第 {rows[0]['数据行']} 行（{_fmt(rows[0][metric])}）。"
    return {
        "text": text,
        "note": "异常只标记，不自动删除；请回查原始凭证。",
        "table": pd.DataFrame(rows) if rows else None,
        "chart": {"tool": "distribution", "result": {"metric": metric}},
        "frame": frame,
    }


def _correlation(frame, metric, second, filter_log):
    if not second:
        return {
            "text": "需要两个数值字段才能计算相关性，请在问题里同时提到它们。",
            "note": "例如：销售额和订单量相关吗？",
            "table": None,
            "chart": None,
        }
    try:
        analysis = Analysis(frame, Selection(metric=metric, secondary=second), top_k=5)
        fact, result, public = analysis.correlation()
    except ValueError as exc:
        return {
            "text": f"无法计算相关性：{exc}",
            "note": "相关系数只描述线性关联。",
            "table": None,
            "chart": None,
        }
    rows = [{"配对": f"{metric} × {second}", "皮尔逊 r": round(result["r"], 3), "有效对数": public["pairs"]}]
    return {
        "text": fact,
        "note": "相关系数只描述线性关联，不代表因果。",
        "table": pd.DataFrame(rows),
        "chart": {"tool": "correlation", "result": {"x": metric, "y": second}},
        "frame": frame,
    }


def _summary(frame, metric, group, aggregation, filter_log):
    rows, cols = frame.shape
    missing = int(frame.isna().sum().sum())
    duplicate = int(frame.duplicated().sum())
    score = round(
        100
        * (
            0.7 * (1 - missing / max(rows * cols, 1))
            + 0.3 * (1 - duplicate / max(rows, 1))
        ),
        1,
    )
    text = f"当前范围共 {rows:,} 行、{cols} 列，质量评分 {score:.1f}/100，缺失 {missing:,} 个单元格，整行重复 {duplicate:,} 条。"
    table = None
    chart = None
    if metric:
        values = frame[metric].dropna()
        if not values.empty:
            text += (
                f"「{metric}」均值 {_fmt(float(values.mean()))}，"
                f"中位数 {_fmt(float(values.median()))}。"
            )
    if group and metric:
        values, _ = _series(frame, metric, group, aggregation)
        if values is not None and len(values):
            text += f"按「{group}」看，「{values.index[0]}」的{AGGREGATION_LABELS[aggregation]}最高（{_fmt(float(values.iloc[0]))}）。"
            chart = _groups_chart(metric, group, values, 5)
            table = pd.DataFrame(
                [
                    {"分组": str(key), "指标值": round(float(value), 2)}
                    for key, value in values.head(5).items()
                ]
            )
    return {
        "text": text,
        "note": _note(metric, aggregation, filter_log),
        "table": table,
        "chart": chart,
    }


def answer(question, frame, selection, top_k=5):
    """Answer a follow-up question with deterministic statistics."""
    text = _normalize(question)
    if not text:
        return {
            "text": "请输入一个追问，例如「哪个区域销售额最高？」。",
            "note": "",
            "table": None,
            "chart": None,
        }
    metric = _pick_metric(text, frame, selection)
    group = _pick_group(text, frame, selection)
    date = _pick_date(text, frame, selection)
    second = _pick_second(text, frame, metric, selection)
    aggregation = _detect_aggregation(text)
    top = _detect_top(text, top_k)
    intent = _intent(text, group, date)
    filters, filter_log, matched, year_months, month_only = _extract_filters(
        text, frame, metric
    )
    scoped = _apply_filters(frame, filters)
    if scoped is None:
        return {
            "text": "按当前条件筛选后没有可分析的数据，请放宽问题里的筛选条件。",
            "note": "；".join(filter_log),
            "table": None,
            "chart": None,
        }

    if intent in ("missing", "duplicate") or metric is None:
        if intent == "missing" or metric is None:
            return _missing(scoped, filter_log)
        return _duplicate(scoped, filter_log)

    if intent == "correlation":
        return _correlation(scoped, metric, second or _pick_second(text, scoped, metric, selection), filter_log)
    if intent == "outlier":
        return _outlier(scoped, metric, filter_log, top)
    if intent == "trend":
        if not date:
            return {
                "text": "没有识别到时间字段，无法生成趋势。请确认表中有可解析的日期列。",
                "note": _note(metric, aggregation, filter_log),
                "table": None,
                "chart": None,
            }
        return _trend(scoped, metric, date, aggregation, filter_log)
    if intent == "compare":
        return _compare(
            scoped,
            metric,
            group,
            date,
            aggregation,
            top,
            filter_log,
            matched,
            year_months,
            month_only,
        )
    if intent == "share":
        if not group:
            return {
                "text": "没有识别到分组字段，无法计算占比。",
                "note": _note(metric, aggregation, filter_log),
                "table": None,
                "chart": None,
            }
        return _share(scoped, metric, group, aggregation, top, filter_log)
    if intent == "ranking":
        if not group:
            return _summary(scoped, metric, group, aggregation, filter_log)
        return _ranking(scoped, metric, group, aggregation, top, filter_log)
    if intent == "aggregate":
        if not group:
            return _summary(scoped, metric, group, aggregation, filter_log)
        return _ranking(scoped, metric, group, aggregation, top, filter_log)
    return _summary(scoped, metric, group, aggregation, filter_log)


def _compare(
    frame,
    metric,
    group,
    date,
    aggregation,
    top,
    filter_log,
    matched,
    periods,
    months,
):
    if len(periods) >= 2:
        date_col = _pick_date("", frame, Selection())
        if date_col:
            values = _periods(frame, metric, date_col, aggregation)
            if values is not None:
                values = values[values.index.astype(str).isin(periods[:2])]
                if len(values) == 2:
                    first, last = values.iloc[0], values.iloc[1]
                    change = (last - first) / abs(first) * 100 if first else None
                    rows = pd.DataFrame(
                        [
                            {"周期": str(values.index[0]), "指标值": round(float(first), 2)},
                            {"周期": str(values.index[1]), "指标值": round(float(last), 2)},
                        ]
                    )
                    text = (
                        f"{values.index[0]} 与 {values.index[1]} 的「{metric}」"
                        f"{AGGREGATION_LABELS[aggregation]}分别为 {_fmt(float(first))} 和 {_fmt(float(last))}"
                    )
                    if change is not None:
                        text += f"，变化 {change:+.1f}%"
                    text += "。"
                    return {
                        "text": text,
                        "note": _note(metric, aggregation, filter_log),
                        "table": rows,
                        "chart": _trend_chart(metric, date_col, values),
                    }
    if len(months) >= 2:
        date_col = _pick_date("", frame, Selection())
        if date_col:
            values = _periods(frame, metric, date_col, aggregation)
            if values is not None:
                selected = values[values.index.month.isin(months[:2])]
                if len(selected) > 2:
                    selected = selected.tail(2)
                if len(selected) == 2:
                    first, last = selected.iloc[0], selected.iloc[1]
                    change = (last - first) / abs(first) * 100 if first else None
                    text = (
                        f"{selected.index[0]} 与 {selected.index[1]} 的「{metric}」"
                        f"{AGGREGATION_LABELS[aggregation]}分别为 {_fmt(float(first))} 和 {_fmt(float(last))}"
                    )
                    if change is not None:
                        text += f"，变化 {change:+.1f}%"
                    text += "。"
                    return {
                        "text": text,
                        "note": _note(metric, aggregation, filter_log),
                        "table": pd.DataFrame(
                            [
                                {"周期": str(selected.index[0]), "指标值": round(float(first), 2)},
                                {"周期": str(selected.index[1]), "指标值": round(float(last), 2)},
                            ]
                        ),
                        "chart": _trend_chart(metric, date_col, selected),
                    }
    if matched:
        item = matched[0]
        values, _ = _series(frame, metric, item["column"], aggregation)
        if values is not None and len(values) >= 2:
            selected = values[values.index.astype(str).isin(item["values"])]
            if len(selected) >= 2:
                first, last = selected.iloc[0], selected.iloc[1]
                rows = pd.DataFrame(
                    [
                        {"分组": str(selected.index[0]), "指标值": round(float(first), 2)},
                        {"分组": str(selected.index[1]), "指标值": round(float(last), 2)},
                    ]
                )
                text = (
                    f"「{selected.index[0]}」与「{selected.index[1]}」的「{metric}」"
                    f"{AGGREGATION_LABELS[aggregation]}分别为 {_fmt(float(first))} 和 {_fmt(float(last))}。"
                )
                return {
                    "text": text,
                    "note": _note(metric, aggregation, filter_log),
                    "table": rows,
                    "chart": _groups_chart(metric, item["column"], values, top),
                }
    if date:
        values = _periods(frame, metric, date, aggregation)
        if values is not None and len(values) >= 2:
            first, last = values.iloc[-2], values.iloc[-1]
            change = (last - first) / abs(first) * 100 if first else None
            text = (
                f"最近两个周期「{values.index[-2]}」与「{values.index[-1]}」的「{metric}」"
                f"{AGGREGATION_LABELS[aggregation]}分别为 {_fmt(float(first))} 和 {_fmt(float(last))}"
            )
            if change is not None:
                text += f"，环比 {change:+.1f}%"
            text += "。"
            return {
                "text": text,
                "note": _note(metric, aggregation, filter_log),
                "table": pd.DataFrame(
                    [
                        {"周期": str(values.index[-2]), "指标值": round(float(first), 2)},
                        {"周期": str(values.index[-1]), "指标值": round(float(last), 2)},
                    ]
                ),
                "chart": _trend_chart(metric, date, values.tail(6)),
            }
    if group:
        return _ranking(frame, metric, group, aggregation, top, filter_log)
    return _summary(frame, metric, group, aggregation, filter_log)
