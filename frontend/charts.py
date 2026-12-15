"""Plotly views for the evidence produced by the statistics tools."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

BLUE = "#285ae8"
CYAN = "#119d92"
INK = "#253455"
MUTED = "#657695"


def _compact(value):
    if value is None or not np.isfinite(value):
        return "—"
    if abs(value) >= 10_000:
        return f"{value / 10_000:.1f} 万"
    if float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.1f}"


def _base(figure, height=302):
    figure.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="white",
        plot_bgcolor="white",
        margin={"l": 16, "r": 16, "t": 8, "b": 12},
        font={"family": "Inter, Microsoft YaHei, sans-serif", "color": INK, "size": 13},
        showlegend=False,
        hoverlabel={"bgcolor": "white"},
    )
    figure.update_xaxes(gridcolor="#edf0f7", zerolinecolor="#dce2ee", automargin=True)
    figure.update_yaxes(gridcolor="#edf0f7", zerolinecolor="#dce2ee", automargin=True)
    return figure


def chart(tool, result, frame):
    if tool == "trend":
        points = result["points"]
        if not points:
            return _empty("没有可绘制的趋势点")
        changes = {item["x"]: item["mom"] for item in result.get("changes", [])}
        partial = (
            bool(result.get("last_date")) and not result.get("month_only")
            and not pd.Timestamp(result["last_date"]).is_month_end
        )
        series = points[:-1] if partial else points
        custom = []
        for index, point in enumerate(series):
            change = changes.get(point["x"])
            adjacent = index and (
                pd.Period(series[index - 1]["x"], "M") + 1 == pd.Period(point["x"], "M")
            )
            custom.append(f"环比 {change:+.1f}%" if adjacent and change is not None else "")
        figure = go.Figure(
            go.Scatter(
                x=[p["x"] for p in series],
                y=[p["y"] for p in series],
                mode="lines+markers",
                fill="tozeroy",
                fillcolor="rgba(40,90,232,.13)",
                line={"color": BLUE, "width": 3, "shape": "linear"},
                marker={"size": 8, "color": BLUE, "line": {"width": 1.5, "color": "white"}},
                customdata=custom,
                hovertemplate="%{x}<br>%{y:,.2f}<br>%{customdata}<extra></extra>",
            )
        )
        if partial:
            tail = points[-2:]
            figure.add_scatter(
                x=[p["x"] for p in tail], y=[p["y"] for p in tail],
                mode="lines+markers", line={"color": "#cd7416", "dash": "dot"},
                marker={"size": [0] * (len(tail) - 1) + [10], "symbol": "circle-open"},
                hoverinfo="skip",
            )
            figure.add_annotation(
                x=points[-1]["x"], y=points[-1]["y"], text="未满月",
                xanchor="right", yshift=16, showarrow=False, font={"color": "#99530b"},
                hovertext=f'截至 {result["last_date"]} · {points[-1]["y"]:,.2f}',
            )
        average = result.get("average")
        if average is not None:
            figure.add_hline(
                y=average,
                line={"color": MUTED, "width": 1, "dash": "dot"},
                annotation_text=f"全期均值 {_compact(average)}",
                annotation_position="top left",
                annotation_font={"size": 10, "color": MUTED},
            )
        figure.update_xaxes(type="category", tickangle=-30 if len(points) > 9 else 0, nticks=10)
        figure.update_yaxes(title=result["metric"], tickformat="~s")
    elif tool == "groups":
        points = list(reversed(result["points"]))
        if not points:
            return _empty("没有可绘制的分组")
        values = [p["y"] for p in points]
        figure = go.Figure(
            go.Bar(
                x=values,
                y=[p["x"] for p in points],
                orientation="h",
                marker={
                    "color": [CYAN] * (len(points) - 1) + [BLUE],
                    "cornerradius": 5,
                },
                text=[_compact(value) for value in values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{y}<br>%{x:,.2f}<extra></extra>",
            )
        )
        figure.update_xaxes(title=result["metric"], tickformat="~s")
        figure.update_yaxes(type="category")
    elif tool == "distribution":
        values = frame[result["metric"]].dropna().astype(float)
        if values.empty:
            return _empty("没有可绘制的分布")
        counts, bins = np.histogram(values, bins=min(16, max(6, int(np.sqrt(len(values))))))
        figure = go.Figure(
            go.Bar(
                x=(bins[:-1] + bins[1:]) / 2,
                y=counts,
                width=np.diff(bins),
                marker={"color": BLUE, "line": {"color": "white", "width": 1}},
                hovertemplate="区间中心 %{x:,.2f}<br>频数 %{y}<extra></extra>",
            )
        )
        for value, label, color, dash in (
            (result.get("mean"), "均值", "#e2574c", "dash"),
            (result.get("median"), "中位数", CYAN, "dot"),
        ):
            if value is not None:
                figure.add_vline(
                    x=value,
                    line={"color": color, "width": 1.5, "dash": dash},
                    annotation_text=f"{label} {_compact(value)}",
                    annotation_position="top",
                    annotation_font={"size": 10, "color": color},
                )
        figure.update_xaxes(title=result["metric"], tickformat="~s")
        figure.update_yaxes(title="频数")
    elif tool == "correlation":
        pairs = frame[[result["x"], result["y"]]].dropna()
        if pairs.empty:
            return _empty("没有可绘制的配对")
        x_all = pairs[result["x"]].to_numpy(dtype=float)
        y_all = pairs[result["y"]].to_numpy(dtype=float)
        if len(pairs) > 1200:
            pairs = pairs.sample(n=1200, random_state=42)
        figure = go.Figure(
            go.Scattergl(
                x=pairs[result["x"]],
                y=pairs[result["y"]],
                mode="markers",
                marker={"color": CYAN, "size": 7, "opacity": 0.62},
                hovertemplate=f"{result['x']} %{{x:,.2f}}<br>{result['y']} %{{y:,.2f}}<extra></extra>",
            )
        )
        if len(x_all) >= 2 and np.ptp(x_all) > 0:
            slope, intercept = np.polyfit(x_all, y_all, 1)
            x_line = np.array([x_all.min(), x_all.max()])
            figure.add_trace(
                go.Scatter(
                    x=x_line,
                    y=slope * x_line + intercept,
                    mode="lines",
                    line={"color": BLUE, "width": 2, "dash": "dash"},
                    hoverinfo="skip",
                )
            )
        r = result.get("r")
        if r is not None:
            figure.add_annotation(
                x=0.02,
                y=0.97,
                xref="paper",
                yref="paper",
                text=f"r = {r:.3f}",
                showarrow=False,
                font={"size": 13, "color": BLUE},
                bgcolor="rgba(255,255,255,.85)",
            )
        figure.update_xaxes(title=result["x"], tickformat="~s")
        figure.update_yaxes(title=result["y"], tickformat="~s")
    else:
        raise ValueError("未知图表类型")
    return _base(figure)


def _empty(message):
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 13, "color": MUTED},
    )
    figure.update_xaxes(visible=False)
    figure.update_yaxes(visible=False)
    return _base(figure, height=220)


def quality_chart(quality):
    """Horizontal missing-rate bars used by the data-health tab."""
    fields = [item for item in quality["fields"] if item["缺失率"] > 0]
    if not fields:
        return None
    fields = sorted(fields, key=lambda item: item["缺失率"], reverse=True)[:12]
    names = [item["字段"] for item in fields]
    rates = [item["缺失率"] for item in fields]
    colors = ["#e2574c" if rate >= 30 else "#e8a33d" if rate >= 5 else CYAN for rate in rates]
    figure = go.Figure(
        go.Bar(
            x=rates,
            y=names,
            orientation="h",
            marker={"color": colors, "cornerradius": 4},
            text=[f"{rate:.2f}%" for rate in rates],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>缺失率 %{x:.2f}%<extra></extra>",
        )
    )
    figure.update_xaxes(title="缺失率（%）", range=[0, max(5, max(rates) * 1.3)])
    figure.update_yaxes(type="category")
    return _base(figure, height=max(230, 30 * len(fields)))


def correlation_heatmap(result):
    """All-pairs Pearson matrix shown next to the scatter plot."""
    matrix = result.get("matrix") or {}
    columns = matrix.get("columns") or []
    values = matrix.get("values") or []
    if len(columns) < 2 or not values:
        return None
    z = [[np.nan if value is None else value for value in row] for row in values]
    text = [
        ["—" if value is None else f"{value:.2f}" for value in row]
        for row in values
    ]
    figure = go.Figure(
        go.Heatmap(
            z=z,
            x=columns,
            y=columns,
            zmin=-1,
            zmax=1,
            colorscale=[
                [0.0, "#2f6db3"],
                [0.25, "#9db8dc"],
                [0.5, "#f4f5f8"],
                [0.75, "#e8a9a0"],
                [1.0, "#b9322a"],
            ],
            text=text,
            texttemplate="%{text}",
            textfont={"size": 11},
            hovertemplate="%{y} × %{x}<br>r = %{z:.3f}<extra></extra>",
            colorbar={"title": "r", "thickness": 10, "len": 0.8},
        )
    )
    figure.update_layout(
        height=max(280, 46 * len(columns)),
        margin={"l": 10, "r": 10, "t": 10, "b": 10},
        paper_bgcolor="white",
        plot_bgcolor="white",
        font={"family": "Inter, Microsoft YaHei, sans-serif", "color": INK, "size": 11},
    )
    figure.update_xaxes(tickangle=-30)
    return figure
