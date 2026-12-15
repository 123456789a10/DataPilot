"""User-controlled data preparation and analysis-scope filters."""

from dataclasses import dataclass

import pandas as pd

from tools.analysis import parse_dates


@dataclass(frozen=True)
class PrepOptions:
    trim: bool = False
    blank_to_missing: bool = False
    drop_empty_columns: bool = False
    drop_duplicates: bool = False
    fill_numeric: str = "none"
    fill_text: str = "none"


def _stats(frame):
    return {
        "rows": int(len(frame)),
        "cols": int(frame.shape[1]),
        "missing": int(frame.isna().sum().sum()),
        "duplicates": int(frame.duplicated().sum()),
    }


def _describe(options):
    enabled = []
    if options.trim:
        enabled.append("清理首尾空格")
    if options.blank_to_missing:
        enabled.append("空白转缺失")
    if options.drop_empty_columns:
        enabled.append("删除空列")
    if options.drop_duplicates:
        enabled.append("删除重复行")
    if options.fill_numeric != "none":
        enabled.append("数值填充" + ("中位数" if options.fill_numeric == "median" else "0"))
    if options.fill_text != "none":
        enabled.append("文本填「未填写」")
    return enabled


def prepare(frame, options):
    """Apply an explicit, logged cleaning recipe and return the cleaned copy."""
    work = frame.copy()
    before = _stats(work)
    log = []

    if options.trim:
        changed = 0
        for col in work.select_dtypes(include=["object", "string"]).columns:
            original = work[col].astype("string")
            trimmed = original.str.strip()
            changed += int((original.fillna("") != trimmed.fillna("")).sum())
            work[col] = trimmed
        if changed:
            log.append(f"清理首尾空格：{changed:,} 个单元格")

    if options.blank_to_missing:
        cleared = 0
        for col in work.select_dtypes(include=["object", "string"]).columns:
            mask = work[col].astype("string").str.strip().eq("").fillna(False)
            cleared += int(mask.sum())
            work[col] = work[col].mask(mask)
        if cleared:
            log.append(f"空白文本转缺失：{cleared:,} 个单元格")

    if options.drop_empty_columns:
        empty = [col for col in work.columns if work[col].isna().all()]
        if empty:
            work = work.drop(columns=empty)
            log.append(f"删除整列为空：{'、'.join(str(col) for col in empty)}")

    if options.drop_duplicates:
        removed = int(work.duplicated().sum())
        if removed:
            work = work.drop_duplicates(ignore_index=True)
            log.append(f"删除整行重复：{removed:,} 条")

    if options.fill_numeric != "none":
        filled = 0
        for col in work.select_dtypes(include="number").columns:
            missing = int(work[col].isna().sum())
            if not missing:
                continue
            value = work[col].median() if options.fill_numeric == "median" else 0
            if pd.isna(value):
                value = 0
            work[col] = work[col].fillna(value)
            filled += missing
        if filled:
            log.append(f"填充数值缺失：{filled:,} 个单元格")

    if options.fill_text != "none":
        filled = 0
        for col in work.select_dtypes(include=["object", "string"]).columns:
            missing = int(work[col].isna().sum())
            if not missing:
                continue
            work[col] = work[col].fillna("未填写")
            filled += missing
        if filled:
            log.append(f"填充文本缺失：{filled:,} 个单元格")

    work = work.reset_index(drop=True)
    if work.empty or work.shape[1] == 0:
        raise ValueError("清洗后没有可分析的数据，请调整清洗选项")
    after = _stats(work)
    return work, log, {
        "before": before,
        "after": after,
        "options": _describe(options),
    }


def apply_filters(frame, filters):
    """Apply category/date/range filters and return a reset-index copy."""
    work = frame
    log = []
    for item in filters:
        kind = item.get("kind")
        column = item.get("column")
        if column not in work:
            raise ValueError("筛选字段不存在")
        if kind == "category":
            values = [str(value) for value in item.get("values", [])]
            if not values:
                raise ValueError("分类筛选没有保留任何取值")
            mask = work[column].astype(str).isin(values)
            work = work[mask]
            log.append(f"{column} 保留 {len(values)} 个取值")
        elif kind == "date":
            dates = parse_dates(work[column])
            start = pd.Timestamp(item["start"]).normalize()
            end = pd.Timestamp(item["end"]).normalize()
            if start > end:
                raise ValueError("开始日期不能晚于结束日期")
            mask = dates.between(start, end)
            work = work[mask]
            log.append(f"{column} 介于 {start.date()} 与 {end.date()}")
        elif kind == "range":
            values = pd.to_numeric(work[column], errors="coerce")
            low, high = float(item["min"]), float(item["max"])
            if low > high:
                raise ValueError("数值下限不能大于上限")
            mask = values.between(low, high)
            work = work[mask]
            log.append(f"{column} 介于 {low:g} 与 {high:g}")
        else:
            raise ValueError("筛选条件无效")
    if work.empty:
        raise ValueError("筛选后没有可分析的数据，请放宽条件")
    return work.reset_index(drop=True), log
