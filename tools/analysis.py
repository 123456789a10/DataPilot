"""Deterministic quality and statistics over a single uploaded table."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

LABELS = {
    "quality": "质量诊断",
    "trend": "时间趋势",
    "groups": "分组对比",
    "distribution": "分布与异常",
    "correlation": "相关性",
}
GOALS = {
    "综合概览": "",
    "时间趋势": "trend",
    "分组对比": "groups",
    "数据质量": "distribution",
    "变量关系": "correlation",
}
AGGREGATIONS = {
    "sum": "求和",
    "mean": "平均",
    "median": "中位数",
    "count": "计数",
}
AGGREGATION_LABELS = {
    "sum": "合计",
    "mean": "均值",
    "median": "中位数",
    "count": "记录数",
}


@dataclass(frozen=True)
class Selection:
    metric: str | None = None
    group: str | None = None
    date: str | None = None
    secondary: str | None = None
    goal: str = "综合概览"
    aggregation: str = "sum"


def numeric_columns(frame):
    return [
        col
        for col in frame.select_dtypes(include="number")
        if not pd.api.types.is_bool_dtype(frame[col]) and frame[col].notna().any()
    ]


def parse_dates(series):
    """Recognize datetime values or strings with an explicit year/month."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series, errors="coerce", utc=True).dt.tz_convert(None)
    values = series.astype("string").str.strip()
    matches = values.str.match(r"^\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?(?:[ T].*)?$", na=False)
    return pd.to_datetime(
        values.where(matches),
        errors="coerce",
        format="mixed",
        utc=True,
    ).dt.tz_convert(None)


def date_columns(frame, numbers=None):
    """Detect date-like columns; reuse column roles when the caller has them."""
    numbers = numeric_columns(frame) if numbers is None else numbers
    numeric = set(numbers)
    return [
        col
        for col in frame.columns
        if col not in numeric
        and not pd.api.types.is_bool_dtype(frame[col])
        and not frame[col].dropna().empty
        and parse_dates(frame[col].dropna().head(100)).notna().mean() >= 0.8
    ]


def suggest(frame, numbers=None, dates=None):
    numbers = numeric_columns(frame) if numbers is None else numbers
    dates = date_columns(frame, numbers) if dates is None else dates
    groups = [
        col
        for col in frame.columns
        if col not in dates and col not in numbers and 2 <= frame[col].nunique(dropna=True) <= 150
    ]
    metric = next(
        (col for col in numbers if col in ("销售额", "销售金额", "revenue")),
        next(iter(numbers), None),
    )
    return Selection(
        metric,
        next(iter(groups), None),
        next(iter(dates), None),
        next((col for col in numbers if col != metric), None),
    )


def _number(value):
    return float(value) if np.isfinite(value) else None


def _display(value):
    return "无法稳定计算" if value is None else f"{value:,.2f}"


def _example(series):
    values = series.dropna()
    if values.empty:
        return ""
    text = " ".join(str(values.iloc[0]).split())
    return text[:24] + ("…" if len(text) > 24 else "")


def _date_like(series):
    values = series.dropna().head(100)
    if values.empty:
        return False
    return parse_dates(values).notna().mean() >= 0.8


class Analysis:
    """Own business state and tool evidence for a single agent run."""

    def __init__(self, frame, selection, top_k):
        if selection.goal not in GOALS:
            raise ValueError("分析目标无效")
        if selection.aggregation not in AGGREGATIONS:
            raise ValueError("聚合方式无效")
        numbers = numeric_columns(frame)
        if any(
            col is not None and col not in numbers
            for col in (selection.metric, selection.secondary)
        ):
            raise ValueError("指标及第二指标须为包含有效值的数值列")
        if any(col is not None and col not in frame for col in (selection.group, selection.date)):
            raise ValueError("时间或分组字段不存在")
        if selection.metric is not None and selection.group == selection.metric:
            raise ValueError("主指标和分组维度须使用不同字段")
        self.frame = frame
        self.selection = selection
        self.top_k = top_k
        self.evidence = {}
        self.trace = []
        self.tools = {"quality": self.quality}
        if selection.metric:
            self.tools["distribution"] = self.distribution
            if selection.date is not None:
                self.tools["trend"] = self.trend
            if selection.group is not None:
                self.tools["groups"] = self.groups
            if selection.secondary and selection.secondary != selection.metric:
                self.tools["correlation"] = self.correlation

    def preferred(self):
        first = GOALS[self.selection.goal]
        order = dict.fromkeys([first, "trend", "groups", "distribution", "correlation"])
        if first and first in self.tools:
            return [first] + [name for name in order if name in self.tools and name != first][:1]
        return [name for name in order if name in self.tools][:3]

    def _aggregate(self, table, group, metric, aggregation):
        grouped = table.groupby(group)[metric]
        if aggregation == "count":
            return grouped.count()
        return grouped.agg(aggregation)

    def quality(self):
        missing = self.frame.isna().sum()
        duplicate = int(self.frame.duplicated().sum())
        rows, cols = self.frame.shape
        rows = max(rows, 1)
        missing_cells = int(missing.sum())
        fill = 1 - missing_cells / (rows * cols)
        uniqueness = 1 - duplicate / rows
        score = round(100 * (0.7 * fill + 0.3 * uniqueness), 1)
        fields = [
            {
                "字段": name,
                "类型": str(self.frame[name].dtype),
                "缺失": int(count),
                "缺失率": round(100 * count / rows, 2),
                "唯一值": int(self.frame[name].nunique(dropna=True)),
                "示例": _example(self.frame[name]),
            }
            for name, count in missing.items()
        ]
        issues = self._issues(fields, duplicate, rows)
        fact = (
            f"质量评分 {score:.1f}/100。共 {self.frame.shape[0]:,} 行、{cols} 列，"
            f"缺失 {missing_cells:,} 个单元格，整行重复 {duplicate:,} 条。"
        )
        if issues:
            fact += f"发现 {len(issues)} 项质量提示。"
        return (
            fact,
            {
                "rows": self.frame.shape[0],
                "cols": cols,
                "missing": missing_cells,
                "duplicate": duplicate,
                "score": score,
                "fields": fields,
                "issues": issues,
            },
            {
                "rows": self.frame.shape[0],
                "cols": cols,
                "missing_cells": missing_cells,
                "duplicate_rows": duplicate,
                "quality_score": score,
                "issue_count": len(issues),
            },
        )

    def _issues(self, fields, duplicate, rows):
        issues = []
        if duplicate:
            share = 100 * duplicate / max(rows, 1)
            issues.append(
                {
                    "级别": "中",
                    "对象": "整表",
                    "问题": "整行重复",
                    "说明": f"{duplicate:,} 条完全重复的记录（{share:.1f}%），默认仍参与统计。",
                }
            )
        for field in fields:
            name, rate, unique = field["字段"], field["缺失率"], field["唯一值"]
            series = self.frame[name]
            date_like = not pd.api.types.is_numeric_dtype(series) and _date_like(series)
            if rate >= 30:
                issues.append(
                    {
                        "级别": "高",
                        "对象": name,
                        "问题": "缺失严重",
                        "说明": f"缺失率 {rate:.1f}%，作为核心指标前应先确认补录口径。",
                    }
                )
            elif rate >= 5:
                issues.append(
                    {
                        "级别": "中",
                        "对象": name,
                        "问题": "存在缺失",
                        "说明": f"缺失率 {rate:.1f}%，分组或趋势会排除缺少配对的记录。",
                    }
                )
            if rows > 1 and unique <= 1:
                issues.append(
                    {
                        "级别": "低",
                        "对象": name,
                        "问题": "常量字段",
                        "说明": "该列没有取值变化，无法用于区分或分组。",
                    }
                )
            elif (
                not date_like
                and not pd.api.types.is_numeric_dtype(series)
                and unique > max(50, 0.9 * rows)
            ):
                issues.append(
                    {
                        "级别": "低",
                        "对象": name,
                        "问题": "高基数字段",
                        "说明": f"{unique:,} 个不同取值，直接分组可能过于零散。",
                    }
                )
        return issues

    def trend(self):
        metric, date = self.selection.metric, self.selection.date
        aggregation = self.selection.aggregation
        dates = parse_dates(self.frame[date])
        table = pd.DataFrame(
            {"period": dates.dt.to_period("M"), "value": self.frame[metric]}
        )
        valid = table.dropna()
        if valid.empty:
            raise ValueError("缺少有效的日期与指标配对")
        if aggregation == "count":
            monthly = valid.groupby("period")["value"].count().sort_index()
        else:
            monthly = valid.groupby("period")["value"].agg(aggregation).sort_index()
        if monthly.empty:
            raise ValueError("缺少有效的日期与指标配对")
        if not np.isfinite(monthly).all():
            raise ValueError("月度结果超出可计算的数值范围")
        points = [{"x": str(key), "y": _number(value)} for key, value in monthly.items()]
        previous = monthly.shift(1)
        change = (monthly - previous) / previous.abs()
        change = change.replace([np.inf, -np.inf], np.nan)
        changes = [
            {"x": str(key), "mom": None if pd.isna(value) else round(float(value) * 100, 1)}
            for key, value in change.items()
        ]
        peak = monthly.idxmax()
        trough = monthly.idxmin()
        latest_key, latest_value = monthly.index[-1], monthly.iloc[-1]
        latest_mom = changes[-1]["mom"]
        last_date = dates[self.frame[metric].notna()].max()
        last_rows = (dates == last_date) & self.frame[metric].notna()
        month_only = self.frame.loc[last_rows, date].astype(str).str.strip().str.fullmatch(
            r"\d{4}[-/]\d{1,2}"
        ).all()
        average = _number(monthly.mean())
        label = AGGREGATION_LABELS[aggregation]
        fact = (
            f"按「{date}」对「{metric}」逐月计算{label}，共覆盖 {len(monthly)} 个有效月份，"
            f"最高为 {peak}（{_display(_number(monthly.max()))}），最低为 {trough}"
            f"（{_display(_number(monthly.min()))}）。"
            f"最近月 {latest_key} 为 {_display(_number(latest_value))}"
        )
        if not month_only and not last_date.is_month_end:
            fact += f"（仅截至 {last_date:%Y-%m-%d}，不作整月比较）"
        elif latest_mom is not None and monthly.index[-2] + 1 == latest_key:
            fact += f"，环比 {latest_mom:+.1f}%"
        fact += f"。排除 {len(table) - len(valid)} 条缺少有效配对的记录。"
        return (
            fact,
            {
                "points": points,
                "changes": changes,
                "last_date": last_date.date().isoformat(),
                "month_only": bool(month_only),
                "metric": metric,
                "date": date,
                "aggregation": aggregation,
                "average": average,
                "latest": {"period": str(latest_key), "value": _number(latest_value)},
                "latest_mom": latest_mom,
            },
            {
                "periods": len(monthly),
                "peak_month": str(peak),
                "peak_total": _number(monthly.max()),
                "trough_month": str(trough),
                "trough_total": _number(monthly.min()),
                "latest_month": str(latest_key),
                "latest_value": _number(latest_value),
                "mom_pct": latest_mom,
                "average": average,
                "aggregation": aggregation,
            },
        )

    def groups(self):
        metric, group = self.selection.metric, self.selection.group
        aggregation = self.selection.aggregation
        table = self.frame[[group, metric]].dropna().copy()
        if table.empty:
            raise ValueError("缺少有效的分组与指标配对")
        table[group] = table[group].astype(str)
        totals = self._aggregate(table, group, metric, aggregation).sort_values(
            ascending=False, kind="stable"
        )
        if not np.isfinite(totals).all():
            raise ValueError("分组结果超出可计算的数值范围")
        shown = totals.head(self.top_k)
        counts = table.groupby(group).size()
        overall = _number(totals.sum())
        shares = (
            totals / overall * 100
            if aggregation in ("sum", "count") and overall not in (None, 0)
            else None
        )
        detail = [
            {
                "x": key,
                "y": _number(value),
                "count": int(counts.get(key, 0)),
                "share": None if shares is None else round(float(shares[key]), 2),
            }
            for key, value in shown.items()
        ]
        points = [{"x": item["x"], "y": item["y"]} for item in detail]
        cr3 = (
            round(float(shares.iloc[:3].sum()), 2)
            if shares is not None and len(shares)
            else None
        )
        label = AGGREGATION_LABELS[aggregation]
        fact = (
            f"按「{group}」对「{metric}」计算{label}，共 {len(totals)} 组，"
            f"「{shown.index[0]}」最高（{_display(_number(shown.iloc[0]))}）"
        )
        if detail and detail[0]["share"] is not None:
            fact += f"，占 {detail[0]['share']:.1f}%"
        if cr3 is not None:
            fact += f"，前三组集中度 {cr3:.1f}%"
        fact += f"。排除 {len(self.frame) - len(table)} 条缺少有效配对的记录。"
        return (
            fact,
            {
                "points": points,
                "detail": detail,
                "metric": metric,
                "group": group,
                "aggregation": aggregation,
                "total": len(totals),
                "overall": overall,
                "cr3": cr3,
            },
            {
                "group_count": len(totals),
                "leading_group": "G01",
                "leading_total": _number(shown.iloc[0]),
                "leading_share": detail[0]["share"] if detail else None,
                "top3_share": cr3,
                "aggregation": aggregation,
            },
        )

    def distribution(self):
        metric = self.selection.metric
        values = self.frame[metric].dropna().astype(float)
        q1, median, q3 = values.quantile([0.25, 0.5, 0.75])
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        usable = len(values) >= 4 and np.isfinite([lower, upper]).all() and iqr > 0
        flags = (values < lower) | (values > upper) if usable else None
        count = int(flags.sum()) if flags is not None else None
        mean = _number(values.mean())
        std = _number(values.std())
        skew = _number(values.skew()) if len(values) >= 3 else None
        fact = f"「{metric}」有效值 {len(values):,} 个，均值 {_display(mean)}，中位数 {_display(_number(median))}。"
        fact += (
            f" 四分位区间 [{_display(_number(q1))}, {_display(_number(q3))}]，"
            f"标准差 {_display(std)}。"
        )
        fact += (
            f" IQR 标记 {count:,} 个待核查点。"
            if usable
            else " IQR 异常标记需要至少四个有效值和正四分位距。"
        )
        examples = []
        if flags is not None:
            examples = [
                {"数据行": int(index) + 1, "数值": float(value)}
                for index, value in values[flags].head(self.top_k).items()
            ]
        return (
            fact,
            {
                "metric": metric,
                "mean": mean,
                "median": _number(median),
                "std": std,
                "skew": skew,
                "min": _number(values.min()),
                "max": _number(values.max()),
                "q1": _number(q1),
                "q3": _number(q3),
                "lower": _number(lower) if np.isfinite(lower) else None,
                "upper": _number(upper) if np.isfinite(upper) else None,
                "count": count,
                "examples": examples,
            },
            {
                "valid": len(values),
                "mean": mean,
                "median": _number(median),
                "std": std,
                "iqr_flags": count,
            },
        )

    def correlation(self):
        metric, second = self.selection.metric, self.selection.secondary
        pairs = self.frame[[metric, second]].dropna()
        if len(pairs) < 3 or pairs[metric].nunique() < 2 or pairs[second].nunique() < 2:
            raise ValueError("皮尔逊相关需要至少三对有效值，且两列均需有变化")
        # Scale before centering and use elementwise reductions to avoid
        # overflow on large magnitudes and BLAS worker initialization.
        x, y = pairs.to_numpy(dtype=float).T
        x = x / np.abs(x).max()
        y = y / np.abs(y).max()
        x -= x.mean()
        y -= y.mean()
        scale = np.sqrt(np.square(x).sum() * np.square(y).sum())
        r = _number(np.clip((x * y).sum() / scale, -1, 1)) if scale else None
        if r is None:
            raise ValueError("数值范围导致相关系数无法稳定计算")
        columns = numeric_columns(self.frame)[:8]
        matrix = self.frame[columns].corr(numeric_only=True)
        values = [[_number(value) for value in row] for row in matrix.to_numpy()]
        strongest = None
        for left_index, left in enumerate(columns):
            for right in columns[left_index + 1 :]:
                value = matrix.loc[left, right]
                if np.isfinite(value) and (
                    strongest is None or abs(value) > abs(strongest["r"])
                ):
                    strongest = {"x": left, "y": right, "r": round(float(value), 3)}
        fact = f"「{metric}」与「{second}」的皮尔逊 r = {r:.3f}（{len(pairs):,} 对有效值）。相关性仅描述线性关联。"
        if strongest and {strongest["x"], strongest["y"]} != {metric, second}:
            fact += (
                f" 数值字段中关联最强的是「{strongest['x']}」与「{strongest['y']}」"
                f"（r = {strongest['r']:.3f}）。"
            )
        return (
            fact,
            {
                "x": metric,
                "y": second,
                "r": r,
                "matrix": {"columns": [str(col) for col in columns], "values": values},
                "strongest": strongest,
            },
            {"pearson_r": r, "pairs": len(pairs)},
        )
# 统计口径：数值字段按界面选择的聚合方式（求和/平均/中位数/计数）汇总；缺失值不参与计算，异常值按 1.5 倍 IQR 标记。
