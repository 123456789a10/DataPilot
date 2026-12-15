"""Shared visual language and compact layout helpers for the workspace."""

from urllib.parse import quote


BRAND = (
    '<div class="dp-brand"><i><em></em><em></em><em></em></i>DataPilot</div>'
)


def section(number, title):
    return f'<div class="dp-section"><span>{number}</span>{title}</div>'


def banner(online, configured, compact):
    mode = "本地规划"
    if online:
        mode = "通义千问 · 在线规划" if configured else "通义千问 · 待配置"
    size = " compact" if compact else ""
    return (
        f'<div class="dp-hero{size}"><div class="dp-status">{mode}</div>'
        '<h1>数据分析工作台</h1>'
        '<p>选择指标与范围，查看趋势、核对证据并导出报告。</p></div>'
    )


def _landscape():
    """An abstract contour mesh, independent of the user's uploaded data."""
    paths = "".join(
        f'<path d="M0 {145-i*2} C135 {180-i*4} 165 {-52+i*5} 300 {74+i*3} '
        f'S490 {-92+i*6} 640 {35+i*5}" stroke-opacity="{0.8-i*.018:.2f}"/>'
        for i in range(28)
    )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 180" '
        'preserveAspectRatio="none" fill="none" stroke="#86dfff">'
        + paths + '</svg>'
    )
    return "data:image/svg+xml," + quote(svg)


CSS = """
<style>
:root{--ink:#13274a;--muted:#586b87;--edge:#dce5f1;--accent:#285ae8}
.stApp{font-family:Inter,"Microsoft YaHei UI",sans-serif;color:var(--ink)}
[data-testid=stHeader]{background:transparent;height:2.8rem}
[data-testid=stMainBlockContainer]{max-width:1490px;padding:3.15rem clamp(20px,3.3vw,58px) 3rem}
[data-testid=stSidebar]{background:#fff;border-right:1px solid var(--edge)}
[data-testid=stSidebarUserContent]{padding:1rem 1.35rem 2rem}
[data-testid=stSidebar] hr{margin:.38rem 0;border-color:var(--edge)}
[data-testid=stSidebar] .stButton button{width:100%}
[data-testid=stSidebar] [data-testid=stVerticalBlock]{gap:.77rem}
[data-testid=stCaptionContainer] p{font-size:13px;color:var(--muted);line-height:1.6}
[data-testid=stWidgetLabel] p{color:#3a4c68;font-weight:550;font-size:13px}
[data-baseweb=select]>div,[data-baseweb=input]{border:1px solid #dbe4f0;background:#f9fbff;border-radius:9px}
[data-baseweb=select]>div:focus-within,[data-baseweb=input]:focus-within{border-color:var(--accent)}
[data-testid=stExpander] details,[data-testid=stForm]{background:white;border:1px solid var(--edge);border-radius:12px}
.stButton button,.stDownloadButton button,[data-testid=stFormSubmitButton] button{border-radius:9px;min-height:40px;border-color:#d8e2f2}
.stButton button[kind=primary]{background:var(--accent);border-color:var(--accent);box-shadow:0 3px 9px #164cc423}
.stButton button[kind=primary]:hover{background:#1647ca}
.stButton button[kind=primary]:disabled{opacity:.48}
.stDownloadButton button{color:#2553be;background:#f4f8ff}
.dp-brand,.dp-section,.dp-file,.dp-title,.dp-preview{display:flex;align-items:center;gap:10px;color:var(--ink);font-weight:700}
.dp-brand{font-size:24px;letter-spacing:-.8px;margin:0 0 18px}
.dp-brand i{display:flex;align-items:end;justify-content:center;gap:3px;background:linear-gradient(145deg,#447bfd,#1746cb);width:36px;height:36px;border-radius:11px;padding:8px;box-shadow:0 4px 10px #1a52bb26}
.dp-brand em{height:44%;background:white;width:4px;border-radius:3px;transform:skew(-12deg)}
.dp-brand em:nth-child(2){height:75%;background:#93f3ed}
.dp-brand em:last-child{height:100%}
.dp-section{font-size:15px}
.dp-section span,.dp-file span{font-size:11px;letter-spacing:.04em;padding:3px 6px;color:#2854bf;background:#eaf1ff;border-radius:6px}
.dp-hero{position:relative;overflow:hidden;isolation:isolate;padding:22px 30px 25px;border-radius:19px;color:white;background:linear-gradient(110deg,#0d2550 5%,#143d90 57%,#255fe4);margin-bottom:16px}
.dp-preview,.dp-section,.dp-title{padding-bottom:8px}
.dp-preview{padding-bottom:14px}
.dp-digest{padding:14px 0 10px}
.dp-format{margin-bottom:10px}
[data-testid=stSidebar] [data-testid=stButton] button{width:100%}
[data-testid=stSidebar] [data-testid=stSidebarHeader]{height:3rem}
.dp-hero:after{content:"";position:absolute;inset:0 -2px 0 34%;background:url("MESH") center/100% 100% no-repeat;mask-image:linear-gradient(90deg,transparent,#000 56%);z-index:-1}
.dp-hero h1{color:white;font:750 clamp(24px,2.5vw,36px)/1.25 "Microsoft YaHei",sans-serif;margin:10px 0 6px;padding:0}
.dp-hero p{color:#dceaff;font-size:14px;margin:0}
.dp-status{font-size:12px;display:inline-flex;align-items:center;gap:7px;border:1px solid #ffffff32;border-radius:20px;background:#ffffff14;padding:4px 10px}
.dp-status:before{content:"";width:7px;height:7px;background:#67ebd0;border-radius:50%}
.dp-hero.compact{padding:15px 24px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.dp-hero.compact h1{font-size:22px;margin:0;order:-1}
.dp-hero.compact p{display:none}
.st-key-setup,.st-key-preview,[data-testid=stVerticalBlockBorderWrapper]:has(>.st-key-setup),[data-testid=stVerticalBlockBorderWrapper]:has(>.st-key-preview){background:white;border-radius:16px;border-color:var(--edge)}
.dp-file{font-size:18px;overflow-wrap:anywhere}
.dp-file span{color:#087666;background:#daf7ef;padding:5px 8px}
.dp-preview{flex-wrap:wrap;font-size:16px}
.dp-preview span,.dp-title small{font-size:12px;font-weight:500;background:#eef3fb;color:#4b6284;border-radius:5px;padding:3px 8px}
.dp-preview small{margin-left:auto;color:var(--muted);font-size:13px;font-weight:400}
.dp-title{font-size:18px;flex-wrap:wrap}
.dp-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,124px),1fr));gap:14px 0;padding:16px 0;background:white;border:1px solid var(--edge);border-radius:14px}
.dp-metrics div{padding:0 16px;border-left:1px solid #e4ebf5;overflow-wrap:anywhere}
.dp-metrics div:first-child{border:0}
.dp-metrics small{display:block;color:var(--muted);font-size:13px}
.dp-metrics strong{display:block;font-size:clamp(17px,1.6vw,25px);margin-top:4px;font-variant-numeric:tabular-nums}
.dp-metrics div:first-child strong{color:#2157cd}
.dp-format,.dp-empty{display:grid;gap:9px;padding:22px;background:white;border:1px solid var(--edge);border-radius:14px;font-size:14px;color:var(--muted)}
.dp-format b,.dp-empty strong{color:#254fb1;font-size:20px}
.dp-empty{text-align:center;border:1px dashed #9fb5d5;padding:56px 18px}
.stTabs [data-baseweb=tab-list]{gap:20px}
.stTabs [data-baseweb=tab]{font-weight:600;min-height:43px}
.stTabs [data-baseweb=tab] p{font-size:15px}
[data-testid=stChatMessage]{background:white;border:1px solid var(--edge)}
@media(max-width:760px){
[data-testid=stMainBlockContainer]{padding:3rem 14px}
.dp-hero,.dp-hero.compact{padding:16px 18px;gap:8px}
.dp-hero:after{opacity:.36}
.dp-preview small{margin:0;width:100%}
.dp-metrics div{padding:0 12px}
.stTabs [data-baseweb=tab-list]{gap:14px}
}
.dp-issue{background:white;border:1px solid var(--edge);border-left:4px solid #8a97b5;border-radius:11px;padding:11px 14px;margin-bottom:8px}
.dp-issue small{display:block;color:var(--muted);font-size:12px}
.dp-issue strong{display:block;color:var(--ink);font-size:14px;margin:3px 0}
.dp-issue p{margin:0;color:#46567a;font-size:12.5px}
.dp-issue.dp-level-高{border-left-color:#d64545}
.dp-issue.dp-level-中{border-left-color:#e0a13a}
.dp-issue.dp-level-低{border-left-color:#4f8fbb}
.dp-insight{background:white;border:1px solid var(--edge);border-left:3px solid #7096ee;border-radius:11px;padding:12px 13px;margin-bottom:8px}
.dp-insight small,.dp-sheet-note{color:var(--muted);font-size:12px}
.dp-ref{color:#2353c5;background:#eaf1ff;border-radius:5px;padding:2px 6px;font-weight:700}
.dp-insight strong{display:block;margin:6px 0 4px;color:var(--ink);font-size:15px}
.dp-insight p{font-size:13px;color:#324462;margin:0 0 5px}
.dp-insight p:last-child{color:#2551ad;margin-bottom:0}
.dp-digest,.dp-run{color:var(--ink);font-size:15px;margin:0}
.dp-digest>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:12px;margin-top:9px}
.dp-tile{--tone:#2153c6;--wash:#eaf1ff;border:1px solid var(--edge);border-radius:14px;padding:15px 18px;background:linear-gradient(115deg,var(--wash),white 94%);overflow-wrap:anywhere}
.dp-teal{--tone:#087568;--wash:#e2f7f3}
.dp-amber{--tone:#99530b;--wash:#fff3df}
.dp-tile header{display:flex;justify-content:space-between;gap:8px;font-weight:600;font-size:13px}
.dp-tile span{color:var(--tone);font-size:12px;background:var(--wash);border-radius:5px;padding:2px 7px;align-self:start}
.dp-tile strong{display:block;color:var(--tone);font-size:24px;line-height:1.35;margin:5px 0}
.dp-tile small,.dp-run small{display:block;color:#50607c;font-size:12px}
.dp-run{background:white;border:1px solid var(--edge);border-radius:14px;padding:18px}
.dp-run ol{display:flex;flex-wrap:wrap;list-style:none;margin:14px 0 0;padding:0;gap:12px 0}
.dp-run ol li{flex:1 0 128px;position:relative;margin:0;padding:17px 6px 0 0;font-size:13px}
.dp-run li:before{content:"";position:absolute;top:5px;height:2px;left:0;right:0;background:#dbe3f4}
.dp-run li:last-child:before{display:none}
.dp-run li:after{content:"";position:absolute;left:0;top:0;border-radius:50%;width:12px;height:12px;background:#285ae8;box-shadow:0 0 0 3px #eaf1ff}
.dp-run .dp-ok:after{background:#118579;box-shadow:0 0 0 3px #dcf6f0}
.dp-run .dp-warn:after{background:#cc781d;box-shadow:0 0 0 3px #fff2d7}
.dp-run .dp-pending:after{background:white;border:3px solid #285ae8}
</style>
""".replace("MESH", _landscape())
