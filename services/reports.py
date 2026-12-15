"""Generate a standalone HTML report and a paginated Chinese PDF."""

from html import escape
from io import BytesIO

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from tools.analysis import AGGREGATIONS

VIOLET = "#5b49de"
INK = "#132344"
MUTED = "#51617f"
GRID = "#e3e8f4"


def _value(value):
    return "—" if value is None else f"{value:,.2f}"


def _metrics(quality):
    return [
        ("数据质量", f'{quality["score"]:.1f}/100'),
        ("数据行数", f'{quality["rows"]:,}'),
        ("缺失单元格", str(quality["missing"])),
        ("整行重复", str(quality["duplicate"])),
    ]


def _summary(result):
    quality = result["evidence"]["quality"]["result"]
    parts = [
        f"本次分析覆盖 {quality['rows']:,} 行、{quality['cols']} 列，"
        f"数据质量评分 {quality['score']:.1f}/100。"
    ]
    evidence = result["evidence"]
    if "trend" in evidence:
        result_values = evidence["trend"]["result"]
        points = [point for point in result_values.get("points", []) if point["y"] is not None]
        if points:
            peak = max(points, key=lambda point: point["y"])
            parts.append(
                f"时间趋势覆盖 {len(points)} 个周期，{peak['x']} 为峰值"
                f"（{peak['y']:,.2f}）。"
            )
    if "groups" in evidence:
        result_values = evidence["groups"]["result"]
        points = result_values.get("points") or []
        if points:
            lead = points[0]
            text = f"分组对比中「{lead['x']}」最高"
            if result_values.get("detail"):
                share = result_values["detail"][0].get("share")
                if share is not None:
                    text += f"，占 {share:.1f}%"
            parts.append(text + "。")
    if "distribution" in evidence:
        result_values = evidence["distribution"]["result"]
        if result_values.get("count") is not None:
            parts.append(f"IQR 标记 {result_values['count']:,} 个待核查点。")
    if "correlation" in evidence:
        result_values = evidence["correlation"]["result"]
        parts.append(f"主指标与第二指标的皮尔逊相关系数为 {result_values['r']:.3f}。")
    return "".join(parts)


def _meta_rows(result):
    meta = result.get("meta") or {}
    selection = meta.get("selection") or {}
    rows = []
    if selection:
        rows.extend(
            [
                ("分析目标", selection.get("goal", "综合概览")),
                ("主指标", selection.get("metric") or "未选择"),
                ("聚合方式", AGGREGATIONS.get(selection.get("aggregation", "sum"), "求和")),
                ("分组维度", selection.get("group") or "未选择"),
                ("时间字段", selection.get("date") or "未选择"),
                ("第二指标", selection.get("secondary") or "未选择"),
            ]
        )
    if meta.get("prep"):
        rows.append(("数据准备", "；".join(meta["prep"])))
    if meta.get("filters"):
        rows.append(("分析范围", "；".join(meta["filters"])))
    if meta.get("rows") is not None:
        rows.append(("分析行数", f'{int(meta["rows"]):,}'))
    return rows


def _sections(result):
    for name, item in result["evidence"].items():
        values = item["result"]
        if name == "quality":
            yield_rows = [
                [row["字段"], row["类型"], row["缺失"], f'{row["缺失率"]:.2f}%']
                for row in values["fields"]
            ]
            headers = ["字段", "类型", "缺失", "缺失率"]
        elif name == "trend":
            changes = {row["x"]: row["mom"] for row in values.get("changes", [])}
            yield_rows = [
                [
                    point["x"],
                    _value(point["y"]),
                    "—" if changes.get(point["x"]) is None else f'{changes[point["x"]]:+.1f}%',
                ]
                for point in values["points"]
            ]
            headers = ["月份", "月合计", "环比"]
        elif name == "groups":
            detail = values.get("detail")
            if detail:
                yield_rows = [
                    [
                        row["x"],
                        _value(row["y"]),
                        "—" if row["share"] is None else f'{row["share"]:.1f}%',
                        row["count"],
                    ]
                    for row in detail
                ]
                headers = ["分组", "组内合计", "占比", "记录数"]
            else:
                yield_rows = [[point["x"], _value(point["y"])] for point in values["points"]]
                headers = ["分组", "组内合计"]
        elif name == "distribution":
            yield_rows = [[row["数据行"], _value(row["数值"])] for row in values["examples"]]
            headers = ["数据行（不含表头）", "记录值"]
        else:
            continue
        if yield_rows:
            yield item["title"], headers, yield_rows


def _svg_line(points, width=760, height=210):
    points = [point for point in points if point.get("y") is not None]
    if len(points) < 2:
        return ""
    left, right, top, bottom = 58, 16, 16, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    values = [float(point["y"]) for point in points]
    low, high = min(values), max(values)
    if high == low:
        high = low + 1
    span = high - low

    def y_of(value):
        return top + plot_h - (float(value) - low) / span * plot_h

    def x_of(index):
        return left + plot_w * index / (len(points) - 1)

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'style="width:100%;height:auto;font-family:Inter,Microsoft YaHei,sans-serif">'
    ]
    for tick in range(5):
        value = low + span * tick / 4
        y = y_of(value)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{y + 3:.1f}" text-anchor="end" font-size="10" '
            f'fill="{MUTED}">{value:,.0f}</text>'
        )
    line = " ".join(f"{x_of(index):.1f},{y_of(value):.1f}" for index, value in enumerate(values))
    area = f"{left},{top + plot_h} " + line + f" {left + plot_w},{top + plot_h}"
    parts.append(f'<polygon points="{area}" fill="#6654e9" opacity="0.10"/>')
    parts.append(
        f'<polyline points="{line}" fill="none" stroke="{VIOLET}" stroke-width="2.6" '
        f'stroke-linejoin="round" stroke-linecap="round"/>'
    )
    stride = max(1, len(points) // 6)
    for index, point in enumerate(points):
        cx, cy = x_of(index), y_of(point["y"])
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.4" fill="{VIOLET}" '
            f'stroke="white" stroke-width="1.2"><title>{escape(str(point["x"]))}: '
            f'{float(point["y"]):,.2f}</title></circle>'
        )
        if index % stride == 0 or index == len(points) - 1:
            parts.append(
                f'<text x="{cx:.1f}" y="{height - 8}" text-anchor="middle" font-size="9" '
                f'fill="{MUTED}">{escape(str(point["x"]))}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def _svg_bars(points, width=760, height=None):
    points = [point for point in points if point.get("y") is not None][:8]
    if not points:
        return ""
    height = height or max(150, 34 * len(points) + 24)
    left, right, top = 118, 78, 12
    plot_w = width - left - right
    row_h = (height - top - 8) / len(points)
    high = max(float(point["y"]) for point in points)
    span = high if high else 1
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'style="width:100%;height:auto;font-family:Inter,Microsoft YaHei,sans-serif">'
    ]
    for index, point in enumerate(points):
        value = float(point["y"])
        bar_w = max(2.0, plot_w * value / span)
        y = top + index * row_h
        bar_h = row_h * 0.56
        color = VIOLET if index == 0 else "#05aeab"
        parts.append(
            f'<text x="{left - 10}" y="{y + bar_h * 0.72 + 2:.1f}" text-anchor="end" '
            f'font-size="11" fill="{INK}">{escape(str(point["x"]))[:14]}</text>'
        )
        parts.append(
            f'<rect x="{left}" y="{y + 2:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="{color}"><title>{escape(str(point["x"]))}: {value:,.2f}</title></rect>'
        )
        parts.append(
            f'<text x="{left + bar_w + 8:.1f}" y="{y + bar_h * 0.72 + 2:.1f}" font-size="10" '
            f'fill="{MUTED}">{value:,.0f}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _html_charts(result):
    evidence = result["evidence"]
    blocks = []
    if "trend" in evidence:
        svg = _svg_line(evidence["trend"]["result"]["points"])
        if svg:
            blocks.append(f'<section class="chart"><h2>时间趋势</h2>{svg}</section>')
    if "groups" in evidence:
        svg = _svg_bars(evidence["groups"]["result"]["points"])
        if svg:
            blocks.append(f'<section class="chart"><h2>分组对比</h2>{svg}</section>')
    return "".join(blocks)


def _html_issues(result):
    issues = result["evidence"]["quality"]["result"].get("issues") or []
    if not issues:
        return ""
    items = "".join(
        f'<li><b class="level-{escape(str(issue["级别"]))}">{escape(str(issue["级别"]))}</b> '
        f'<strong>{escape(str(issue["对象"]))}</strong> · {escape(str(issue["问题"]))}'
        f'<span>{escape(str(issue["说明"]))}</span></li>'
        for issue in issues
    )
    return f'<section class="issues"><h2>质量提示</h2><ul>{items}</ul></section>'


def make_html(filename, result):
    esc = lambda value: escape(str(value))
    quality = result["evidence"]["quality"]["result"]
    cards = "".join(
        f"<div><small>{label}</small><strong>{value}</strong></div>"
        for label, value in _metrics(quality)
    )
    insights = "".join(
        f'<article><small>{esc(i["ref"])} · {esc(i["source"])}</small><h3>{esc(i["title"])}</h3>'
        f'<p>{esc(i["fact"])}</p><p class="action">{esc(i["action"])}</p></article>'
        for i in result["insights"]
    )
    meta = _meta_rows(result)
    meta_html = ""
    if meta:
        cells = "".join(
            f"<tr><th>{esc(label)}</th><td>{esc(value)}</td></tr>" for label, value in meta
        )
        meta_html = f'<section class="meta"><h2>分析口径</h2><table>{cells}</table></section>'
    tables = []
    for title, headers, rows in _sections(result):
        head = "".join(f"<th>{esc(value)}</th>" for value in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{esc(value)}</td>" for value in row) + "</tr>" for row in rows
        )
        tables.append(
            f"<h2>{esc(title)}</h2><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        )
    traces = "".join(
        f'<li>{esc(t["title"])} · {esc(t["status"])} · {esc(t["ref"] or "—")} · {t["ms"]} ms</li>'
        for t in result["trace"]
    )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DataPilot 分析报告</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f4fb;color:#132344;font:15px/1.7 Inter,'Microsoft YaHei',sans-serif}}
main{{max-width:950px;margin:36px auto;padding:0 22px}}header{{padding:36px;background:linear-gradient(110deg,#14234a,#3c347e);color:#fff;border-radius:16px}}
h1{{font-size:34px;margin:8px 0}}h2{{font-size:21px;margin:32px 0 13px}}h3,p{{margin:6px 0}}
small{{color:#5c6a88}}header small{{color:#c4cbff}}.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:18px}}
.kpis div,article,table,.summary,.chart,.issues{{background:white;border:1px solid #e0e5f1;border-radius:12px}}
.kpis div,article{{padding:15px 18px}}strong{{display:block;font-size:25px}}
.summary{{padding:18px 20px;margin:18px 0;border-left:4px solid #6654e9}}.summary p{{margin:6px 0 0}}
.insights{{display:grid;grid-template-columns:repeat(2,1fr);gap:11px}}.action{{color:#5144be}}
table{{width:100%;border-spacing:0;overflow:hidden}}td,th{{text-align:left;padding:8px 14px;border-bottom:1px solid #ecf0f8;overflow-wrap:anywhere}}
th{{background:#eaeafa}}.meta th{{width:120px;white-space:nowrap}}
.chart{{padding:12px 18px 18px;margin:16px 0}}.chart h2{{margin:8px 0 4px}}.chart svg{{display:block}}
.issues{{padding:8px 18px 18px;margin:16px 0}}.issues ul{{margin:0;padding-left:18px}}.issues li{{margin:8px 0}}
.issues span{{display:block;color:#51617f;font-size:13px}}.level-高{{color:#b9322a}}.level-中{{color:#a86812}}.level-低{{color:#2f6d8f}}
footer{{margin:28px 0;color:#596782}}@media(max-width:680px){{.kpis,.insights{{grid-template-columns:repeat(2,1fr)}}}}
@media print{{body{{background:#fff}}main{{margin:0;max-width:none}}header{{color:#132344;background:#eef0fb}}header small{{color:#51617f}}article{{break-inside:avoid}}thead{{display:table-header-group}}}}
</style></head><body><main><header><small>DATAPILOT / 数据分析工作台</small>
<h1>数据分析报告</h1><div>{esc(filename)} · {esc(result["mode"])} · {result["seconds"]:.2f} s</div></header>
<div class="kpis">{cards}</div><section class="summary"><small>执行摘要</small><p>{esc(_summary(result))}</p></section>
{meta_html}<h2>分析洞察</h2><div class="insights">{insights}</div>
{_html_charts(result)}{_html_issues(result)}{"".join(tables)}<h2>工具调用记录</h2><ul>{traces}</ul>
<footer>DataPilot · 证据编号对应本次真实工具输出。重复行只标记，保留在统计口径中。</footer></main></body></html>"""


def _pdf_line(points, width=482, height=150):
    points = [point for point in points if point.get("y") is not None]
    if len(points) < 2:
        return None
    left, right, top, bottom = 44, 12, 10, 24
    plot_w, plot_h = width - left - right, height - top - bottom
    values = [float(point["y"]) for point in points]
    low, high = min(values), max(values)
    if high == low:
        high = low + 1
    span = high - low

    def y_of(value):
        return bottom + (float(value) - low) / span * plot_h

    def x_of(index):
        return left + plot_w * index / (len(points) - 1)

    drawing = Drawing(width, height)
    for tick in range(5):
        value = low + span * tick / 4
        y = y_of(value)
        drawing.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor(GRID)))
        drawing.add(
            String(
                left - 5,
                y - 2.5,
                f"{value:,.0f}",
                fontName="STSong-Light",
                fontSize=6.5,
                fillColor=colors.HexColor(MUTED),
                textAnchor="end",
            )
        )
    for index in range(len(points) - 1):
        drawing.add(
            Line(
                x_of(index),
                y_of(values[index]),
                x_of(index + 1),
                y_of(values[index + 1]),
                strokeColor=colors.HexColor(VIOLET),
                strokeWidth=2,
            )
        )
    for index, value in enumerate(values):
        drawing.add(
            Circle(
                x_of(index),
                y_of(value),
                2.4,
                fillColor=colors.HexColor(VIOLET),
                strokeColor=colors.white,
                strokeWidth=0.8,
            )
        )
    stride = max(1, len(points) // 5)
    for index, point in enumerate(points):
        if index % stride == 0 or index == len(points) - 1:
            drawing.add(
                String(
                    x_of(index),
                    4,
                    str(point["x"])[:10],
                    fontName="STSong-Light",
                    fontSize=6.5,
                    fillColor=colors.HexColor(MUTED),
                    textAnchor="middle",
                )
            )
    return drawing


def _pdf_bars(points, width=482):
    points = [point for point in points if point.get("y") is not None][:8]
    if not points:
        return None
    row_h = 18
    height = row_h * len(points) + 12
    left, right, top = 92, 48, 4
    plot_w = width - left - right
    high = max(float(point["y"]) for point in points) or 1
    drawing = Drawing(width, height)
    for index, point in enumerate(points):
        value = float(point["y"])
        y = height - top - (index + 1) * row_h
        bar_w = max(1.5, plot_w * value / high)
        drawing.add(
            String(
                left - 5,
                y + 4,
                str(point["x"])[:12],
                fontName="STSong-Light",
                fontSize=7,
                fillColor=colors.HexColor(INK),
                textAnchor="end",
            )
        )
        drawing.add(
            Rect(
                left,
                y,
                bar_w,
                row_h * 0.62,
                fillColor=colors.HexColor(VIOLET if index == 0 else "#05aeab"),
                strokeColor=None,
            )
        )
        drawing.add(
            String(
                left + bar_w + 4,
                y + 4,
                f"{value:,.0f}",
                fontName="STSong-Light",
                fontSize=6.5,
                fillColor=colors.HexColor(MUTED),
            )
        )
    return drawing


def make_pdf(filename, result):
    registerFont(UnicodeCIDFont("STSong-Light"))
    ink = colors.HexColor(INK)
    muted = colors.HexColor(MUTED)
    violet = colors.HexColor(VIOLET)
    styles = {
        "h1": ParagraphStyle("h1", fontName="STSong-Light", fontSize=29, leading=37, textColor=ink),
        "h2": ParagraphStyle("h2", fontName="STSong-Light", fontSize=16, leading=23, textColor=ink),
        "body": ParagraphStyle(
            "body", fontName="STSong-Light", fontSize=10, leading=16, textColor=ink, wordWrap="CJK"
        ),
        "small": ParagraphStyle(
            "small",
            fontName="STSong-Light",
            fontSize=9,
            leading=14,
            textColor=muted,
            wordWrap="CJK",
        ),
        "stat": ParagraphStyle(
            "stat",
            fontName="STSong-Light",
            fontSize=12,
            leading=18,
            textColor=violet,
            alignment=TA_CENTER,
        ),
    }

    def paragraph(value, style="body"):
        return Paragraph(escape(str(value)), styles[style])

    def page(canvas, document):
        canvas.setStrokeColor(colors.HexColor("#dfe5f1"))
        canvas.line(19 * mm, 16 * mm, 191 * mm, 16 * mm)
        canvas.setFont("STSong-Light", 9)
        canvas.setFillColor(muted)
        canvas.drawString(19 * mm, 11 * mm, "DataPilot | 数据分析工作台")
        canvas.drawRightString(191 * mm, 11 * mm, f"第 {document.page} 页")

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=(210 * mm, 297 * mm),
        leftMargin=19 * mm,
        rightMargin=19 * mm,
        topMargin=18 * mm,
        bottomMargin=23 * mm,
        title="DataPilot 数据分析报告",
    )
    story = [
        paragraph("DATAPILOT / 分析归档", "small"),
        paragraph("数据分析报告", "h1"),
        paragraph(f'{filename} · {result["mode"]} · {result["seconds"]:.2f} s', "small"),
        Spacer(1, 4 * mm),
    ]
    quality = result["evidence"]["quality"]["result"]
    kpis = Table(
        [[paragraph(f"{label}  {value}", "stat") for label, value in _metrics(quality)]],
        colWidths=[42 * mm] * 4,
    )
    kpis.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eeecff")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.extend(
        [
            kpis,
            Spacer(1, 4 * mm),
            paragraph("执行摘要", "h2"),
            paragraph(_summary(result)),
            Spacer(1, 3 * mm),
        ]
    )
    meta = _meta_rows(result)
    if meta:
        meta_table = Table(
            [[paragraph(label, "small"), paragraph(value)] for label, value in meta],
            colWidths=[32 * mm, 140 * mm],
        )
        meta_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(GRID)),
                ]
            )
        )
        heading = paragraph("分析口径", "h2")
        heading.keepWithNext = True
        story.extend([heading, meta_table, Spacer(1, 3 * mm)])
    story.append(paragraph("分析洞察", "h2"))
    for item in result["insights"]:
        story.append(
            KeepTogether(
                [
                    paragraph(" · ".join([item["ref"], item["title"], item["source"]]), "small"),
                    paragraph(item["fact"]),
                    paragraph(item["action"], "small"),
                    Spacer(1, 3 * mm),
                ]
            )
        )
    charts = []
    if "trend" in result["evidence"]:
        drawing = _pdf_line(result["evidence"]["trend"]["result"]["points"])
        if drawing is not None:
            charts.append(("时间趋势", drawing))
    if "groups" in result["evidence"]:
        drawing = _pdf_bars(result["evidence"]["groups"]["result"]["points"])
        if drawing is not None:
            charts.append(("分组对比", drawing))
    for title, drawing in charts:
        heading = paragraph(title, "h2")
        heading.keepWithNext = True
        story.extend([heading, drawing, Spacer(1, 3 * mm)])
    for title, headers, rows in _sections(result):
        width = 168 / max(len(headers), 1)
        table = Table(
            [[paragraph(value) for value in headers]]
            + [[paragraph(value, "small") for value in row] for row in rows],
            colWidths=[width * mm] * len(headers),
            repeatRows=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeecff")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f5f7fc")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        heading = paragraph(title, "h2")
        heading.keepWithNext = True
        story.extend([Spacer(1, 4 * mm), heading, table])
    issues = result["evidence"]["quality"]["result"].get("issues") or []
    if issues:
        story.extend([Spacer(1, 4 * mm), paragraph("质量提示", "h2")])
        for issue in issues:
            story.append(
                paragraph(
                    f'{issue["级别"]} · {issue["对象"]} · {issue["问题"]}：{issue["说明"]}',
                    "small",
                )
            )
    story.extend([Spacer(1, 4 * mm), paragraph("工具调用记录", "h2")])
    for event in result["trace"]:
        story.append(
            paragraph(
                f'{event["title"]} · {event["status"]} · {event["ref"] or "—"} · {event["ms"]} ms',
                "small",
            )
        )
    document.build(story, onFirstPage=page, onLaterPages=page)
    return buffer.getvalue()
