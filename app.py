"""Streamlit entrypoint for the DataPilot workspace."""

import json
from datetime import datetime
from hashlib import sha256
from html import escape

import pandas as pd
import streamlit as st

from config.settings import ROOT, Settings
from frontend.charts import chart, correlation_heatmap, quality_chart
from frontend.style import CSS, BRAND, banner, section
from frontend.execution import execution_flow, summary_cards
from services.files import excel_sheets, load_table
from services.prepare import PrepOptions, apply_filters, prepare
from services.reports import make_html, make_pdf
from tools.analysis import (
    AGGREGATIONS,
    GOALS,
    Selection,
    date_columns,
    numeric_columns,
    parse_dates,
    suggest,
)
from tools.qa import answer as qa_answer
from tools.qa import suggestions as qa_suggestions

SAMPLE = ROOT / "data" / "sample_sales.csv"
CHART_TITLES = {
    "trend": "月度趋势",
    "groups": "分组排名",
    "distribution": "指标分布",
    "correlation": "相关性散点",
}
st.set_page_config(page_title="DataPilot · 数据分析工作台", page_icon="◈", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def warm_backend():
    """Import the agent framework in the background during the first page view.

    The import is the slowest part of the first run and is not needed until
    「运行分析」 is pressed, so it happens off the script thread.
    """
    import threading

    def load():
        try:
            from agents.core import analyze  # noqa: F401
        except Exception:
            pass  # A real failure surfaces on the run itself with a clear message.

    threading.Thread(target=load, name="datapilot-warmup", daemon=True).start()
    return True


warm_backend()


@st.cache_data(show_spinner=False, max_entries=4)
def demo_table():
    return load_table(SAMPLE.name, SAMPLE.read_bytes())


def html(content):
    st.markdown(content, unsafe_allow_html=True)


MEMO_LIMIT = 32


def memo(key, factory):
    """Reuse a value across reruns while the inputs behind the key stay the same.

    Results live in the session instead of st.cache_data, so large tables are
    reused without pickling them on every rerun.
    """
    cache = st.session_state.setdefault("memo", {})
    if key not in cache:
        if len(cache) >= MEMO_LIMIT:
            cache.clear()
        cache[key] = factory()
    return cache[key]


def profile(frame, token):
    """Column roles and table counters, computed once per frame version."""

    def build():
        numbers = numeric_columns(frame)
        dates = date_columns(frame, numbers)
        return {
            "numbers": numbers,
            "dates": dates,
            "categories": [
                col
                for col in frame.columns
                if col not in numbers
                and col not in dates
                and 2 <= frame[col].nunique(dropna=True) <= 100
            ],
            "missing": int(frame.isna().to_numpy().sum()),
            "duplicates": int(frame.duplicated().sum()),
        }

    return memo(f"profile-{token}", build)


def _display(value, digits=2):
    if value is None or not pd.notna(value):
        return "—"
    return f"{float(value):,.{digits}f}"


def metric_cards(result):
    quality = result["evidence"]["quality"]["result"]
    cards = [
        ("数据质量", f'{quality["score"]:.1f} / 100'),
        ("数据行数", f'{quality["rows"]:,}'),
        ("缺失单元格", f'{quality["missing"]:,}'),
        ("整行重复", f'{quality["duplicate"]:,}'),
    ]
    distribution = result["evidence"].get("distribution")
    groups = result["evidence"].get("groups")
    trend = result["evidence"].get("trend")
    if distribution:
        cards.append(("主指标均值", _display(distribution["result"].get("mean"))))
    elif groups:
        cards.append(("分组数", f'{groups["result"]["total"]:,}'))
    elif trend:
        cards.append(("覆盖周期", f'{len(trend["result"]["points"]):,}'))
    metrics = "".join(
        f'<div><small>{label}</small><strong>{value}</strong></div>'
        for label, value in cards
    )
    html(f'<div class="dp-metrics">{metrics}</div>')


def select(label, columns, default, key):
    options = [None, *columns]
    return st.selectbox(
        label,
        options,
        options.index(default) if default in options else 0,
        format_func=lambda value: "不使用" if value is None else value,
        key=key,
    )


def build_record(filename, frame, selection, settings, online, dataset_id, prep_log, filter_log):
    # Kept lazy so the workspace opens even if the framework cannot import;
    # warm_backend() normally has this already loaded by the time it is needed.
    from agents.core import analyze

    live = st.empty()

    def show_progress(mode, trace):
        live.markdown(execution_flow(mode, trace), unsafe_allow_html=True)

    try:
        result = analyze(frame, selection, settings, online, progress=show_progress)
    finally:
        live.empty()
    result["meta"] = {
        "selection": {
            "goal": selection.goal,
            "metric": selection.metric,
            "group": selection.group,
            "date": selection.date,
            "secondary": selection.secondary,
            "aggregation": selection.aggregation,
        },
        "prep": prep_log,
        "filters": filter_log,
        "rows": len(frame),
    }
    figures = {}
    for name, item in result["evidence"].items():
        if name in CHART_TITLES:
            figures[name] = chart(name, item["result"], frame)
    return {
        "id": st.session_state.run_count + 1,
        "dataset": dataset_id,
        "filename": filename,
        "time": datetime.now().strftime("%H:%M:%S"),
        "goal": selection.goal,
        "selection": selection,
        "result": result,
        "figures": figures,
        "frame": frame,
        "prep_log": prep_log,
        "filter_log": filter_log,
        "html": make_html(filename, result).encode("utf-8"),
        "pdf": make_pdf(filename, result),
    }


def prepare_cached(frame, key, options):
    """Reuse the cleaned copy until the cleaning recipe or table changes."""
    cache = st.session_state.setdefault("prep", {})
    token = (key, options)
    if cache.get("token") != token:
        cache.update(token=token, value=prepare(frame, options))
    return cache["value"]


def apply_filters_cached(frame, key, filters):
    """Reuse the scoped copy until the cleaned table or the filters change."""
    cache = st.session_state.setdefault("scoped", {})
    token = (key, json.dumps(filters, default=str, ensure_ascii=False))
    if cache.get("token") != token:
        cache.update(token=token, value=apply_filters(frame, filters))
    return cache["value"]


def prep_controls(frame, key):
    with st.sidebar.expander("数据准备与清洗", expanded=False):
        st.caption("默认不改变原始数据。勾选后会记录在报告口径中。")
        options = PrepOptions(
            trim=st.checkbox("清理文本首尾空格", key=f"prep-trim-{key}"),
            blank_to_missing=st.checkbox("空白文本视为缺失", key=f"prep-blank-{key}"),
            drop_empty_columns=st.checkbox("删除整列为空的字段", key=f"prep-empty-{key}"),
            drop_duplicates=st.checkbox("删除整行重复", key=f"prep-dup-{key}"),
            fill_numeric=st.selectbox(
                "数值缺失填充",
                ["none", "median", "zero"],
                format_func=lambda value: {"none": "不填充", "median": "中位数", "zero": "0"}[value],
                key=f"prep-num-{key}",
            ),
            fill_text=st.selectbox(
                "文本缺失填充",
                ["none", "unknown"],
                format_func=lambda value: {"none": "不填充", "unknown": "未填写"}[value],
                key=f"prep-text-{key}",
            ),
        )
        try:
            cleaned, log, stats = prepare_cached(frame, key, options)
        except ValueError as exc:
            st.error(str(exc))
            return frame, [], {}, str(exc)
        after = stats["after"]
        st.caption(
            f'清洗后 {after["rows"]:,} 行、{after["cols"]} 列 · '
            f'缺失 {after["missing"]:,} · 重复 {after["duplicates"]:,}'
        )
        if log:
            st.caption(" · ".join(log))
        return cleaned, log, stats, ""


def filter_controls(frame, key, cache_key=None):
    with st.sidebar.expander("筛选分析范围", expanded=False):
        st.caption("只影响本次分析与报告，不修改原文件。")
        filters = []
        info = profile(frame, cache_key or key)
        numbers = info["numbers"]
        dates = info["dates"]
        categories = info["categories"]
        category = st.selectbox(
            "分类字段",
            [None, *categories],
            format_func=lambda value: "不使用" if value is None else value,
            key=f"filter-cat-{key}",
        )
        if category:
            values = sorted(frame[category].dropna().astype(str).unique())
            chosen = st.multiselect(
                "保留取值",
                values,
                default=values,
                key=f"filter-values-{key}-{category}",
            )
            if len(chosen) < len(values):
                filters.append({"kind": "category", "column": category, "values": chosen})

        date_column = st.selectbox(
            "时间范围字段",
            [None, *dates],
            format_func=lambda value: "不使用" if value is None else value,
            key=f"filter-date-{key}",
        )
        if date_column:
            parsed = parse_dates(frame[date_column]).dropna()
            if not parsed.empty:
                minimum, maximum = parsed.min().date(), parsed.max().date()
                start = st.date_input(
                    "开始日期",
                    minimum,
                    min_value=minimum,
                    max_value=maximum,
                    key=f"filter-start-{key}-{date_column}",
                )
                end = st.date_input(
                    "结束日期",
                    maximum,
                    min_value=minimum,
                    max_value=maximum,
                    key=f"filter-end-{key}-{date_column}",
                )
                if start != minimum or end != maximum:
                    filters.append(
                        {"kind": "date", "column": date_column, "start": start, "end": end}
                    )

        number_column = st.selectbox(
            "数值范围字段",
            [None, *numbers],
            format_func=lambda value: "不使用" if value is None else value,
            key=f"filter-number-{key}",
        )
        if number_column:
            low_value = float(frame[number_column].min())
            high_value = float(frame[number_column].max())
            low = st.number_input(
                "最小值",
                value=low_value,
                key=f"filter-low-{key}-{number_column}",
            )
            high = st.number_input(
                "最大值",
                value=high_value,
                key=f"filter-high-{key}-{number_column}",
            )
            if low > low_value or high < high_value:
                filters.append(
                    {
                        "kind": "range",
                        "column": number_column,
                        "min": low,
                        "max": high,
                    }
                )

        try:
            scoped, log = apply_filters_cached(frame, cache_key or key, filters)
        except ValueError as exc:
            st.error(str(exc))
            return frame, [], str(exc), filters
        st.caption(f"筛选后 {len(scoped):,} / {len(frame):,} 行")
        return scoped, log, "", filters


def render_insights(result):
    for insight in result["insights"]:
        ref, source, title, fact, action = (
            escape(insight[key]) for key in ("ref", "source", "title", "fact", "action")
        )
        html(
            f'<div class="dp-insight"><small><span class="dp-ref">{ref}</span>'
            f"　{source}</small><strong>{title}</strong><p>{fact}</p><p>{action}</p></div>"
        )


def render_overview(record):
    result = record["result"]
    plots, cards = st.columns([1.65, 1])
    with plots:
        if record["figures"]:
            labels = [CHART_TITLES[name] for name in record["figures"]]
            for tab, (name, figure) in zip(st.tabs(labels), record["figures"].items()):
                with tab:
                    with st.container(border=True):
                        st.plotly_chart(
                            figure,
                            use_container_width=True,
                            theme=None,
                            config={"displaylogo": False},
                            key=f'plot-{record["id"]}-{name}',
                        )
                        if name == "trend":
                            trend = result["evidence"][name]["result"]
                            end = pd.Timestamp(trend["last_date"])
                            if not trend["month_only"] and not end.is_month_end:
                                st.caption(
                                    f"橙色标记表示末月数据仅到 {end:%Y-%m-%d}，"
                                    "摘要环比已跳过该月。"
                                )
                        if name == "groups":
                            details = result["evidence"][name]["result"]
                            cr3 = details.get("cr3")
                            concentration = f"{cr3:.1f}%" if cr3 is not None else "—"
                            st.caption(
                                f'展示 {len(details["points"])} / {details["total"]} 个分组'
                                f" · 前三组集中度 {concentration}"
                            )
                        if name == "correlation":
                            st.caption("散点最多显示 1,200 对，相关系数使用全部有效配对。")
                            heat = correlation_heatmap(result["evidence"][name]["result"])
                            if heat is not None:
                                st.caption("数值字段相关矩阵")
                                st.plotly_chart(
                                    heat,
                                    use_container_width=True,
                                    theme=None,
                                    config={"displaylogo": False},
                                    key=f'heat-{record["id"]}',
                                )
        else:
            st.info("所选字段可进行质量诊断。选择数值字段即可生成统计图。")
    with cards:
        html('<div class="dp-title">证据与建议</div>')
        render_insights(result)


def render_health(record):
    result = record["result"]
    quality = result["evidence"]["quality"]["result"]
    st.caption("缺失率以当前分析范围的行数为分母。整行重复仅标记，后续统计保留原始观测。")
    issues = quality.get("issues") or []
    if issues:
        for issue in issues:
            level = escape(str(issue["级别"]))
            html(
                f'<div class="dp-issue dp-level-{level}"><small>{level}风险 · '
                f'{escape(str(issue["对象"]))}</small><strong>{escape(str(issue["问题"]))}'
                f"</strong><p>{escape(str(issue['说明']))}</p></div>"
            )
    else:
        st.success("当前范围没有发现需要提示的质量问题。")
    st.dataframe(
        pd.DataFrame(quality["fields"]),
        hide_index=True,
        use_container_width=True,
        column_config={
            "缺失率": st.column_config.NumberColumn("缺失率", format="%.2f%%"),
        },
    )
    figure = quality_chart(quality)
    if figure is not None:
        st.plotly_chart(
            figure,
            use_container_width=True,
            theme=None,
            config={"displaylogo": False},
            key=f'quality-{record["id"]}',
        )
    if record["prep_log"]:
        st.markdown("**数据准备记录**")
        st.write("；".join(record["prep_log"]))
    if record["filter_log"]:
        st.markdown("**分析范围筛选**")
        st.write("；".join(record["filter_log"]))


def render_detail(record):
    frame = record["frame"]
    result = record["result"]
    choice = st.radio(
        "查看范围",
        ["全部记录", "IQR 异常候选", "整行重复"],
        horizontal=True,
        key=f'detail-mode-{record["id"]}',
    )
    view = frame
    if choice == "IQR 异常候选":
        distribution = result["evidence"].get("distribution")
        if distribution:
            metric = distribution["result"]["metric"]
            values = frame[metric].dropna().astype(float)
            if len(values) >= 4:
                q1, q3 = values.quantile([0.25, 0.75])
                iqr = q3 - q1
                if iqr > 0:
                    mask = (values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)
                    view = frame.loc[values[mask].index]
        else:
            st.info("本次分析没有数值指标，无法计算 IQR 候选。")
    elif choice == "整行重复":
        view = frame[frame.duplicated(keep=False)]
    st.caption(f"当前视图 {len(view):,} 行 · 展示前 500 行")
    if view.empty:
        st.info("当前视图没有记录。")
    else:
        st.dataframe(view.head(500), hide_index=True, use_container_width=True, height=420)
    st.download_button(
        "下载当前视图 CSV",
        view.to_csv(index=False).encode("utf-8-sig"),
        "DataPilot-detail.csv",
        "text/csv",
        on_click="ignore",
        use_container_width=True,
        key=f'detail-download-{record["id"]}',
    )


def render_chat(record, settings):
    html('<div class="dp-title">你想进一步了解什么？</div>')
    st.caption("基于本次分析范围在本机计算。可比较月份、查询排名或检查异常，提问时可指定求和或平均。")
    history = st.session_state.chats.setdefault(record["id"], [])

    def ask(question):
        history.append({"role": "user", "text": question})
        try:
            answer = qa_answer(
                question, record["frame"], record["selection"], settings.top_k
            )
        except Exception as exc:
            answer = {
                "text": f"这次追问没有完成（{type(exc).__name__}）。可以换一种问法。",
                "note": "",
                "table": None,
                "chart": None,
            }
        history.append({"role": "assistant", **answer})

    if not history:
        chips = qa_suggestions(record["frame"], record["selection"], settings.top_k)
        columns = st.columns(2)
        for index, chip in enumerate(chips):
            if columns[index % 2].button(
                chip,
                key=f'chip-{record["id"]}-{index}',
                use_container_width=True,
            ):
                ask(chip)
                st.rerun()

    for index, message in enumerate(history):
        with st.chat_message(message["role"]):
            st.markdown(message["text"])
            if message.get("note"):
                st.caption(message["note"])
            table = message.get("table")
            if table is not None and len(table):
                st.dataframe(table, hide_index=True, use_container_width=True)
            spec = message.get("chart")
            if spec:
                figure = chart(
                    spec["tool"],
                    spec["result"],
                    message.get("frame", record["frame"]),
                )
                st.plotly_chart(
                    figure,
                    use_container_width=True,
                    theme=None,
                    config={"displaylogo": False},
                    key=f'qa-plot-{record["id"]}-{index}',
                )

    with st.form(f'qa-form-{record["id"]}', clear_on_submit=True):
        question = st.text_input(
            "追问",
            placeholder="例如：哪个区域销售额最高？6 月和 5 月对比呢？",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("提问", use_container_width=True)
    if submitted and question.strip():
        ask(question.strip())
        st.rerun()


def render_tools(record):
    result = record["result"]
    st.caption("按实际完成顺序显示。证据编号与洞察和报告中的编号一致。")
    rows = [
        {
            "工具": event["title"],
            "函数": event["tool"],
            "状态": event["status"],
            "证据": event["ref"] or "—",
            "耗时 (ms)": event["ms"],
        }
        for event in result["trace"]
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    if result["mode"] == "DashScope":
        st.caption(f'{result["model"]} · {token_usage(result)}')
    else:
        st.caption("本地规划：框架仍通过 MS-Agent 调度同一批工具，建议来自规则库。")


def render_export(record):
    html('<div class="dp-title">导出本次分析</div>')
    st.caption("报告含执行摘要、数据口径、图表、证据、复核建议、表格与工具调用记录。")
    left, right = st.columns(2)
    for column, fmt, hint, field in (
        (left, "HTML", "适合浏览器阅读，内嵌矢量图表", "html"),
        (right, "PDF", "固定分页，适合打印和答辩归档", "pdf"),
    ):
        with column:
            html(
                f'<div class="dp-format"><b>{fmt}</b><span>{hint}</span>'
                f'<small>{len(record[field]) / 1024:.1f} KB</small></div>'
            )
    left.download_button(
        "下载 HTML 报告",
        record["html"],
        "DataPilot-report.html",
        "text/html",
        use_container_width=True,
        on_click="ignore",
    )
    right.download_button(
        "下载 PDF 报告",
        record["pdf"],
        "DataPilot-report.pdf",
        "application/pdf",
        use_container_width=True,
        on_click="ignore",
    )


def token_usage(result):
    """Format the recorded usage for this analysis across all model rounds."""
    tokens = result["tokens"]
    incoming, outgoing = tokens["input"], tokens["output"]
    if not (incoming or outgoing):
        return "Token 用量暂不可用"
    return f"共 {incoming + outgoing:,} tokens（输入 {incoming:,} · 输出 {outgoing:,}）"


def render_record(record, settings):
    result = record["result"]
    if result["notice"]:
        st.warning(result["notice"])
    selection = record["selection"]
    detail = f'{record["filename"]}　·　{selection.goal}'
    if selection.metric:
        detail += f'　·　{selection.metric}（{AGGREGATIONS[selection.aggregation]}）'
    detail += f'　·　{result["mode"]}　·　{result["seconds"]:.2f} 秒'
    if result["mode"] == "DashScope":
        detail += f"　·　{token_usage(result)}"
    html(f'<div class="dp-title">分析结果 <small>任务 {record["id"]:02d} · {record["time"]}</small></div>')
    st.caption(detail)
    metric_cards(result)
    html(summary_cards(result["evidence"]))
    overview, health, detail_tab, chat, calls, export = st.tabs(
        ["分析看板", "数据体检", "明细数据", "追问", "工具调用", "报告导出"]
    )
    with overview:
        render_overview(record)
    with health:
        render_health(record)
    with detail_tab:
        render_detail(record)
    with chat:
        render_chat(record, settings)
    with calls:
        sources = [item["source"] for item in result["insights"]]
        model_count = sources.count("通义千问建议")
        mode = "本地重跑" if result["notice"] else result["mode"]
        html(execution_flow(mode, result["trace"], complete=True))
        st.caption(
            f"目标 · {selection.goal}　｜　模型建议 {model_count} 条　"
            f"规则建议 {len(sources) - model_count} 条　｜　总耗时 {result['seconds']:.2f} 秒"
        )
        render_tools(record)
    with export:
        render_export(record)


try:
    settings = Settings.load()
except ValueError as exc:
    st.error(f"配置无效。请按 README 检查 .env。{exc}")
    st.stop()

st.session_state.setdefault("archive", [])
st.session_state.setdefault("run_count", 0)
st.session_state.setdefault("active_record", None)
st.session_state.setdefault("chats", {})

with st.sidebar:
    html(BRAND)
    html(section("01", "数据来源"))
    source = st.radio(
        "数据来源", ["示例数据", "上传文件"], horizontal=True, label_visibility="collapsed"
    )
    upload = None
    if source == "上传文件":
        upload = st.file_uploader(
            "CSV / Excel", type=["csv", "xlsx"], help="上限 10 MB、50,000 行、60 列。"
        )
    else:
        st.caption("零售销售样例 · 区域、渠道与月度表现")
        st.download_button(
            "下载示例 CSV",
            SAMPLE.read_bytes(),
            SAMPLE.name,
            "text/csv",
            on_click="ignore",
            use_container_width=True,
        )

    st.divider()
    html(section("02", "分析模式"))
    mode = st.radio(
        "分析模式",
        ["本地规划", "通义千问"],
        horizontal=True,
        index=1 if settings.api_key and not upload and source == "示例数据" else 0,
        key=f"mode-{source}",
        label_visibility="collapsed",
    )
    online = mode == "通义千问"
    if online:
        st.caption("发送质量指标与汇总统计至 DashScope，原始行留在本机。")
        if not settings.api_key:
            st.warning("请在 .env 中填写 DASHSCOPE_API_KEY。")
    else:
        st.caption("通过 MS-Agent 调用工具，离线运行。")

    st.divider()
    html(section("03", "数据处理"))

has_result = bool(st.session_state.archive)
html(banner(online, bool(settings.api_key), has_result))
frame = None
filename = None
dataset_id = None
dataset_key = None
try:
    if source == "示例数据":
        frame = demo_table()
        filename = SAMPLE.name
        dataset_id = "sample"
    elif upload:
        content = upload.getvalue()
        filename = upload.name
        digest = sha256(content).hexdigest()
        sheet = 0
        if filename.lower().endswith(".xlsx"):
            sheet = st.sidebar.selectbox(
                "Excel 工作表", excel_sheets(content), key=f"sheet-{digest}"
            )
        frame = load_table(filename, content, sheet)
        dataset_id = f"{digest}-{sheet}"
    if dataset_id:
        dataset_key = sha256(dataset_id.encode()).hexdigest()[:16]
except ValueError as exc:
    st.error(str(exc))

work_frame = frame
prep_log = []
prep_stats = {}
filter_log = []
raw_filters = []
filter_error = ""
scope_id = None

if frame is None:
    st.sidebar.caption("选择数据后，可清洗和筛选分析范围。")
else:
    work_frame, prep_log, prep_stats, prep_error = prep_controls(frame, dataset_key)
    if prep_error:
        st.warning("数据准备未完成，已保留原始数据。")
    # Caches that depend on the cleaned table key on its actual shape, so
    # enabling a cleaning step invalidates them even though the dataset is the
    # same. Widget keys stay on dataset_key so the sidebar keeps user choices.
    after = prep_stats.get("after") or {}
    clean_key = "-".join(
        str(after.get(name, "")) for name in ("rows", "cols", "missing", "duplicates")
    )
    clean_key = f"{dataset_key}-{sha256(clean_key.encode()).hexdigest()[:8]}"
    scoped_frame, filter_log, filter_error, raw_filters = filter_controls(
        work_frame, dataset_key, clean_key
    )
    signature = sha256(
        json.dumps(
            {"prep": prep_stats.get("options", []), "filters": raw_filters},
            ensure_ascii=False,
            default=str,
        ).encode()
    ).hexdigest()[:10]
    scope_id = f"{dataset_id}-{signature}"
    if filter_error:
        st.warning("筛选条件无效，请调整侧边栏设置。")
    elif scoped_frame.empty:
        st.warning("当前筛选范围没有数据，请放宽条件。")

    info = profile(work_frame, clean_key)
    defaults = suggest(scoped_frame if not scoped_frame.empty else work_frame,
                       info["numbers"], info["dates"])
    numbers = info["numbers"]
    options = list(work_frame.columns)
    key = dataset_key
    with st.container(border=True, key="setup"):
        heading, action = st.columns([3, 1], vertical_alignment="center")
        with heading:
            kind = "XLSX" if filename.lower().endswith(".xlsx") else "CSV"
            html(f'<div class="dp-file"><span>{kind}</span>{escape(filename)}</div>')
            st.caption(
                f"{len(scoped_frame):,} / {len(work_frame):,} 行　·　{len(options)} 列"
                + (f"　·　已清洗" if prep_log else "")
                + (f"　·　已筛选" if filter_log else "")
            )
        with action:
            run = st.button(
                "运行分析",
                icon=":material/play_arrow:",
                type="primary",
                use_container_width=True,
                disabled=(
                    (online and not settings.api_key)
                    or bool(filter_error)
                    or scoped_frame.empty
                ),
            )
        controls = (
            st.expander("调整分析参数", icon=":material/tune:")
            if has_result else st.container()
        )
        with controls:
            first = st.columns(3)
            with first[0]:
                goal = st.selectbox("分析目标", list(GOALS), key=f"goal-{key}")
            with first[1]:
                metric = select("主指标", numbers, defaults.metric, f"metric-{key}")
            with first[2]:
                aggregation = st.selectbox(
                    "聚合方式",
                    list(AGGREGATIONS),
                    format_func=lambda value: AGGREGATIONS[value],
                    key=f"agg-{key}",
                )
            second = st.columns(3)
            with second[0]:
                group = select(
                    "分组维度",
                    [col for col in options if col != metric],
                    defaults.group,
                    f"group-{key}",
                )
            with second[1]:
                date_column = select("时间字段", options, defaults.date, f"date-{key}")
            with second[2]:
                secondary = select(
                    "第二指标",
                    [col for col in numbers if col != metric],
                    defaults.secondary,
                    f"other-{key}",
                )
            if has_result:
                st.caption("修改参数后，点击上方「运行分析」更新结果。")
                st.dataframe(scoped_frame.head(5), hide_index=True, use_container_width=True)
    if not has_result and not scoped_frame.empty:
        with st.container(border=True, key="preview"):
            preview = profile(scoped_frame, scope_id)
            html(
                '<div class="dp-preview"><b>数据预览</b>'
                f'<span>前 {min(len(scoped_frame), 12)} 行</span>'
                f'<small>缺失 {preview["missing"]:,} 个单元格　·　'
                f'重复 {preview["duplicates"]:,} 行</small></div>'
            )
            st.dataframe(scoped_frame.head(12), hide_index=True, use_container_width=True)
    selection = Selection(metric, group, date_column, secondary, goal, aggregation)
    if run:
        with st.spinner("正在调用分析工具并生成报告…"):
            try:
                record = build_record(
                    filename,
                    scoped_frame,
                    selection,
                    settings,
                    online,
                    scope_id,
                    prep_log,
                    filter_log,
                )
            except Exception as exc:
                st.error(f"本次分析未完成（{type(exc).__name__}）：{exc}")
            else:
                st.session_state.run_count = record["id"]
                st.session_state.archive = [*st.session_state.archive[-4:], record]
                st.session_state.active_record = record["id"]
                st.rerun()

record = next(
    (item for item in st.session_state.archive if item["id"] == st.session_state.active_record),
    None,
)
if record:
    if frame is None or scope_id != record["dataset"] or record["selection"] != selection:
        st.info("下方显示历史任务。当前数据或参数已改变，运行分析后即可更新。")
    render_record(record, settings)
elif frame is None:
    html(
        '<div class="dp-empty"><strong>从一张表开始分析</strong>'
        '<span>在侧栏上传 CSV 或 XLSX 文件，或切换到示例数据。</span>'
        '<small>最大 10 MB · 50,000 行 · 60 列</small></div>'
    )

with st.sidebar:
    st.divider()
    html(section("04", "最近任务"))
    if st.session_state.archive:
        for item in reversed(st.session_state.archive):
            if st.button(
                f'{item["time"]} · {item["goal"]}',
                type="primary" if item["id"] == st.session_state.active_record else "secondary",
                key=f'history-{item["id"]}',
                help=item["filename"],
            ):
                st.session_state.active_record = item["id"]
                st.rerun()
        if st.button("清空任务记录", type="tertiary"):
            st.session_state.archive = []
            st.session_state.active_record = None
            st.session_state.chats = {}
            st.session_state.memo = {}
            st.session_state.prep = {}
            st.session_state.scoped = {}
            st.rerun()
    else:
        st.caption("完成分析后，结果会保留在本次会话中。")
