"""Local styles for the Streamlit analysis workspace."""

CSS = """
<style>
:root{--ink:#182545;--muted:#596a86;--edge:#e1e7f3;--accent:#5f4adb}
.stApp{font-family:Inter,'Microsoft YaHei UI',sans-serif}
[data-testid=stHeader]{background:#f5f7fc}
[data-testid=stSidebar]{background:#fff;border-right:1px solid var(--edge)}
[data-testid=stSidebar] hr{margin:1.15rem 0}
[data-testid=stSidebar] .stButton button{width:100%}
[data-testid=stMainBlockContainer]{max-width:1500px;padding-top:3.45rem;padding-bottom:3rem}
[data-testid=stMarkdownContainer] p{letter-spacing:.005em}
[data-testid=stVerticalBlockBorderWrapper]{border-color:var(--edge)!important;background:#fff;border-radius:15px}
section[data-testid=stFileUploaderDropzone]{background:#f1f4fb;border:1px dashed #b9c5e4;border-radius:12px}
.dp-brand{display:flex;align-items:center;gap:10px;margin-bottom:16px;color:var(--ink);font-size:21px;font-weight:800}
.dp-mark{display:grid;place-items:center;width:34px;height:34px;border-radius:10px;background:#6554ec;color:white;font-size:20px}
.dp-hero{position:relative;overflow:hidden;background:radial-gradient(ellipse at 90% 30%,#403888 0%,transparent 54%),linear-gradient(118deg,#132249,#1c2a56 53%,#2e2b65);border-radius:19px;padding:24px 30px 27px;color:white;min-height:174px;isolation:isolate}
.dp-grid{z-index:-1;position:absolute;inset:0 0 0 50%;mask-image:linear-gradient(90deg,transparent,black);opacity:.52;background-image:linear-gradient(#c8c9ff24 1px,transparent 1px),linear-gradient(90deg,#c8c9ff24 1px,transparent 1px);background-size:24px 24px}
.dp-hero h1{font-family:Inter,'Microsoft YaHei UI',sans-serif;color:white;font-size:clamp(25px,3.7vw,42px);line-height:1.15;padding:0;margin:12px 0 8px;letter-spacing:-.04em;font-weight:800}
.dp-hero p{color:#d9e1ff;margin:0;font-size:14px}
.dp-status{display:inline-flex;align-items:center;gap:7px;background:#ffffff18;border:1px solid #ffffff29;color:#ebedff;border-radius:20px;padding:4px 10px;font-size:12px}
.dp-dot{height:7px;width:7px;border-radius:50%;background:#64e5c4}
.dp-route{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px;color:#dfe4ff;font-size:12px}
.dp-route span{background:#ffffff12;padding:5px 9px;border-radius:6px}
.dp-kpi{background:white;border:1px solid var(--edge);border-radius:13px;padding:14px 16px;min-height:91px;box-shadow:0 3px 12px #20346607}
.dp-kpi small{color:var(--muted);font-size:13px}
.dp-kpi strong{display:block;font-size:27px;color:var(--ink);font-weight:800;line-height:1.4}
.dp-kpi:first-letter{text-transform:uppercase}
.dp-summary{background:linear-gradient(120deg,#f4f2ff,#ffffff 62%);border:1px solid #ddd8fb;border-left:4px solid #6554ec;border-radius:13px;padding:14px 18px;margin:4px 0 14px}
.dp-summary small{color:#5b49c9;font-weight:700;font-size:12px;letter-spacing:.04em}
.dp-summary p{margin:5px 0 0;color:#2b3a5c;font-size:13.5px;line-height:1.65}
.dp-issue{background:white;border:1px solid var(--edge);border-left:4px solid #8a97b5;border-radius:11px;padding:11px 14px;margin-bottom:8px}
.dp-issue small{display:block;color:var(--muted);font-size:12px}
.dp-issue strong{display:block;color:var(--ink);font-size:14px;margin:3px 0}
.dp-issue p{margin:0;color:#46567a;font-size:12.5px}
.dp-issue.dp-level-高{border-left-color:#d64545}
.dp-issue.dp-level-中{border-left-color:#e0a13a}
.dp-issue.dp-level-低{border-left-color:#4f8fbb}
.dp-insight{background:white;border:1px solid var(--edge);border-left:3px solid #7864ef;border-radius:11px;padding:12px 13px;margin-bottom:8px}
.dp-insight small,.dp-sheet-note{color:var(--muted);font-size:12px}
.dp-ref{color:#4b36bd;background:#eeebff;border-radius:5px;padding:2px 6px;font-weight:700}
.dp-insight strong{display:block;margin:6px 0 4px;color:var(--ink);font-size:15px}
.dp-insight p{font-size:13px;color:#324462;margin:0 0 5px}
.dp-insight p:last-child{color:#5548bc;margin-bottom:0}
.dp-empty{display:grid;gap:6px;background:#f9faff;border:1px dashed #cfd8ee;border-radius:12px;padding:20px;color:#4c5e80}
.dp-empty strong{color:var(--ink)}
.stTabs [data-baseweb=tab-list]{gap:17px}
.stTabs [data-baseweb=tab]{font-weight:650;min-height:41px}
@media(max-width:740px){.dp-hero{padding:20px}.dp-kpi{padding:10px 11px}.dp-kpi strong{font-size:21px}}
.dp-digest,.dp-run{color:var(--ink);font-size:15px;margin:4px 0 12px}
.dp-digest>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:12px;margin-top:9px}
.dp-tile{--tone:#5343c3;--wash:#f1efff;border:1px solid var(--edge);border-radius:14px;padding:15px 18px;background:linear-gradient(115deg,var(--wash),white 94%);overflow-wrap:anywhere}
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
.dp-run li:after{content:"";position:absolute;left:0;top:0;border-radius:50%;width:12px;height:12px;background:#6452dc;box-shadow:0 0 0 3px #eeebff}
.dp-run .dp-ok:after{background:#118579;box-shadow:0 0 0 3px #dcf6f0}
.dp-run .dp-warn:after{background:#cc781d;box-shadow:0 0 0 3px #fff2d7}
.dp-run .dp-pending:after{background:white;border:3px solid #6452dc}
</style>
"""
