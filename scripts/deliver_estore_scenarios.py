#!/usr/bin/env python3
"""Bespoke V2 multi-format deliverables for estore-skill scenarios (`compare`, `crossborder`, and standard DOCX).

Generates synchronized institutional deliverables with zero cross-skill imports:
  1. Flagship Dual-Mode HTML (Interactive Board + offline ECharts SVG + native @media print A4/PDF)
  2. Multi-Sheet Excel Workbook (.xlsx, 6 sheets)
  3. Editable Word Report (.docx) with navy institutional cover & 2x Retina figures
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

import html
import io
import json
import math
import pathlib
import re
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from estore_scenarios import get_scenario_meta, resolve_scenario_mode
from static_charts import embed_static_charts
from v2_visual_kit import (
    DOMAIN_GLOSSARY,
    V2_ENHANCE_CSS,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    sanitize_scope_copy,
)

# --------------------------------------------------------------------------- #
# Scenario Glossaries
# --------------------------------------------------------------------------- #

SCENARIO_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "compare": [
        ("国内外网店概况", "公开渠道按境内与境外维度登记的企业网店总数、覆盖平台与商品总数，反映集团母公司层面的海内外线上覆盖广度。"),
        ("在营 / 已下线店铺审计", "依据公开网店存续状态标识严格拆分当前仍在运营的「在营」店铺与已关停/失效的「已下线」店铺，并推算历史闭店率以识别渠道收缩或整合周期。"),
        ("开店年限与线上沉淀", "以店铺公开开店日期或产品画像最早开店日期计算至报告日的运营时长，用于衡量品牌在线上主流平台的长期经营深度。"),
        ("电商渠道六项相对指标", "对全球网店规模、海外出海占比、SKU商品广度、店铺口碑评分、店铺在营率与商标类别覆盖六项指标按对标组最高值归一化对照（评分与在营率按百分制直映）。"),
        ("商标类别覆盖率", "国际商标分类（尼斯分类）共 45 个大类；核心消费电子/电商企业通常重点保护第 9、35、38、42、11、12 类，覆盖率为已覆盖类别数除以45。"),
        ("渠道类型与电商平台区分", "将「直播店」等新型流量形态与天猫、京东、1688、亚马逊、速卖通等标准电商平台分列呈现，避免混淆平台覆盖数量口径。"),
    ],
    "crossborder": [
        ("境内和境外店铺占比", "以国内外网店概况返回的境内与境外网店数量分别计算占比（推算），直观反映企业母体层面的出海渠道比重。"),
        ("各开店年份的在营和下线店铺", "按店铺开店年份分组统计在营与已下线数量，列出各开店年份的店铺经营状态。"),
        ("品牌变体归一化", "自动清洗原始品牌清单中的中英文大小写与占位词冗余，归并为主品牌及细分产品子品牌矩阵。"),
        ("商标类别覆盖与争议状态", "全景核查企业在尼斯分类 1–45 类的布局完整度与缺失类别，并重点标记处于「驳回复审中」「撤销/无效宣告审查中」「商标异议中」的商标记录。"),
        ("持股比例精度纪律", "集团对外投资子公司持股比例严格保留公开工商原始有效精度（如 70.00059999%），不作固定小数舍入或补零。"),
        ("境外主体经营的店铺", "本审计基于境内主体公开登记数据；若企业通过海外本地法人主体独立运营亚马逊或品牌独立站，建议结合海外主体工商与商标信息联合复核。"),
    ],
}

# --------------------------------------------------------------------------- #
# Shared HTML Utilities & Shell
# --------------------------------------------------------------------------- #

_SCENARIO_INTERACTIVE_JS = r"""
function filterScenTable(inputId, bodyId, sel1Id, sel1Col, sel2Id, sel2Col){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var v1 = (sel1Id && document.getElementById(sel1Id)) ? document.getElementById(sel1Id).value : '';
  var v2 = (sel2Id && document.getElementById(sel2Id)) ? document.getElementById(sel2Id).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var ok1 = !v1 || (tr.children[sel1Col] && tr.children[sel1Col].textContent.trim().indexOf(v1) >= 0);
    var ok2 = !v2 || (tr.children[sel2Col] && tr.children[sel2Col].textContent.trim().indexOf(v2) >= 0);
    var vis = okQ && ok1 && ok2;
    tr.style.display = vis ? '' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function exportTableCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.style.display === 'none') return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _sec_head(num_label: str, title: str, subtitle: str = "", badge: str = "") -> str:
    sub_html = f'<p class="bv-sec-sub">{_esc(subtitle)}</p>' if subtitle else ""
    bdg_html = f'<span class="v2-badge">{_esc(badge)}</span>' if badge else ""
    return (
        '<div class="bv-sec-head"><div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num_label)}</span><h2 class="bv-sec-h2">{_esc(title)}</h2></div>'
        f'{sub_html}'
        f'</div>{bdg_html}</div>'
    )


def _chart_card(title: str, subtitle: str, spec: Mapping[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">矢量图表</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _exec_strip(cards: Sequence[Mapping[str, Any]], gen_date: str, pill: str) -> str:
    ec_html = "".join(
        f'<article class="exec-card tone-{_esc(c.get("tone") or "navy")}">'
        f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag") or "主要发现")}</span>'
        f'<strong class="exec-title">{_esc(c.get("title") or "")}</strong></div>'
        f'<div class="exec-body">{highlight_conclusion_html(c.get("body") or "")}</div>'
        '</article>'
        for c in cards[:4]
    )
    return (
        '<section class="exec-strip" id="v2-exec">'
        '<div class="exec-strip-head">'
        f'<span class="exec-strip-pill">{_esc(pill)}</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_date)} ｜ 多维度公开数据交叉核验</span>'
        '</div>'
        f'<div class="exec-grid">{ec_html}</div>'
        '</section>'
    )


def _caliber_bento_section(sec_num: str, cf: Mapping[str, Any]) -> str:
    pts = [str(p).strip() for p in (cf.get("attention_points") or []) if str(p or "").strip()]
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(pts, start=1)
    )
    attn_html = (
        f'<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div><div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ""
    )
    return (
        '<section class="v2-sec" id="v2-caliber">'
        + _sec_head(sec_num, "口径与边界", "明确本次分析覆盖的数据范围、公开参考依据以及阅读与使用边界。", "数据范围 · 参考依据 · 注意事项")
        + '<div class="bv-bento-caliber">'
        + '<div class="bv-cal-top">'
        + f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("data_scope") or "-")}</div></div>'
        + f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("reference_basis") or "-")}</div></div>'
        + '</div>'
        + attn_html
        + '</div></section>'
    )


def _hygiene_section(sec_num: str, hyg: Mapping[str, Any]) -> str:
    raw_c = int(hyg.get("raw_count") or 0)
    cln_c = int(hyg.get("clean_count") or 0)
    ded_c = int(hyg.get("dedup_removed") or 0)
    ano_c = int(hyg.get("anomaly_count") or 0)
    funnel = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始核查店铺</div><div class="bv-fval">{raw_c} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效保留</div><div class="bv-fval">{cln_c} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">主键去重拦截</div><div class="bv-fval">{ded_c} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">格式噪声清洗</div><div class="bv-fval">{ano_c} 处</div></div>'
        '</div>'
    )
    cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(it.get("问题类型") or "数据清洗")}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(it.get("发现情况") or "-")}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(it.get("处理方式") or "-")}</div>'
        '</article>'
        for it in (hyg.get("findings_and_actions") or [])
    )
    return (
        '<section class="v2-sec" id="v2-issues">'
        + _sec_head(sec_num, "数据问题发现以及处理方式", str(hyg.get("summary_text") or ""), "透明披露 · 复合主键净化")
        + funnel
        + f'<div class="bv-issue-grid">{cards}</div>'
        + '</section>'
    )


def _glossary_section(glossary: Sequence[Tuple[str, str]], target: str, label: str, gen_date: str) -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(t)}</div><div class="bv-gloss-def">{_esc(d)}</div></div>'
        for t, d in glossary
    )
    return (
        '<section class="v2-sec" id="v2-glossary">'
        + _sec_head("注释", "指标口径与专业术语注释", "对本报告涉及的专业统计口径、状态定义与符号约定做统一解释。", "阅读说明与术语表")
        + f'<div class="bv-gloss-grid">{items}</div>'
        + '</section>'
        + f'<footer class="v2-print-footer">{_esc(target)} · {_esc(label)}（A4 规范打印视图） · 生成日期 {_esc(gen_date)}</footer>'
    )


def _status_pill(status: str) -> str:
    s = str(status or "-")
    if "在营" in s:
        return '<span class="pill-ok">在营</span>'
    if "下线" in s or "关" in s or "停" in s:
        return '<span class="pill-risk">已下线</span>'
    return f'<span class="badge">{_esc(s)}</span>'


def _html_shell(
    *,
    title: str,
    subject_name: str,
    hero_pill: str,
    hero_sub: str,
    nav_links: Sequence[Tuple[str, str]],
    body_html: str,
) -> str:
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    nav_html = (
        '<nav class="v2-quicknav" aria-label="板块直达"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted,#64748b);">板块直达：</span>'
        + "".join(f'<a class="v2-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · {_esc(title)}</title>
<style>
:root{{--bg:#f4f7fb;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--navy:#0f3a6e;--accent:#0284c7;--border:#dbe5f0;--badge:#e8f2fc;--badge-fg:#0b4f94;}}
body.theme-dark{{--bg:#09111f;--card:#101c30;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1d4ed8;--accent:#38bdf8;--border:#1e304d;--badge:#172b4d;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:21px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.topbar .sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#fff;color:#0b2952;border-color:#fff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:5px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;}}
.kpi .kl{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .kv{{font-size:21px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .kv{{color:var(--accent);}}
.kpi .kh{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:16px 18px;scroll-margin-top:56px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14.5px;margin-bottom:8px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-2px 0 8px;}}
.chart-canvas{{width:100%;height:300px;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:230px;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;}}
.tm-grid-45{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:7px;margin-top:10px;}}
@media (max-width:900px){{.tm-grid-45{{grid-template-columns:repeat(3,minmax(0,1fr));}}}}
.tm-cell{{border-radius:7px;padding:6px 8px;font-size:11.5px;border:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:4px;}}
.tm-cell.cov-core{{background:#dcfce7;border-color:#86efac;color:#14532d;font-weight:700;}}
.tm-cell.cov-std{{background:#e8f2fc;border-color:#bfdbfe;color:#0b4f94;}}
.tm-cell.cov-miss{{background:#fee2e2;border-color:#fca5a5;color:#991b1b;font-weight:700;}}
body.theme-dark .tm-cell.cov-core{{background:rgba(22,163,74,.22);border-color:#166534;color:#86efac;}}
body.theme-dark .tm-cell.cov-std{{background:#172b4d;border-color:#1e3a5f;color:#93c5fd;}}
body.theme-dark .tm-cell.cov-miss{{background:rgba(220,38,38,.22);border-color:#991b1b;color:#fca5a5;}}
.brand-chips{{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;}}
.brand-chip{{background:var(--bg);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:7px;padding:6px 10px;font-size:12px;}}
{V2_ENHANCE_CSS}
@media print{{
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:245px !important;}}
  .tm-grid-45{{grid-template-columns:repeat(5,minmax(0,1fr)) !important;gap:5px !important;}}
  .tm-cell.cov-core{{background:#dcfce7 !important;color:#14532d !important;}}
  .tm-cell.cov-std{{background:#e8f2fc !important;color:#0b4f94 !important;}}
  .tm-cell.cov-miss{{background:#fee2e2 !important;color:#991b1b !important;}}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-row">
      <h1>{_esc(subject_name)} · {_esc(title)}</h1>
      <span class="hero-pill">{_esc(hero_pill)}</span>
    </div>
    <div class="sub">{_esc(hero_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn btn-primary" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{body_html}
</main>
<script>{vendor_js}</script>
<script>{_SCENARIO_INTERACTIVE_JS}</script>
</body>
</html>"""
    doc = sanitize_scope_copy(doc)
    if 'class="chart-canvas"' in doc:
        return embed_static_charts(doc, vendor_path)
    return doc


# --------------------------------------------------------------------------- #
# 1. HTML Renderers: Compare & Cross-Border
# --------------------------------------------------------------------------- #

def render_compare_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("estore_compare") or {}
    comps: List[Dict[str, Any]] = list(m.get("competitors") or [])
    plat_matrix: List[Dict[str, Any]] = list(m.get("platform_matrix") or [])
    ledger: List[Dict[str, Any]] = list(m.get("store_ledger") or [])
    charts = m.get("charts") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    sname = str(m.get("subject_name") or "电商竞品对标")

    blocks: List[str] = []
    blocks.append(_exec_strip(m.get("executive_highlights") or [], gen_date, "各企业店铺与平台对比"))
    blocks.append(_caliber_bento_section("01", m.get("caliber_formal") or {}))
    blocks.append(_hygiene_section("02", m.get("data_hygiene") or {}))

    # KPI strip
    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in (m.get("kpis") or [])
    )
    blocks.append(f'<div class="kpi-grid">{kpi_html}</div>')

    # 03: Panorama comparison matrix + 4 charts
    comp_rows = "".join(
        f'<tr>'
        f'<td><strong>{_esc(c["name"])}</strong><div style="font-size:11px;color:var(--muted);">{_esc(c["enterprise_type"])} · 成立 {_esc(c["found_time"])}</div></td>'
        f'<td class="num-col">{_esc(c["reg_capital"])}</td>'
        f'<td class="num-col"><strong>{c["total_global_stores"]}</strong>（内 {c["domestic_stores"]} / 外 {c["foreign_stores"]}）<div style="font-size:11px;color:var(--muted);">海外占比约 {c["foreign_share_pct"]}%</div></td>'
        f'<td class="num-col">{c["total_global_products"]:,}（内 {c["domestic_products"]:,} / 外 {c["foreign_products"]:,}）</td>'
        f'<td class="num-col">{_esc(c["ec_avg_rate_display"])} / {_esc(c["earliest_open"])}<div style="font-size:11px;color:var(--muted);">{_esc(c["earliest_tenure_display"])}</div></td>'
        f'<td class="num-col"><span class="pill-ok">在营 {c["active_count"]}</span> <span class="{"pill-risk" if c["expired_count"] else "badge"}">下线 {c["expired_count"]}</span><div style="font-size:11px;color:var(--muted);">闭店率约 {c["expired_rate_pct"]}%</div></td>'
        f'<td class="num-col">{c["tm_valid"]:,} / {c["tm_count"]:,}<div style="font-size:11px;color:var(--muted);">覆盖 {c["tm_class_count"]}/45类 · 年增 {c["tm_this_year"]}</div></td>'
        f'<td class="num-col">{c["invest_total"]} 企 / {c["branch_total"]} 分支</td>'
        f'</tr>'
        for c in comps
    )
    charts_html = (
        '<div class="chart-grid" style="margin-top:14px;">'
        + _chart_card("海内外网店规模与出海结构对比", "国内网店数 vs 海外跨境网店数（国内外网店概况同口径）", charts["global_channel_bar"])
        + _chart_card("实采网店生命周期审计（在营 vs 已下线）", "按存续状态拆解各企业在营与已下线店铺结构", charts["lifecycle_bar"])
        + _chart_card("六维电商与品牌竞争力雷达图（相对得分）", "按对标组相对归一化，综合比较渠道、出海、SKU、口碑、健康度与商标类别覆盖", charts["competitiveness_radar"])
        + _chart_card("品牌商标类别覆盖体系对比", "商标总申请量、当前有效量与本年度新增申请量横向对照", charts["trademark_moat_bar"])
        + '</div>'
    )
    blocks.append(
        '<section class="card" id="sec-overview">'
        + _sec_head("03", "电商渠道与商标比较", "涵盖海内外网店规模、SKU广度、评分年限、闭店率、商标类别覆盖与子公司体量", "电商渠道指标")
        + '<table><thead><tr><th>对标企业</th><th>注册资本</th><th>全球网店(内/外)</th><th>全球商品数(概况)</th><th>平均评分 / 最早开店</th><th>实采在营 / 已下线</th><th>有效/总商标(45类)</th><th>对外投资/分支</th></tr></thead>'
        + f'<tbody>{comp_rows}</tbody></table>'
        + charts_html
        + '</section>'
    )

    # 04: Platform Matrix (Domestic vs Cross-Border)
    if plat_matrix:
        comp_headers = "".join(f'<th>{_esc(c["short_name"])}</th>' for c in comps)
        pm_rows = "".join(
            f'<tr><td><span class="{"pill-ok" if r["region"] == "跨境/海外" else "badge"}">{_esc(r["region"])}</span></td>'
            f'<td><strong>{_esc(r["platform"])}</strong></td>'
            f'<td>{_esc(r["kind"])}</td>'
            + "".join(
                f'<td><span class="{"pill-ok" if "已入驻" in r["by_company"].get(c["short_name"], "") else ("badge" if "已覆盖" in r["by_company"].get(c["short_name"], "") else "")}">{_esc(r["by_company"].get(c["short_name"], "未检出"))}</span></td>'
                for c in comps
            )
            + f'<td><span class="{"pill-warn" if r["overlap_tag"] == "共同竞争阵地" else "badge"}">{_esc(r["overlap_tag"])}</span></td></tr>'
            for r in plat_matrix
        )
        blocks.append(
            '<section class="card" id="sec-platforms">'
            + _sec_head("04", "海内外电商平台和渠道对比", "清晰区分国内货架电商、跨境出海平台与新型流量渠道，识别共同经营的平台与各企业独有渠道", f"共覆盖 {len(plat_matrix)} 个渠道节点")
            + f'<table><thead><tr><th>区域属性</th><th>平台 / 渠道名称</th><th>渠道类型</th>{comp_headers}<th>竞争格局标签</th></tr></thead><tbody>{pm_rows}</tbody></table>'
            + '</section>'
        )

    # 05: Store Lifecycle Audit (Active vs Expired interactive table + CSV)
    if ledger:
        ent_opts = "".join(f'<option value="{_esc(c["short_name"])}">{_esc(c["short_name"])}</option>' for c in comps)
        l_rows = "".join(
            f'<tr>'
            f'<td><span class="badge">{_esc(r["short_name"])}</span></td>'
            f'<td><strong>{_esc(r["shop_name"])}</strong><div style="font-size:11px;color:var(--muted);">{_esc(r["categories"])}</div></td>'
            f'<td>{_esc(r["platform"])}</td>'
            f'<td><span class="{"pill-ok" if r["channel_region"] == "跨境/海外" else "badge"}">{_esc(r["channel_region"])}</span></td>'
            f'<td>{_esc(r["open_time"])}<div style="font-size:11px;color:var(--muted);">{_esc(r["tenure_display"])}</div></td>'
            f'<td>{_status_pill(r["status"])}</td>'
            f'<td class="num-col">{_esc(r["sku_count"])}</td>'
            f'<td class="num-col">{_esc(r["fans_display"])}</td>'
            f'<td class="num-col">{_esc(r["favorable_rate"])} / {_esc(r["score"])}</td>'
            f'<td class="num-col">{_esc(r["sales_display"])}</td>'
            f'</tr>'
            for r in ledger
        )
        blocks.append(
            '<section class="card" id="sec-stores">'
            + _sec_head("05", "在营与已下线网店全量生命周期审计", "已按存续状态将已下线店铺置顶高亮标注，支持按企业、状态与关键词实时筛选并导出 CSV", f"共 {len(ledger)} 家实采店铺")
            + '<div class="filter-bar">'
            + '<input id="qCmpStore" type="search" placeholder="搜索店铺名、平台或主营类目..." oninput="filterScenTable(\'qCmpStore\',\'cmpStoreBody\',\'selCmpEnt\',0,\'selCmpSt\',5)">'
            + f'<select id="selCmpEnt" onchange="filterScenTable(\'qCmpStore\',\'cmpStoreBody\',\'selCmpEnt\',0,\'selCmpSt\',5)"><option value="">全部对标企业</option>{ent_opts}</select>'
            + '<select id="selCmpSt" onchange="filterScenTable(\'qCmpStore\',\'cmpStoreBody\',\'selCmpEnt\',0,\'selCmpSt\',5)"><option value="">全部状态</option><option value="在营">在营</option><option value="已下线">已下线</option></select>'
            + '<button class="btn-mini" onclick="exportTableCsv(\'cmpStoreTbl\',\'竞品网店生命周期审计.csv\')">导出 CSV</button>'
            + f'<span class="cnt-pill" id="cmpStoreBody_cnt">当前显示 {len(ledger)} 条</span>'
            + '</div>'
            + '<table id="cmpStoreTbl"><thead><tr><th>企业</th><th>店铺名称 / 主营类目</th><th>平台(站点)</th><th>区域</th><th>开店时间 / 店龄</th><th>存续状态</th><th>在售SKU</th><th>粉丝数</th><th>好评率 / 评分</th><th>样本销售额</th></tr></thead>'
            + f'<tbody id="cmpStoreBody">{l_rows}</tbody></table>'
            + '</section>'
        )

    # 06: Trademark Moat & Corporate Subsidiary Backing
    def _sub_desc(comp: Mapping[str, Any]) -> str:
        items = (comp.get("ec_trade_subsidiaries") or comp.get("invest_records") or [])[:4]
        return "；".join(
            f"{x.get('name', '-')}（{x.get('ratio_display', '-')}，{x.get('role_tag', '-')}）"
            for x in items
        ) or "-"

    tm_sub_rows = "".join(
        f'<tr>'
        f'<td><strong>{_esc(c["short_name"])}</strong></td>'
        f'<td class="num-col">{c["tm_count"]:,} / {c["tm_valid"]:,}（约 {c["tm_valid_rate_pct"]}%）</td>'
        f'<td><span class="{"pill-ok" if c["tm_class_count"] >= 45 else "pill-warn"}">{c["tm_class_count"]} / 45 类（{c["tm_class_coverage_pct"]}%）</span>'
        + (f'<div style="font-size:11px;color:#b45309;margin-top:3px;">缺失类别：{_esc("、".join(c["tm_missing_classes"][:6]))}{"…" if len(c["tm_missing_classes"]) > 6 else ""}</div>' if c["tm_missing_classes"] else '<div style="font-size:11px;color:#15803d;margin-top:3px;">全 45 个国际分类无防御空白</div>')
        + '</td>'
        f'<td class="num-col">{c["invest_total"]} 家投资 / {c["branch_total"]} 家分支</td>'
        f'<td>{_esc(_sub_desc(c))}</td>'
        f'</tr>'
        for c in comps
    )
    blocks.append(
        '<section class="card" id="sec-moat">'
        + _sec_head("06", "商标类别与子公司比较", "对照各方 45 类商标全类布局完整度、缺失类别及跨境贸易/电商供应链经营主体", "知识产权 · 子公司")
        + '<table><thead><tr><th>企业</th><th>商标总量 / 有效(有效率)</th><th>45 类国际分类覆盖度</th><th>投资与分支体量</th><th>代表性电商/贸易/核心子公司（持股比例）</th></tr></thead>'
        + f'<tbody>{tm_sub_rows}</tbody></table>'
        + '</section>'
    )

    blocks.append(_glossary_section(SCENARIO_GLOSSARY["compare"], sname, get_scenario_meta("compare")["label"], gen_date))

    nav_links = [
        ("#v2-exec", "各企业店铺对比"),
        ("#v2-caliber", "口径与边界"),
        ("#v2-issues", "数据问题与处理"),
        ("#sec-overview", "全景对标与图表"),
        ("#sec-platforms", "平台矩阵"),
        ("#sec-stores", "生命周期审计"),
        ("#sec-moat", "商标与子公司"),
        ("#v2-glossary", "术语注释"),
    ]
    return _html_shell(
        title="电商网店竞品横向对标看板",
        subject_name=sname,
        hero_pill="多企业电商渠道横向对标",
        hero_sub=f"对标主体：{m.get('full_names', sname)} ｜ 生成日期：{gen_date} ｜ 离线自包含（交互看板 + A4 打印同源）",
        nav_links=nav_links,
        body_html="\n".join(blocks),
    )


def render_crossborder_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("estore_crossborder") or {}
    p: Dict[str, Any] = dict(m.get("profile") or {})
    charts = m.get("charts") or {}
    tm_45: List[Dict[str, Any]] = list(m.get("tm_matrix_45") or [])
    tm_stat_rows: List[Dict[str, Any]] = list(m.get("tm_status_rows") or [])
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    ent_name = str(m.get("subject_name") or p.get("name") or "目标企业")
    sname = str(m.get("short_name") or ent_name)

    blocks: List[str] = []
    blocks.append(_exec_strip(m.get("executive_highlights") or [], gen_date, "跨境渠道与品牌保护核心审计结论"))
    blocks.append(_caliber_bento_section("01", m.get("caliber_formal") or {}))
    blocks.append(_hygiene_section("02", m.get("data_hygiene") or {}))

    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in (m.get("kpis") or [])
    )
    blocks.append(f'<div class="kpi-grid">{kpi_html}</div>')

    # 03: Domestic vs Cross-Border Channel Mix + Brand & Category Portfolio + Charts
    brand_chips = "".join(
        f'<div class="brand-chip"><strong>{_esc(b["brand_family"])}</strong><div style="font-size:11px;color:var(--muted);">原始归并变体：{_esc(b["raw_variants"])}</div></div>'
        for b in (p.get("brand_portfolio") or [])
    )
    ch_rows = "".join([
        f'<tr><td><span class="badge">国内渠道</span></td><td class="num-col">{p.get("domestic_stores", 0)} 家（约 {p.get("domestic_share_pct", 0)}%）</td><td class="num-col">{p.get("domestic_products", 0):,} 件</td><td>{_esc("、".join(p.get("domestic_platforms") or []) or "-")}</td><td>{_esc("、".join(p.get("channel_types") or []) or "-")}</td></tr>',
        f'<tr><td><span class="pill-ok">跨境/海外</span></td><td class="num-col">{p.get("foreign_stores", 0)} 家（约 {p.get("foreign_share_pct", 0)}%）</td><td class="num-col">{p.get("foreign_products", 0):,} 件</td><td>{_esc("、".join(p.get("foreign_platforms") or []) or "暂未在母体公开登记")}</td><td>海外主体独立站/离岸店铺另行核验</td></tr>',
        f'<tr><td><strong>产品画像全口径</strong></td><td class="num-col">{p.get("ec_shop_number", 0)} 家</td><td class="num-col">{p.get("ec_item_count", 0):,} 款</td><td>{_esc("、".join(p.get("ec_sources") or []) or "-")}</td><td>平均评分 {_esc(p.get("ec_avg_rate_display"))} · 最早开店 {_esc(p.get("earliest_open"))}</td></tr>',
    ])
    charts_top = (
        '<div class="chart-grid" style="margin-top:14px;">'
        + _chart_card("海内外网店结构占比", "基于国内外网店概况登记数量（国内 vs 跨境海外）", charts["channel_mix_pie"])
        + _chart_card("开店年份队列与在营/下线分布", "直观识别各扩张年份开设店铺的当前存续与关停聚类", charts["lifecycle_cohort_bar"])
        + '</div>'
    )
    blocks.append(
        '<section class="card" id="sec-channel">'
        + _sec_head("03", "海内外双循环渠道结构与品牌品类矩阵", f"注册资本 {p.get('reg_capital', '-')} · 成立 {p.get('found_time', '-')} · 官网 {p.get('homepage', '-')}", "国内 vs 海外 · 多品牌协同")
        + '<table><thead><tr><th>渠道维度</th><th>登记网店数与占比</th><th>登记商品数</th><th>覆盖电商平台</th><th>渠道形态 / 口径备注</th></tr></thead>'
        + f'<tbody>{ch_rows}</tbody></table>'
        + (f'<div style="margin-top:12px;"><div style="font-size:12.5px;font-weight:700;color:var(--navy);">品牌家族组合（已归一化去重）</div><div class="brand-chips">{brand_chips}</div></div>' if brand_chips else "")
        + f'<div style="margin-top:10px;font-size:12px;color:var(--muted);"><strong>核心覆盖品类（{p.get("category_count", 0)} 类）：</strong>{_esc("、".join((p.get("prod_categories") or p.get("dom_categories") or [])[:20]) or "-")}</div>'
        + charts_top
        + '</section>'
    )

    # 04: Store Lifecycle Diagnostics (Active vs Expired explicit audit + SKU chart + Interactive table)
    stores: List[Dict[str, Any]] = list(p.get("stores") or [])
    if stores:
        st_rows = "".join(
            f'<tr>'
            f'<td><strong>{_esc(s.get("店铺名称"))}</strong><div style="font-size:11px;color:var(--muted);">{_esc(s.get("主营类目"))}</div></td>'
            f'<td>{_esc(s.get("平台（链接推断）"))}</td>'
            f'<td>{_esc(s.get("开店时间"))}<div style="font-size:11px;color:var(--muted);">{_esc(s.get("开店年限"))}</div></td>'
            f'<td>{_status_pill(str(s.get("状态") or "-"))}</td>'
            f'<td class="num-col">{_esc(s.get("在售商品数"))}</td>'
            f'<td class="num-col">{_esc(s.get("粉丝数"))}</td>'
            f'<td class="num-col">{_esc(s.get("好评率"))} / {_esc(s.get("综合评分"))}</td>'
            f'<td class="num-col">{_esc(s.get("动销率"))}</td>'
            f'<td class="num-col">{_esc(s.get("销售额"))}</td>'
            f'</tr>'
            for s in sorted(stores, key=lambda x: (0 if x.get("是否下线") is True else 1, str(x.get("开店时间") or "")))
        )
        blocks.append(
            '<section class="card" id="sec-lifecycle">'
            + _sec_head("04", "网店全生命周期诊断（在营主力 vs 已下线历史店）", f"在营 {p.get('active_count', 0)} 家（约 {p.get('active_rate_pct', 0)}%） / 已下线 {p.get('expired_count', 0)} 家（约 {p.get('expired_rate_pct', 0)}%），按开店年份与商品SKU定位渠道重心", f"共 {len(stores)} 家实采店铺")
            + '<div class="chart-grid" style="margin-bottom:14px;">'
            + _chart_card("在营旗舰店在售 SKU 广度对比", "核心在营店铺在售商品数分布，反映旗舰主店与子品牌专营店分工", charts["active_sku_bar"])
            + _chart_card("企业商标法律状态分布结构", f"商标总量 {p.get('tm_count', 0):,} 件，其中确权博弈状态（复审/撤三/异议）合计 {m.get('risk_tm_total', 0)} 件", charts["tm_status_bar"])
            + '</div>'
            + '<div class="filter-bar">'
            + '<input id="qCbStore" type="search" placeholder="搜索店铺名、平台或主营类目..." oninput="filterScenTable(\'qCbStore\',\'cbStoreBody\',\'selCbSt\',3,\'selCbPlat\',1)">'
            + '<select id="selCbSt" onchange="filterScenTable(\'qCbStore\',\'cbStoreBody\',\'selCbSt\',3,\'selCbPlat\',1)"><option value="">全部存续状态</option><option value="在营">在营</option><option value="已下线">已下线</option></select>'
            + '<select id="selCbPlat" onchange="filterScenTable(\'qCbStore\',\'cbStoreBody\',\'selCbSt\',3,\'selCbPlat\',1)"><option value="">全部平台</option>'
            + "".join(f'<option value="{_esc(pl)}">{_esc(pl)}</option>' for pl in sorted({str(x.get("平台（链接推断）") or "-") for x in stores}))
            + '</select>'
            + '<button class="btn-mini" onclick="exportTableCsv(\'cbStoreTbl\',\'跨境审计网店生命周期明细.csv\')">导出 CSV</button>'
            + f'<span class="cnt-pill" id="cbStoreBody_cnt">当前显示 {len(stores)} 条</span>'
            + '</div>'
            + '<table id="cbStoreTbl"><thead><tr><th>店铺名称 / 主营类目</th><th>平台</th><th>开店时间 / 店龄</th><th>存续状态</th><th>在售SKU</th><th>粉丝数</th><th>好评率 / 评分</th><th>动销率</th><th>样本销售额</th></tr></thead>'
            + f'<tbody id="cbStoreBody">{st_rows}</tbody></table>'
            + '</section>'
        )

    # 05: 45-Class Trademark Defensive Matrix & Status Risk Table
    if tm_45 or tm_stat_rows:
        tm_cells = "".join(
            f'<div class="tm-cell {"cov-core" if (c["covered"] and c["is_core"]) else ("cov-std" if c["covered"] else "cov-miss")}">'
            f'<span>{_esc(c["label"])}</span>'
            f'<span>{"核心已覆" if (c["covered"] and c["is_core"]) else ("已覆" if c["covered"] else "空白")}</span></div>'
            for c in tm_45
        )
        tm_stat_tr = "".join(
            f'<tr><td><strong>{_esc(r["status"])}</strong></td><td class="num-col">{r["count"]:,} 件</td><td class="num-col">约 {r["share_pct"]}%</td>'
            f'<td><span class="{"pill-warn" if r["risk_flag"] == "重点跟踪" else ("pill-risk" if r["risk_flag"] == "已失效" else "pill-ok")}">{_esc(r["risk_flag"])}</span></td></tr>'
            for r in tm_stat_rows
        )
        tm_stat_tbl = (
            '<table style="margin-top:14px;"><thead><tr><th>商标法律状态</th><th>数量</th><th>占比(推算)</th><th>风险关注标记</th></tr></thead>'
            f'<tbody>{tm_stat_tr}</tbody></table>'
        ) if tm_stat_tr else ""
        blocks.append(
            '<section class="card" id="sec-trademark">'
            + _sec_head("05", "45 类商标类别覆盖覆盖矩阵与确权风险体检", f"商标总量 {p.get('tm_count', 0):,} 件（有效 {p.get('tm_valid', 0):,} 件，有效率约 {p.get('tm_valid_rate_pct', 0)}%，年内新申请 {p.get('tm_this_year', 0)} 件），国际分类覆盖 {p.get('tm_class_count', 0)}/45 类", "绿色=核心电商3C已覆盖 · 蓝色=全类防御已覆盖 · 红色=类别空白")
            + (f'<div class="tm-grid-45">{tm_cells}</div>' if tm_cells else "")
            + tm_stat_tbl
            + '</section>'
        )

    # 06: Corporate Subsidiary & Branch Backing
    inv_recs: List[Dict[str, Any]] = list(p.get("invest_records") or [])
    br_recs: List[Dict[str, Any]] = list(p.get("branch_records") or [])
    if inv_recs or br_recs:
        inv_tr = "".join(
            f'<tr><td><strong>{_esc(ir["name"])}</strong></td>'
            f'<td><span class="{"pill-ok" if ir["role_tag"] in ("跨境贸易与进出口", "电商销售与供应链") else "badge"}">{_esc(ir["role_tag"])}</span></td>'
            f'<td class="num-col">{_esc(ir["ratio_display"])}</td>'
            f'<td class="num-col">{_esc(ir["reg_capital_display"])}</td>'
            f'<td>{_esc(ir["found_time"])}</td>'
            f'<td>{_esc(ir["province"])} / {_esc(ir["city"])}</td>'
            f'<td><span class="{"pill-ok" if ir["is_active"] else "pill-risk"}">{_esc(ir["oper_status"])}</span></td></tr>'
            for ir in inv_recs[:18]
        )
        inv_tbl = (
            '<table><thead><tr><th>对外投资子公司全称</th><th>业务职能归类</th><th>持股比例</th><th>注册资本</th><th>成立日期</th><th>所在区域</th><th>经营状态</th></tr></thead>'
            f'<tbody>{inv_tr}</tbody></table>'
        ) if inv_tr else ""
        br_tbl = ""
        if br_recs:
            br_tr = "".join(
                f'<tr><td><strong>{_esc(b["name"])}</strong></td><td>{_esc(b["province"])} / {_esc(b["city"])}</td><td>{_esc(b["found_time"])}</td><td><span class="{"pill-ok" if b["is_active"] else "pill-risk"}">{_esc(b["oper_status"])}</span></td></tr>'
                for b in br_recs[:10]
            )
            br_tbl = (
                '<div class="panel-title" style="margin-top:14px;"><span>分支机构清单</span><span class="badge">'
                f'共 {p.get("branch_total", len(br_recs))} 家（存续 {p.get("branch_active_count", 0)} 家）</span></div>'
                '<table><thead><tr><th>分支机构名称</th><th>所在区域</th><th>成立日期</th><th>经营状态</th></tr></thead>'
                f'<tbody>{br_tr}</tbody></table>'
            )
        blocks.append(
            '<section class="card" id="sec-corporate">'
            + _sec_head("06", "集团对外投资子公司与分支机构经营主体", f"共已核查对外投资企业 {p.get('invest_total', len(inv_recs))} 家、分支机构 {p.get('branch_total', len(br_recs))} 家，持股比例严格保留原始精度", "履约 · 研发 · 贸易主体")
            + inv_tbl
            + br_tbl
            + '</section>'
        )

    blocks.append(_glossary_section(SCENARIO_GLOSSARY["crossborder"], ent_name, get_scenario_meta("crossborder")["label"], gen_date))

    nav_links = [
        ("#v2-exec", "审计核心结论"),
        ("#v2-caliber", "口径与边界"),
        ("#v2-issues", "数据问题与处理"),
        ("#sec-channel", "海内外渠道与品牌"),
        ("#sec-lifecycle", "生命周期诊断"),
        ("#sec-trademark", "45类商标类别覆盖"),
        ("#sec-corporate", "集团子公司底座"),
        ("#v2-glossary", "术语注释"),
    ]
    return _html_shell(
        title="全球跨境电商渠道与品牌保护看板",
        subject_name=ent_name,
        hero_pill="跨境电商与品牌保护深度审计",
        hero_sub=f"审计主体：{ent_name}（{sname}） ｜ 生成日期：{gen_date} ｜ 离线自包含（交互看板 + A4 打印同源）",
        nav_links=nav_links,
        body_html="\n".join(blocks),
    )


# --------------------------------------------------------------------------- #
# 2. Multi-Sheet Excel Workbooks (Compare & Cross-Border)
# --------------------------------------------------------------------------- #

_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_SUB_FILL = PatternFill("solid", fgColor="FF1E4E8C")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")
_AMBER_FILL = PatternFill("solid", fgColor="FFFEF3C7")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")
_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _vw(text: str) -> float:
    return sum(2.05 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in text)


def _lines(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _xl_clean(val: Any) -> Any:
    if not isinstance(val, str):
        return val
    t = sanitize_scope_copy(val)
    t = t.replace("接口原始精度", "原始披露精度")
    t = t.replace("；如需扩展明细深度，可按需扩大分页采样范围", "")
    t = t.replace("如需扩展明细深度，可按需扩大分页采样范围", "")
    t = t.replace("扩大分页采样范围", "定向扩展核查")
    t = t.replace("数据问题发现以及处理方式", "口径核验说明")
    t = t.replace("数据清洗", "口径核验")
    t = t.replace("清洗说明", "口径说明")
    return t


def _xl_banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, _xl_clean(title)).font = _TITLE_FONT
    ws.cell(2, 1, _xl_clean(subtitle)).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 22
    return 4


def _xl_table(
    ws,
    start_row: int,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths: Sequence[float],
    *,
    wrap_cols: Optional[set[int]] = None,
    center_cols: Optional[set[int]] = None,
    fill: PatternFill = _NAVY_FILL,
) -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = max(ws.column_dimensions[get_column_letter(idx)].width or 0, w)
        c = ws.cell(start_row, idx, h)
        c.fill = fill
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    cur = start_row + 1
    for r_i, row in enumerate(rows):
        zebra = r_i % 2 == 1
        max_ln = 1
        for c_i, val in enumerate(row, start=1):
            v = _xl_clean(val) if isinstance(val, str) else val
            cell = ws.cell(cur, c_i, v if v not in (None, "") else "-")
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            horiz = "center" if c_i in center_cols else ("right" if isinstance(v, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(120, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def _append_caliber_sheet(
    wb: openpyxl.Workbook,
    *,
    subject_name: str,
    cf: Mapping[str, Any],
    hyg: Mapping[str, Any],
    glossary: Sequence[Tuple[str, str]],
) -> None:
    _ = hyg
    ws = wb.create_sheet("统计说明与术语")
    r = _xl_banner(ws, 3, f"{subject_name} · 统计说明与术语", "数据范围、资料来源及术语")
    ws.cell(r, 1, "一、口径与边界").font = _SEC_FONT
    r = _xl_table(
        ws,
        r + 1,
        ["口径项", "详细说明", "核验备注"],
        [
            ["数据范围", str(cf.get("data_scope") or "-")
                 .replace("国家商标 45 类防御体系", "商标国际分类登记")
                 .replace("电商产品画像", "商品概况")
                 .replace("电商店铺全生命周期明细", "网店经营状态记录"), "本次查询所列记录"],
            ["参考依据", str(cf.get("reference_basis") or "-").replace("店铺评分画像", "店铺评分"), "公开登记与统计"],
            ["需要注意的点", str(cf.get("attention_text") or "-")
                 .replace("跨境主体口径边界", "境外店铺统计范围")
                 .replace("公开存续状态标识严格区分", "按公开经营状态分为"), "统计限制"],
        ],
        [20, 64, 24],
        wrap_cols={2, 3},
    )
    ws.cell(r, 1, "二、指标口径与专业术语注释").font = _SEC_FONT
    glossary_copy = {
        "品牌变体归一化": ("品牌名称合并", "同一品牌的中英文和大小写写法合并统计。主品牌与子品牌分列。"),
        "商标类别覆盖与争议状态": (
            "商标类别与争议状态",
            "列出尼斯分类 1–45 类中有登记记录的类别，以及驳回复审、撤销或无效宣告审查、异议中的商标件数。",
        ),
        "持股比例精度纪律": ("持股比例", "按公开工商记录原样列示持股比例。"),
    }
    _xl_table(
        ws,
        r + 1,
        ["专业术语 / 指标", "定义与解读说明", "适用范围"],
        [[*glossary_copy.get(t, (t, d)), "网店及商标"] for t, d in glossary],
        [26, 62, 20],
        wrap_cols={2},
    )
    ws.freeze_panes = "A5"


def build_compare_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("estore_compare") or {}
    comps = list(m.get("competitors") or [])
    plat_matrix = list(m.get("platform_matrix") or [])
    ledger = list(m.get("store_ledger") or [])
    sname = str(m.get("subject_name") or "电商竞品对标")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    wb = openpyxl.Workbook()
    # Sheet 1: 各企业店铺概览
    ws1 = wb.active
    ws1.title = "各企业店铺概览"
    r1 = _xl_banner(ws1, 8, f"{sname} · 各企业网店与商品概况", f"生成日期：{gen_date} ｜ 对标主体：{m.get('full_names', sname)}")
    ws1.cell(r1, 1, "各企业店铺、商品及商标").font = _SEC_FONT
    r1 = _xl_table(
        ws1,
        r1 + 1,
        ["企业全称", "注册资本", "国内/海外网店", "海外占比(%)", "国内/海外商品", "评分/最早开店", "样本在营/已下线", "有效/总商标(45类)"],
        [
            [
                c["name"], c["reg_capital"], f"{c['domestic_stores']} / {c['foreign_stores']}（共{c['total_global_stores']}）",
                c["foreign_share_pct"], f"{c['domestic_products']:,} / {c['foreign_products']:,}",
                f"{c['ec_avg_rate_display']} / {c['earliest_open']}", f"{c['active_count']} / {c['expired_count']}（样本下线占比约{c['expired_rate_pct']}%）",
                f"{c['tm_valid']:,} / {c['tm_count']:,}（{c['tm_class_count']}/45类）",
            ]
            for c in comps
        ],
        [28, 16, 20, 14, 20, 20, 22, 24],
        center_cols={4, 6},
    )
    ws1.cell(r1, 1, "各企业店铺对比").font = _SEC_FONT
    _xl_table(
        ws1,
        r1 + 1,
        ["核查事项", "结论标题", "详细证据与行动建议"],
        [[c.get("tag", "-"), c.get("title", "-"), c.get("body", "-")] for c in (m.get("executive_highlights") or [])],
        [18, 36, 72],
        wrap_cols={2, 3},
        fill=_SUB_FILL,
    )
    ws1.freeze_panes = "A5"

    # Sheet 2: 海内外平台
    ws2 = wb.create_sheet("海内外平台")
    headers2 = ["区域属性", "平台 / 渠道名称", "渠道类型"] + [c["short_name"] for c in comps] + ["经营主体分布"]
    widths2 = [14, 20, 16] + [26 for _ in comps] + [18]
    r2 = _xl_banner(ws2, len(headers2), f"{sname} · 海内外平台分布", "按地区和渠道类型列出各企业的网店")
    _xl_table(
        ws2,
        r2,
        headers2,
        [
            [row["region"], row["platform"], row["kind"]] + [row["by_company"].get(c["short_name"], "未检出") for c in comps] + [row["overlap_tag"]]
            for row in plat_matrix
        ],
        widths2,
        center_cols={1, 3, len(headers2)},
    )
    ws2.freeze_panes = "A5"

    # Sheet 3: 在营与已下线网店
    ws3 = wb.create_sheet("在营与已下线网店")
    r3 = _xl_banner(ws3, 10, f"{sname} · 样本店铺与经营状态", f"共 {len(ledger)} 家样本店铺。销售额按表内样本店铺统计")
    _xl_table(
        ws3,
        r3,
        ["所属企业", "店铺名称", "平台(站点)", "渠道区域", "开店时间", "开店年限", "存续状态", "在售SKU", "粉丝数", "样本销售额"],
        [
            [r["short_name"], r["shop_name"], r["platform"], r["channel_region"], r["open_time"], r["tenure_display"], r["status"], r["sku_count"], r["fans_display"], r["sales_display"]]
            for r in ledger
        ],
        [14, 28, 16, 12, 14, 12, 12, 12, 14, 16],
        wrap_cols={2},
        center_cols={4, 5, 6, 7},
    )
    ws3.freeze_panes = "A5"

    # Sheet 4: 品牌品类与口碑年限
    ws4 = wb.create_sheet("品牌品类与口碑年限")
    r4 = _xl_banner(ws4, 7, f"{sname} · 品牌、品类、评分和开店时间", "同一品牌的不同写法合并统计")
    _xl_table(
        ws4,
        r4,
        ["企业", "平均评分", "最早开店", "线上年限", "商品数量", "核心品牌组合", "代表性主营品类"],
        [
            [
                c["short_name"], c["ec_avg_rate_display"], c["earliest_open"], c["earliest_tenure_display"],
                c["ec_item_count"], "、".join(b["brand_family"] for b in c["brand_portfolio"][:5]) or "-",
                c["top_categories_display"],
            ]
            for c in comps
        ],
        [16, 12, 14, 14, 14, 34, 48],
        wrap_cols={6, 7},
        center_cols={2, 3, 4},
    )
    ws4.freeze_panes = "A5"

    # Sheet 5: 商标与子公司
    ws5 = wb.create_sheet("商标与子公司")
    r5 = _xl_banner(ws5, 7, f"{sname} · 商标类别与对外投资企业", "持股比例按公开登记记录列示")
    ws5.cell(r5, 1, "商标类别覆盖对照").font = _SEC_FONT
    r5 = _xl_table(
        ws5,
        r5 + 1,
        ["企业", "商标总量", "当前有效", "无效/失效", "有效率(%)", "45类覆盖数", "缺失国际分类"],
        [
            [c["short_name"], c["tm_count"], c["tm_valid"], c["tm_invalid"], c["tm_valid_rate_pct"], f"{c['tm_class_count']}/45", "、".join(c["tm_missing_classes"]) or "无空白（全覆盖）"]
            for c in comps
        ],
        [16, 12, 12, 12, 12, 14, 52],
        wrap_cols={7},
        center_cols={5, 6},
    )
    ws5.cell(r5, 1, "核心对外投资子公司清单（各企代表前 10 家）").font = _SEC_FONT
    sub_rows = [
        [c["short_name"], ir["name"], ir["role_tag"], ir["ratio_display"], ir["reg_capital_display"], ir["found_time"], ir["oper_status"]]
        for c in comps
        for ir in (c["invest_records"] or [])[:10]
    ]
    _xl_table(
        ws5,
        r5 + 1,
        ["母公司", "对外投资子公司全称", "职能归类", "持股比例", "注册资本", "成立日期", "经营状态"],
        sub_rows,
        [16, 32, 18, 16, 16, 14, 22],
        wrap_cols={2, 7},
        center_cols={4, 6},
        fill=_SUB_FILL,
    )
    ws5.freeze_panes = "A5"

    # Sheet 6: 统计说明与术语
    _append_caliber_sheet(wb, subject_name=sname, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=SCENARIO_GLOSSARY["compare"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def _crossborder_highlight_row(highlight: Mapping[str, Any]) -> list[str]:
    tag = str(highlight.get("tag") or "-")
    title = str(highlight.get("title") or "-")
    body = str(highlight.get("body") or "-")
    if tag == "海内外渠道结构":
        title = title.removesuffix("双循环协同")
    elif tag == "店铺生命周期审计":
        tag = "店铺经营状态"
        title = title.replace("实采 ", "样本 ").replace("闭店率", "样本下线占比")
        body = (
            body.replace("均集中于 ", "多在 ")
            .replace("反映多品牌与二手/细分频道向主力旗舰店聚焦整合", "公开记录未注明下线原因")
            .replace("，渠道存续健康度稳健", "")
        )
    elif tag == "多品牌与旗舰矩阵":
        tag = "品牌、品类和店铺"
        title = title.replace("形成多品牌/产品线协同，主力", "粉丝数最多的样本店铺为").removesuffix("沉淀高粘性流量")
        body = body.replace("识别核心品牌矩阵", "主要品牌").replace("产品画像在售", "在售商品")
    elif tag == "品牌商标保护审计":
        tag = "商标类别与法律状态"
        title = title.replace("实现 45/45 国际分类全覆盖防御", "登记记录覆盖 45/45 个国际分类")
        body = body.replace("确权博弈状态", "审查状态").replace("强化海内外品牌授权与维权协同", "核对商标持有人、使用授权及对应市场")
    return [tag, title, body]


def build_crossborder_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("estore_crossborder") or {}
    p = dict(m.get("profile") or {})
    ent_name = str(m.get("subject_name") or p.get("name") or "目标企业")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    wb = openpyxl.Workbook()
    # Sheet 1: 跨境渠道与品牌保护总览
    ws1 = wb.active
    ws1.title = "跨境渠道与品牌保护总览"
    r1 = _xl_banner(ws1, 3, f"{ent_name} · 全球跨境电商渠道与品牌保护总览", f"生成日期：{gen_date} ｜ 注册资本 {p.get('reg_capital', '-')} ｜ 官网 {p.get('homepage', '-')}")
    ws1.cell(r1, 1, "主要指标").font = _SEC_FONT
    r1 = _xl_table(
        ws1,
        r1 + 1,
        ["核心指标", "数值", "统计说明"],
        [["商标国际分类覆盖数" if k["label"] == "商标 45 类防御度" else k["label"], k["value"], k["hint"]] for k in (m.get("kpis") or [])],
        [24, 24, 62],
        wrap_cols={3},
    )
    ws1.cell(r1, 1, "店铺、品牌与商标概况").font = _SEC_FONT
    _xl_table(
        ws1,
        r1 + 1,
        ["事项", "主要发现", "相关记录"],
        [_crossborder_highlight_row(c) for c in (m.get("executive_highlights") or [])],
        [20, 36, 68],
        wrap_cols={2, 3},
        fill=_SUB_FILL,
    )
    ws1.freeze_panes = "A5"

    # Sheet 2: 海内外平台与品牌品类
    ws2 = wb.create_sheet("海内外平台与品牌品类")
    r2 = _xl_banner(ws2, 5, f"{ent_name} · 海内外渠道、品牌及品类", "按地区列出网店和商品，同一品牌的不同写法合并统计")
    ws2.cell(r2, 1, "海内外渠道分布对照").font = _SEC_FONT
    r2 = _xl_table(
        ws2,
        r2 + 1,
        ["渠道区域", "网店数", "占比(%)", "登记商品数", "覆盖平台 / 渠道类型"],
        [
            ["国内渠道", p.get("domestic_stores", 0), p.get("domestic_share_pct", 0), p.get("domestic_products", 0), "、".join([*(p.get("domestic_platforms") or []), *(p.get("channel_types") or [])]) or "-"],
            ["跨境/海外", p.get("foreign_stores", 0), p.get("foreign_share_pct", 0), p.get("foreign_products", 0), "、".join(p.get("foreign_platforms") or []) or "母公司公开记录中未见"],
        ],
        [16, 12, 12, 16, 56],
        wrap_cols={5},
        center_cols={1, 3},
    )
    ws2.cell(r2, 1, "品牌名称与常见写法").font = _SEC_FONT
    r2 = _xl_table(
        ws2,
        r2 + 1,
        ["品牌家族", "资料中的品牌写法", "变体数", "备注", "核心覆盖品类摘要"],
        [
            [b["brand_family"], b["raw_variants"], b["variant_count"], "合并中英文及大小写写法", p.get("top_categories_display", "-")]
            for b in (p.get("brand_portfolio") or [])
        ] or [[p.get("short_name", ent_name), "-", 1, "单一主品牌", p.get("top_categories_display", "-")]],
        [28, 32, 10, 24, 42],
        wrap_cols={2, 5},
        center_cols={3},
        fill=_SUB_FILL,
    )
    ws2.freeze_panes = "A5"

    # Sheet 3: 网店经营状态
    ws3 = wb.create_sheet("网店经营状态")
    stores = list(p.get("stores") or [])
    r3 = _xl_banner(ws3, 10, f"{ent_name} · 网店经营状态（在营 {p.get('active_count', 0)} / 已下线 {p.get('expired_count', 0)}）", "已下线店铺的销售额为历史记录")
    _xl_table(
        ws3,
        r3,
        ["店铺名称", "平台", "开店时间", "开店年限", "存续状态", "在售SKU", "粉丝数", "好评率", "综合评分", "样本销售额"],
        [
            [s.get("店铺名称"), s.get("平台（链接推断）"), s.get("开店时间"), s.get("开店年限"), s.get("状态"), s.get("在售商品数"), s.get("粉丝数"), s.get("好评率"), s.get("综合评分"), s.get("销售额")]
            for s in stores
        ],
        [26, 14, 14, 12, 12, 12, 14, 14, 12, 16],
        wrap_cols={1},
        center_cols={2, 3, 4, 5, 9},
    )
    ws3.freeze_panes = "A5"

    # Sheet 4: 商标类别与法律状态
    ws4 = wb.create_sheet("商标类别与法律状态")
    r4 = _xl_banner(ws4, 4, f"{ent_name} · 商标类别与法律状态", f"商标总量 {p.get('tm_count', 0):,} 件 ｜ 有效 {p.get('tm_valid', 0):,} 件 ｜ 覆盖 {p.get('tm_class_count', 0)}/45 类")
    ws4.cell(r4, 1, "商标法律状态分布").font = _SEC_FONT
    r4 = _xl_table(
        ws4,
        r4 + 1,
        ["商标法律状态", "件数", "占比(%)", "状态说明"],
        [[r["status"], r["count"], r["share_pct"], r["risk_flag"]] for r in (m.get("tm_status_rows") or [])],
        [28, 14, 14, 18],
        center_cols={3, 4},
    )
    ws4.cell(r4, 1, "尼斯分类 1–45 类逐类覆盖核查表").font = _SEC_FONT
    _xl_table(
        ws4,
        r4 + 1,
        ["分类号", "国际分类名称", "商品与服务类别", "覆盖状态"],
        [[c["class_no"], c["label"], "其他国际分类" if c["tier"] == "全类防御类" else c["tier"], "已覆盖" if c["covered"] else "未见登记记录"] for c in (m.get("tm_matrix_45") or [])],
        [12, 26, 20, 18],
        center_cols={1, 3, 4},
        fill=_SUB_FILL,
    )
    ws4.freeze_panes = "A5"

    # Sheet 5: 对外投资与分支机构
    ws5 = wb.create_sheet("对外投资与分支机构")
    r5 = _xl_banner(ws5, 7, f"{ent_name} · 对外投资企业与分支机构", f"对外投资 {p.get('invest_total', 0)} 家 ｜ 分支机构 {p.get('branch_total', 0)} 家 ｜ 持股比例保留原始精度")
    ws5.cell(r5, 1, "对外投资子公司明细").font = _SEC_FONT
    r5 = _xl_table(
        ws5,
        r5 + 1,
        ["子公司全称", "业务职能归类", "持股比例", "注册资本", "成立日期", "所在区域", "经营状态"],
        [[ir["name"], ir["role_tag"], ir["ratio_display"], ir["reg_capital_display"], ir["found_time"], f"{ir['province']}/{ir['city']}", ir["oper_status"]] for ir in (p.get("invest_records") or [])],
        [32, 18, 16, 16, 14, 18, 22],
        wrap_cols={1, 7},
        center_cols={3, 5},
    )
    if p.get("branch_records"):
        ws5.cell(r5, 1, "分支机构清单").font = _SEC_FONT
        _xl_table(
            ws5,
            r5 + 1,
            ["分支机构名称", "所在省份", "所在城市", "成立日期", "经营状态", "存续标记", "备注"],
            [[b["name"], b["province"], b["city"], b["found_time"], b["oper_status"], "在营" if b["is_active"] else "已注销", "母公司直属分支"] for b in (p.get("branch_records") or [])],
            [32, 14, 14, 14, 22, 12, 18],
            center_cols={4, 6},
            fill=_SUB_FILL,
        )
    ws5.freeze_panes = "A5"

    # Sheet 6: 统计说明与术语
    _append_caliber_sheet(wb, subject_name=ent_name, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=SCENARIO_GLOSSARY["crossborder"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Editable Institutional Word (.docx) Renderer (all 3 modes)
# --------------------------------------------------------------------------- #

_D_NAVY = "0B3768"
_D_COVER = "0B2545"
_D_ACCENT = "0369A1"
_D_INK = "0F172A"
_D_MUTED = "64748B"
_D_WARN = "B45309"
_D_RISK = "B91C1C"
_D_UP = "047857"

_D_TONES: Dict[str, Tuple[str, str]] = {
    "navy": (_D_NAVY, "E8F1FA"),
    "accent": (_D_ACCENT, "E8F1FA"),
    "warn": (_D_WARN, "FEF3C7"),
    "risk": (_D_RISK, "FEE2E2"),
    "ok": (_D_UP, "ECFDF5"),
}


def _d_clean(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    t = sanitize_scope_copy(" ".join(str(val).split()))
    t = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", t)
    return t or default


def _d_style_run(run, *, size: float = 9.2, bold: bool = False, color: str = _D_INK) -> None:
    run.font.name = "PingFang SC"
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), "PingFang SC")
    r_fonts.set(qn("w:hAnsi"), "PingFang SC")
    r_fonts.set(qn("w:eastAsia"), "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _d_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'))


def _d_margins(cell, *, top: int = 70, bottom: int = 70, left: int = 100, right: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        n = OxmlElement(f"w:{side}")
        n.set(qn("w:w"), str(val))
        n.set(qn("w:type"), "dxa")
        tc_mar.append(n)
    tc_pr.append(tc_mar)


def _d_tbl_borders(table, inner: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    tbl_pr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_D_NAVY}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_D_NAVY}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{inner}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{inner}"/>'
        '</w:tblBorders>'
    ))


def _d_add_cover(doc: docx.Document, *, subject: str, title: str, tag: str, subtitle: str, kpis: Sequence[Mapping[str, Any]], gen_date: str) -> None:
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = banner.cell(0, 0)
    c.width = Cm(17.0)
    _d_shading(c, _D_COVER)
    _d_margins(c, top=280, bottom=280, left=240, right=240)
    p0 = c.paragraphs[0]
    p0.paragraph_format.space_after = Pt(6)
    _d_style_run(p0.add_run(tag), size=9.5, bold=True, color="E2C17A")
    p1 = c.add_paragraph()
    p1.paragraph_format.space_after = Pt(6)
    _d_style_run(p1.add_run(subject), size=20.0, bold=True, color="FFFFFF")
    p2 = c.add_paragraph()
    p2.paragraph_format.space_after = Pt(8)
    _d_style_run(p2.add_run(title), size=13.0, bold=True, color="93C5FD")
    p3 = c.add_paragraph()
    _d_style_run(p3.add_run(f"{subtitle}  ｜  生成日期：{gen_date}"), size=9.0, color="CBD5E1")

    # KPI 4-up strip on cover
    if kpis:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(10)
        sp.paragraph_format.space_after = Pt(4)
        show_kpis = list(kpis)[:4]
        kt = doc.add_table(rows=1, cols=len(show_kpis))
        kt.alignment = WD_TABLE_ALIGNMENT.CENTER
        _d_tbl_borders(kt, inner="DBE5F0")
        w_each = 17.0 / len(show_kpis)
        for idx, k in enumerate(show_kpis):
            kc = kt.cell(0, idx)
            kc.width = Cm(w_each)
            _d_shading(kc, "F8FBFF")
            _d_margins(kc, top=110, bottom=110, left=100, right=100)
            kp0 = kc.paragraphs[0]
            kp0.paragraph_format.space_after = Pt(3)
            _d_style_run(kp0.add_run(_d_clean(k.get("label"))), size=8.0, bold=True, color=_D_MUTED)
            kp1 = kc.add_paragraph()
            kp1.paragraph_format.space_after = Pt(3)
            _d_style_run(kp1.add_run(_d_clean(k.get("value"))), size=12.5, bold=True, color=_D_NAVY)
            kp2 = kc.add_paragraph()
            _d_style_run(kp2.add_run(__import__("docx_report_kit")._fit_complete_clauses(_d_clean(k.get("hint")), max_chars=64, end_period=False)), size=7.5, color=_D_MUTED)
    doc.add_page_break()


def _d_add_heading(doc: docx.Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _d_style_run(p.add_run(title), size=12.5, bold=True, color=_D_NAVY)
    if subtitle:
        ps = doc.add_paragraph()
        ps.paragraph_format.space_after = Pt(6)
        ps.paragraph_format.keep_with_next = True
        _d_style_run(ps.add_run(_d_clean(subtitle)), size=8.5, color=_D_MUTED)


def _d_add_callout(doc: docx.Document, title: str, body: str, tone: str = "navy") -> None:
    bd, bg = _D_TONES.get(tone, _D_TONES["navy"])
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.cell(0, 0)
    c.width = Cm(17.0)
    _d_shading(c, bg)
    _d_margins(c, top=80, bottom=80, left=140, right=120)
    tc_pr = c._tc.get_or_add_tcPr()
    tc_pr.append(parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        f'<w:left w:val="single" w:sz="20" w:space="0" w:color="{bd}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        '</w:tcBorders>'
    ))
    p0 = c.paragraphs[0]
    p0.paragraph_format.space_after = Pt(3)
    _d_style_run(p0.add_run(_d_clean(title)), size=9.5, bold=True, color=bd)
    p1 = c.add_paragraph()
    _d_style_run(p1.add_run(_d_clean(body)), size=8.8, color=_D_INK)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def _d_add_sub_heading(doc: docx.Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _d_style_run(p.add_run(title), size=10.0, bold=True, color=_D_ACCENT)


def _d_add_table(doc: docx.Document, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths_cm: Sequence[float]) -> None:
    deduped: List[List[str]] = []
    seen_rows: set[Tuple[str, ...]] = set()
    for row in rows:
        cleaned = [_d_clean(v) for v in row]
        key = tuple(cleaned)
        if key not in seen_rows:
            seen_rows.add(key)
            deduped.append(cleaned)
    if not deduped:
        return
    tbl = doc.add_table(rows=len(deduped) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _d_tbl_borders(tbl)
    tbl.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for c_i, (h, w) in enumerate(zip(headers, widths_cm)):
        cell = tbl.cell(0, c_i)
        cell.width = Cm(w)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _d_shading(cell, _D_NAVY)
        _d_margins(cell, top=65, bottom=65, left=75, right=75)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _d_style_run(p.add_run(str(h)), size=8.5, bold=True, color="FFFFFF")
    for r_i, row in enumerate(deduped, start=1):
        tbl.rows[r_i]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        zebra = r_i % 2 == 0
        for c_i, (val, w) in enumerate(zip(row, widths_cm)):
            cell = tbl.cell(r_i, c_i)
            cell.width = Cm(w)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _d_shading(cell, "F8FBFF" if zebra else "FFFFFF")
            _d_margins(cell, top=55, bottom=55, left=75, right=75)
            p = cell.paragraphs[0]
            _d_style_run(p.add_run(val), size=8.2, bold=(c_i == 0), color=_D_INK)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(5)


def _extract_chart_svgs(cockpit_html: str) -> List[Tuple[str, str]]:
    """Extract (title, svg_markup) pairs from pre-rendered chart cards."""
    out: List[Tuple[str, str]] = []
    card_re = re.compile(r'<div class="chart-card">(.*?)</div>\s*(?=<div class="chart-card">|</div>\s*</section>|</div>\s*<div class="card"|</div>\s*<div class="filter-bar")', re.S)
    # Simpler reliable split by chart-card
    parts = cockpit_html.split('<div class="chart-card">')[1:]
    for idx, chunk in enumerate(parts, start=1):
        tm = re.search(r'<div class="panel-title">(?:<span>)?([^<]+)', chunk)
        sm = re.search(r'(<svg\b.*?</svg>)', chunk, flags=re.S)
        if sm:
            title = html.unescape(tm.group(1)).strip() if tm else f"图表 {idx}"
            out.append((title, sm.group(1)))
    return out


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs_to_png(svgs: Sequence[Tuple[str, str]]) -> List[Tuple[str, bytes]]:
    if not svgs:
        return []
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return []
    out: List[Tuple[str, bytes]] = []
    with sync_playwright() as p:
        browser = launch_chart_browser(p)
        page = browser.new_page(viewport={"width": 1020, "height": 360}, device_scale_factor=2)
        for title, svg_str in svgs:
            page.set_content(
                f'<!doctype html><html><body style="margin:0;background:#fff;padding:8px;"><div id="box" style="width:984px;height:300px;">{svg_str}</div></body></html>',
                wait_until="load",
            )
            png_bytes = page.locator("#box").screenshot(type="png")
            out.append((title, png_bytes))
        browser.close()
    return out


def _d_add_figure(doc: docx.Document, caption: str, png_bytes: bytes, width_cm: float = 15.8) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(width_cm))
    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_after = Pt(8)
    _d_style_run(p_cap.add_run(_d_clean(caption)), size=8.2, color=_D_MUTED)


def build_estore_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str = "",
) -> pathlib.Path:
    """Build editable Word Report (.docx) for `compare`, `crossborder`, or `enterprise` modes."""
    mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(mode)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True

    figs = _rasterize_svgs_to_png(_extract_chart_svgs(cockpit_html)) if cockpit_html else []

    if mode == "compare":
        m = core.get("estore_compare") or {}
        sname = str(m.get("subject_name") or "电商竞品对标")
        comps = list(m.get("competitors") or [])
        plat_matrix = list(m.get("platform_matrix") or [])
        ledger = list(m.get("store_ledger") or [])
        cf = m.get("caliber_formal") or {}
        _d_add_cover(doc, subject=sname, title=meta["docx_prefix"], tag=meta["cover_tag"], subtitle=str(m.get("full_names") or sname), kpis=m.get("kpis") or [], gen_date=gen_date)
        _d_style_run(sec0.header.paragraphs[0].add_run(f"{sname} · {meta['docx_prefix']}"), size=8.0, color=_D_MUTED)

        _d_add_heading(doc, "一、电商渠道指标对比", "海内外规模、评分年限、闭店率与商标类别覆盖")
        _d_add_sub_heading(doc, "1.1 竞品核心电商与品牌指标横向矩阵")
        _d_add_table(
            doc,
            ["企业", "全球网店(内/外)", "海外占比", "商品数(概况)", "评分/最早开店", "在营/已下线", "商标(45类)"],
            [[c["short_name"], f"{c['total_global_stores']} ({c['domestic_stores']}/{c['foreign_stores']})", f"约 {c['foreign_share_pct']}%", f"{c['total_global_products']:,}", f"{c['ec_avg_rate_display']} / {c['earliest_open']}", f"{c['active_count']} / {c['expired_count']} ({c['expired_rate_pct']}%)", f"{c['tm_valid']:,}/{c['tm_count']:,} ({c['tm_class_count']}类)"] for c in comps],
            [2.1, 2.5, 1.7, 2.0, 2.8, 2.6, 3.3],
        )
        if figs:
            _d_add_sub_heading(doc, f"1.2 多维度横向对标可视化图谱（共 {len(figs)} 图）")
            for i, (ftitle, fpng) in enumerate(figs, start=1):
                _d_add_figure(doc, f"图 {i}：{ftitle}", fpng)

        cn_nums = ["一", "二", "三", "四", "五", "六"]
        ch_idx = 2
        if plat_matrix:
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、海内外电商平台覆盖对照矩阵（共 {len(plat_matrix)} 个渠道）",
                "清晰区分国内主流货架电商、跨境出海平台与重合交锋阵地",
            )
            ch_idx += 1
            comp_cols = [c["short_name"] for c in comps]
            w_comp = round(7.6 / max(1, len(comp_cols)), 2)
            _d_add_table(
                doc,
                ["区域", "平台/渠道", "渠道类型"] + comp_cols + ["竞争格局"],
                [
                    [row.get("region"), row.get("platform"), row.get("kind")]
                    + [(row.get("by_company") or {}).get(cn, "未检出") for cn in comp_cols]
                    + [row.get("overlap_tag")]
                    for row in plat_matrix
                ],
                [1.8, 2.4, 2.4] + [w_comp] * len(comp_cols) + [2.8],
            )

        if ledger:
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、在营与已下线网店全量生命周期审计台账（共 {len(ledger)} 家）",
                "已下线店铺置顶标注，完整呈现开店年限、在售商品广度与流量沉淀差异",
            )
            ch_idx += 1
            _d_add_table(
                doc,
                ["企业", "店铺名称", "平台(站点)", "开店时间/店龄", "状态", "SKU", "粉丝数", "样本销售额"],
                [[r["short_name"], r["shop_name"], r["platform"], f"{r['open_time']} ({r['tenure_display']})", r["status"], r["sku_count"], r["fans_display"], r["sales_display"]] for r in ledger[:40]],
                [1.6, 3.8, 2.0, 2.6, 1.4, 1.2, 1.9, 2.5],
            )

        if comps:
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、品牌组合、45 类商标类别覆盖壁垒与集团经营主体对比",
                "对比品牌品类广度、国际分类 45 类全类商标覆盖与核心对外投资子公司职能架构",
            )
            _d_add_sub_heading(doc, f"{ch_idx}.1 品牌组合、口碑评分与主营品类对比")
            _d_add_table(
                doc,
                ["企业", "平均评分", "最早开店/年限", "产品画像SKU", "核心品牌家族", "代表性主营品类"],
                [
                    [
                        c["short_name"],
                        c.get("ec_avg_rate_display"),
                        f"{c.get('earliest_open', '-')}（{c.get('earliest_tenure_display', '-')}）",
                        f"{int(c.get('ec_item_count') or 0):,}",
                        "、".join(b.get("brand_family", "") for b in (c.get("brand_portfolio") or [])[:5] if b.get("brand_family")) or "-",
                        c.get("top_categories_display"),
                    ]
                    for c in comps
                ],
                [1.8, 1.6, 2.8, 2.0, 3.6, 5.2],
            )
            _d_add_sub_heading(doc, f"{ch_idx}.2 商标 45 类防御体系横向对照")
            _d_add_table(
                doc,
                ["企业", "商标总量", "当前有效", "无效/失效", "有效率(推算)", "45类覆盖", "缺失国际分类"],
                [
                    [
                        c["short_name"],
                        f"{int(c.get('tm_count') or 0):,}",
                        f"{int(c.get('tm_valid') or 0):,}",
                        f"{int(c.get('tm_invalid') or 0):,}",
                        f"约 {c.get('tm_valid_rate_pct', '-')}%",
                        f"{c.get('tm_class_count', 0)}/45类",
                        "、".join(c.get("tm_missing_classes") or []) or "无空白（全覆盖）",
                    ]
                    for c in comps
                ],
                [1.8, 1.8, 1.8, 1.8, 2.0, 1.8, 6.0],
            )
            sub_inv_rows = [
                [c["short_name"], ir.get("name"), ir.get("role_tag"), ir.get("ratio_display"), ir.get("reg_capital_display"), ir.get("oper_status")]
                for c in comps
                for ir in (c.get("invest_records") or [])[:8]
            ]
            if sub_inv_rows:
                _d_add_sub_heading(doc, f"{ch_idx}.3 核心对外投资子公司经营主体对比（各企前 8 家）")
                _d_add_table(
                    doc,
                    ["母公司", "对外投资子公司全称", "业务职能归类", "持股比例", "注册资本", "经营状态"],
                    sub_inv_rows,
                    [1.8, 5.2, 2.8, 2.2, 2.6, 2.4],
                )

        _d_add_heading(doc, "口径与边界", "数据范围、参考依据与阅读提示")
        _d_add_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.4, 13.6])

        _d_add_heading(doc, "指标口径与专业术语注释", "")
        _d_add_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in SCENARIO_GLOSSARY["compare"]], [4.2, 12.8])

    elif mode == "crossborder":
        m = core.get("estore_crossborder") or {}
        p = dict(m.get("profile") or {})
        ent_name = str(m.get("subject_name") or p.get("name") or "目标企业")
        cf = m.get("caliber_formal") or {}
        _d_add_cover(doc, subject=ent_name, title=meta["docx_prefix"], tag=meta["cover_tag"], subtitle=f"注册资本 {p.get('reg_capital', '-')} · 成立日期 {p.get('found_time', '-')}", kpis=m.get("kpis") or [], gen_date=gen_date)
        _d_style_run(sec0.header.paragraphs[0].add_run(f"{ent_name} · {meta['docx_prefix']}"), size=8.0, color=_D_MUTED)

        _d_add_heading(doc, "一、海内外渠道结构与可视化图表", "渠道占比、开店年份闭店队列、SKU广度与商标状态")
        _d_add_table(
            doc,
            ["渠道维度", "登记网店数与占比", "商品数", "覆盖平台 / 备注"],
            [
                ["国内渠道", f"{p.get('domestic_stores', 0)} 家（约 {p.get('domestic_share_pct', 0)}%）", f"{p.get('domestic_products', 0):,} 件", "、".join([*(p.get("domestic_platforms") or []), *(p.get("channel_types") or [])]) or "-"],
                ["跨境/海外", f"{p.get('foreign_stores', 0)} 家（约 {p.get('foreign_share_pct', 0)}%）", f"{p.get('foreign_products', 0):,} 件", "、".join(p.get("foreign_platforms") or []) or "暂未在母体公开登记"],
                ["产品画像汇总", f"{p.get('ec_shop_number', 0)} 家", f"{p.get('ec_item_count', 0):,} 款", f"平均评分 {p.get('ec_avg_rate_display', '-')} · 最早开店 {p.get('earliest_open', '-')}"],
            ],
            [2.8, 3.6, 2.4, 8.2],
        )
        for i, (ftitle, fpng) in enumerate(figs, start=1):
            _d_add_figure(doc, f"图 {i}：{ftitle}", fpng)

        _d_add_heading(doc, "二、网店生命周期与 45 类商标类别覆盖明细", "区隔在营与已下线店铺，排查确权博弈状态")
        stores = list(p.get("stores") or [])
        _d_add_table(
            doc,
            ["店铺名称", "平台", "开店时间/店龄", "状态", "在售SKU", "粉丝数", "样本销售额"],
            [[s.get("店铺名称"), s.get("平台（链接推断）"), f"{s.get('开店时间')} ({s.get('开店年限')})", s.get("状态"), s.get("在售商品数"), s.get("粉丝数"), s.get("销售额")] for s in stores],
            [4.0, 1.8, 2.8, 1.5, 1.5, 2.2, 3.2],
        )
        _d_add_table(
            doc,
            ["商标法律状态", "件数", "占比(推算)", "关注标记"],
            [[r["status"], f"{r['count']:,}", f"约 {r['share_pct']}%", r["risk_flag"]] for r in (m.get("tm_status_rows") or [])],
            [6.4, 3.2, 3.4, 4.0],
        )
        inv_recs = list(p.get("invest_records") or [])
        if inv_recs:
            _d_add_heading(doc, "三、集团对外投资子公司与分支机构底座", f"共核查 {p.get('invest_total', len(inv_recs))} 家对外投资企业与 {p.get('branch_total', 0)} 家分支机构")
            _d_add_table(
                doc,
                ["子公司全称", "职能归类", "持股比例", "注册资本", "成立日期", "状态"],
                [[ir["name"], ir["role_tag"], ir["ratio_display"], ir["reg_capital_display"], ir["found_time"], ir["oper_status"]] for ir in inv_recs[:14]],
                [5.0, 2.8, 2.2, 2.4, 2.2, 2.4],
            )

        _d_add_heading(doc, "口径与边界", "数据范围、参考依据与注意事项")
        _d_add_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.4, 13.6])

        _d_add_heading(doc, "指标口径与专业术语注释", "")
        _d_add_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in SCENARIO_GLOSSARY["crossborder"]], [4.2, 12.8])

    else:  # standard enterprise mode
        from v2_visual_kit import _extract_caliber
        model = core.get("estore_channel") or {}
        forensics = core.get("estore_forensics") if isinstance(core.get("estore_forensics"), Mapping) else {}
        lifecycle = model.get("lifecycle") if isinstance(model.get("lifecycle"), Mapping) else {}
        subj = payload.get("subject") or {}
        ent_name = str(model.get("subject_name") or subj.get("enterprise") or "目标企业")
        cf = _extract_caliber(payload)
        kpis_list = list(model.get("kpis") or payload.get("metrics") or [])
        _d_add_cover(doc, subject=ent_name, title=meta["docx_prefix"], tag=meta["cover_tag"], subtitle="单企业与集团运营主体网店矩阵及生命周期核查", kpis=kpis_list, gen_date=gen_date)
        _d_style_run(sec0.header.paragraphs[0].add_run(f"{ent_name} · {meta['docx_prefix']}"), size=8.0, color=_D_MUTED)

        _d_add_heading(doc, "一、网店数量及渠道分布", "汇总母公司及运营主体网店规模、平台结构、存续年限与流量分布")
        table_kpis = kpis_list[:8]
        density_metric = next(
            (
                k for k in payload.get("metrics") or []
                if k.get("label") == "网店概况商品数" and k.get("delta")
            ),
            None,
        )
        if density_metric and all(k.get("label") != density_metric["label"] for k in table_kpis):
            table_kpis.append(density_metric)
        if table_kpis:
            _d_add_sub_heading(doc, "1.1 核心渠道运营指标一览")
            _d_add_table(
                doc,
                ["核心指标", "统计结果", "口径与业务解读"],
                [
                    [
                        k.get("label", "-"), k.get("value", "-"),
                        "。".join(str(k[key]) for key in ("hint", "delta") if k.get(key)) or "-",
                    ]
                    for k in table_kpis
                ],
                [4.2, 3.6, 9.2],
            )
        plat_actual = [p for p in (model.get("platform_actual_counts") or lifecycle.get("platform_actual_counts") or []) if isinstance(p, Mapping) and int(p.get("total") or 0) > 0]
        if plat_actual:
            _d_add_sub_heading(doc, "1.2 实采网店平台分布统计")
            _d_add_table(
                doc,
                ["电商平台", "在营店铺数", "已下线店铺数", "合计实采店铺"],
                [[p.get("platform"), f"{int(p.get('active') or 0)} 家", f"{int(p.get('expired') or 0)} 家", f"{int(p.get('total') or 0)} 家"] for p in plat_actual],
                [5.0, 4.0, 4.0, 4.0],
            )
        if figs:
            _d_add_sub_heading(doc, f"1.3 渠道矩阵与流量规模可视化图谱（共 {len(figs)} 图）")
            for i, (ftitle, fpng) in enumerate(figs, start=1):
                _d_add_figure(doc, f"图 {i}：{ftitle}", fpng)

        cn_nums = ["一", "二", "三", "四", "五", "六"]
        ch_idx = 2
        stores = list(model.get("stores") or [])
        store_table_raw = list(core.get("store_table") or [])
        if stores or store_table_raw:
            row_src = stores if stores else store_table_raw
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、关联网店全量明细与生命周期核验（共 {len(row_src)} 家）",
                "按母公司本级与核心运营主体独立分列，完整核验开店年限、状态、粉丝与样本销量",
            )
            ch_idx += 1
            if stores:
                st_rows = [
                    [
                        s.get("entity_group", "母公司本级"),
                        s.get("shop_name"),
                        s.get("platform"),
                        f"{s.get('open_time', '-')} ({s.get('tenure_display', '-')})",
                        s.get("status"),
                        s.get("sku_count", "-"),
                        s.get("fans_display"),
                        f"{s.get('favorable_rate', '-')} / {s.get('score', '-')}",
                        s.get("sales_amount_display"),
                    ]
                    for s in stores
                ]
            else:
                st_rows = [
                    [
                        s.get("所属主体", "母公司本级"),
                        s.get("店铺名称"),
                        s.get("平台（链接推断）"),
                        f"{s.get('开店时间', '-')} ({s.get('开店年限', '-')})",
                        s.get("状态"),
                        s.get("在售商品数", "-"),
                        s.get("粉丝数"),
                        f"{s.get('好评率', '-')} / {s.get('综合评分', '-')}",
                        s.get("销售额"),
                    ]
                    for s in store_table_raw
                ]
            _d_add_table(
                doc,
                ["所属主体", "店铺名称", "平台", "开店时间/店龄", "状态", "SKU", "粉丝数", "好评/评分", "样本销售额"],
                st_rows,
                [2.4, 3.0, 1.2, 2.2, 1.1, 1.1, 1.7, 2.2, 2.1],
            )

        sub_profiles = [x for x in (forensics.get("subsidiary_ec_profiles") or []) if isinstance(x, Mapping)]
        cross_verifs = [x for x in (forensics.get("cross_verifications") or []) if isinstance(x, Mapping)]
        findings = [x for x in (forensics.get("findings") or []) if isinstance(x, Mapping)]
        if sub_profiles or cross_verifs or findings:
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、集团相关店铺及运营主体核查",
                "厘清母公司本级与核心运营子公司网店分工，联动工商投资底座交叉核对",
            )
            cur_c = ch_idx
            ch_idx += 1
            s_idx = 1
            if sub_profiles:
                _d_add_sub_heading(doc, f"{cur_c}.{s_idx} 核心运营主体电商补采画像（共 {len(sub_profiles)} 家主体）")
                s_idx += 1
                _d_add_table(
                    doc,
                    ["运营主体全称", "关联口径", "标称店铺/商品", "评分/最早开店", "覆盖平台与主营类目"],
                    [
                        [
                            sp.get("subsidiary"),
                            sp.get("relation"),
                            f"{sp.get('shop_count', '-')} 店 / {sp.get('item_count', '-')} 商品",
                            f"{sp.get('avg_rate', '-')} / {sp.get('earliest_open', '-')}",
                            f"{'、'.join(sp.get('sources') or []) or '-'}｜{sp.get('categories') or '-'}",
                        ]
                        for sp in sub_profiles
                    ],
                    [3.6, 2.8, 2.8, 2.8, 5.0],
                )
            if cross_verifs:
                _d_add_sub_heading(doc, f"{cur_c}.{s_idx} 关联主体与品牌底座多维核验")
                s_idx += 1
                _d_add_table(
                    doc,
                    ["核验维度", "数据来源", "核查结果", "关注级别"],
                    [
                        [
                            cv.get("核验维度"),
                            cv.get("数据来源") or cv.get("来源MCP") or "公开工商与商标数据",
                            cv.get("核查结果"),
                            cv.get("关注级别"),
                        ]
                        for cv in cross_verifs
                    ],
                    [3.4, 2.8, 8.8, 2.0],
                )
            if findings:
                _d_add_sub_heading(doc, f"{cur_c}.{s_idx} 店铺经营状态与运营主体")
                _d_add_table(
                    doc,
                    ["分析维度", "核查事项", "关注级别", "客观事实依据", "运营建议"],
                    [
                        [f.get("layer"), f.get("title"), f.get("risk_level"), f.get("evidence"), f.get("action")]
                        for f in findings
                    ],
                    [2.2, 2.8, 1.8, 5.4, 4.8],
                )

        tm_sum = forensics.get("trademark_summary") if isinstance(forensics.get("trademark_summary"), Mapping) else {}
        tm_stat = dict(tm_sum.get("tm_status_stat") or {})
        if int(tm_sum.get("tm_count") or 0) > 0:
            _d_add_heading(
                doc,
                f"{cn_nums[ch_idx - 1]}、主体商标品牌防御底座与法律状态体检",
                f"商标总量 {int(tm_sum.get('tm_count') or 0):,} 件，当前有效 {int(tm_sum.get('tm_valid') or 0):,} 件，覆盖 {tm_sum.get('tm_class_count', 0)}/45 国际分类",
            )
            cur_c = ch_idx
            ch_idx += 1
            tm_tot = int(tm_sum.get("tm_count") or 0) or 1
            _d_add_sub_heading(doc, f"{cur_c}.1 商标类别覆盖核心规模指标")
            _d_add_table(
                doc,
                ["商标总量", "当前有效商标", "无效/失效商标", "本年新申请", "45类覆盖数", "缺失国际分类"],
                [[
                    f"{int(tm_sum.get('tm_count') or 0):,} 件",
                    f"{int(tm_sum.get('tm_valid') or 0):,} 件",
                    f"{int(tm_sum.get('tm_invalid') or 0):,} 件",
                    f"{int(tm_sum.get('tm_this_year') or 0):,} 件",
                    f"{tm_sum.get('tm_class_count', 0)}/45 类",
                    "、".join(tm_sum.get("tm_missing_classes") or []) or "全覆盖（无空白）",
                ]],
                [2.6, 2.8, 2.8, 2.4, 2.4, 4.0],
            )
            tm_sorted = sorted(((str(k), int(v)) for k, v in tm_stat.items() if int(v or 0) > 0), key=lambda kv: kv[1], reverse=True)
            if tm_sorted:
                _d_add_sub_heading(doc, f"{cur_c}.2 商标法律状态明细分布（共 {len(tm_sorted)} 类状态）")
                _d_add_table(
                    doc,
                    ["#", "商标法律状态", "商标件数", "占总量比例（推算）"],
                    [[str(i), st_k, f"{st_v:,} 件", f"约 {st_v * 100.0 / tm_tot:.1f}%"] for i, (st_k, st_v) in enumerate(tm_sorted, start=1)],
                    [1.2, 8.2, 3.8, 3.8],
                )

        _d_add_heading(doc, "口径与边界", "数据范围、参考依据与注意事项")
        _d_add_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.4, 13.6])

        _d_add_heading(doc, "指标口径与专业术语注释", "")
        _d_add_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in DOMAIN_GLOSSARY], [4.2, 12.8])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. Executive IM Markdown Brief Renderer (Compare & Cross-Border)
# --------------------------------------------------------------------------- #

def render_scenario_brief_markdown(payload: Mapping[str, Any]) -> str:
    mode = resolve_scenario_mode(payload)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    if mode == "compare":
        m = core.get("estore_compare") or {}
        sname = str(m.get("subject_name") or "电商竞品对标")
        cf = m.get("caliber_formal") or {}
        hyg = m.get("data_hygiene") or {}
        comps = list(m.get("competitors") or [])
        lines: List[str] = [
            f"# 电商网店竞品对标速报 · {sname}",
            "",
            "## 一、各企业店铺对比",
            "",
        ]
        for c in (m.get("executive_highlights") or [])[:4]:
            lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
        lines.extend([
            "",
            "## 二、口径与边界",
            "",
            f"- **数据范围**：{cf.get('data_scope', '-')}",
            f"- **参考依据**：{cf.get('reference_basis', '-')}",
            f"- **需要注意的点**：{cf.get('attention_text', '-')}",
            "",
            "## 三、竞品核心电商与品牌指标横向对照",
            "",
            "| 对标企业 | 全球网店(内/外) | 海外占比 | 全球商品(概况) | 平均评分 / 最早开店 | 实采在营 / 已下线(闭店率) | 有效/总商标(45类) | 对外投资/分支 |",
            "| --- | --- | ---: | ---: | --- | --- | --- | --- |",
        ])
        for c in comps:
            lines.append(
                f"| **{c['short_name']}** | `{c['total_global_stores']} ({c['domestic_stores']}/{c['foreign_stores']})` | `约 {c['foreign_share_pct']}%` | `{c['total_global_products']:,}` | `{c['ec_avg_rate_display']} / {c['earliest_open']}` | `{c['active_count']} / {c['expired_count']} ({c['expired_rate_pct']}%)` | `{c['tm_valid']:,}/{c['tm_count']:,} ({c['tm_class_count']}类)` | `{c['invest_total']} / {c['branch_total']}` |"
            )
        lines.extend([
            "",
            "## 四、数据问题发现以及处理方式",
            "",
            f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
        ])
        for fa in (hyg.get("findings_and_actions") or []):
            lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
        lines.extend(["", "## 五、指标口径与专业术语注释", ""])
        for t, d in SCENARIO_GLOSSARY["compare"]:
            lines.append(f"- **{t}**：{d}")
        lines.extend(["", "---", f"注：完整交互式对比看板、矢量图表与可编辑 Office 台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成日期：{gen_date}）。"])
        return sanitize_scope_copy("\n".join(lines).rstrip() + "\n")

    # crossborder
    m = core.get("estore_crossborder") or {}
    p = dict(m.get("profile") or {})
    ent_name = str(m.get("subject_name") or p.get("name") or "目标企业")
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    metrics = list(payload.get("metrics") or [])
    lines = [
        f"# 跨境电商与品牌保护速报 · {ent_name}",
        "",
        "## 一、店铺核查结果",
        "",
    ]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{cf.get('data_scope', '-')}",
        f"- **参考依据**：{cf.get('reference_basis', '-')}",
        f"- **需要注意的点**：{cf.get('attention_text', '-')}",
        "",
        "## 三、核心量化指标一览",
        "",
        "| 指标 | 数值 | 口径说明 |",
        "| --- | --- | --- |",
    ])
    for mt in metrics:
        lines.append(f"| **{mt.get('label', '-')}** | `{mt.get('value', '-')}` | {sanitize_scope_copy(mt.get('hint', '-'))} |")
    lines.extend([
        "",
        "## 四、在营与已下线店铺审计速览",
        "",
        f"- **在营店铺（{p.get('active_count', 0)} 家）**：{'、'.join(str(s.get('店铺名称', '-')) for s in (p.get('active_stores') or [])[:8]) or '-'}",
        f"- **已下线店铺（{p.get('expired_count', 0)} 家）**：{'、'.join(str(s.get('店铺名称', '-')) + '(' + str(s.get('开店时间', '-')) + ')' for s in (p.get('expired_stores') or [])[:8]) or '无已下线记录'}",
        "",
        "## 五、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
    ])
    for fa in (hyg.get("findings_and_actions") or []):
        lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
    lines.extend(["", "## 六、指标口径与专业术语注释", ""])
    for t, d in SCENARIO_GLOSSARY["crossborder"]:
        lines.append(f"- **{t}**：{d}")
    lines.extend(["", "---", f"注：完整交互式审计看板、45 类商标矩阵、矢量图表与可编辑 Office 台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成日期：{gen_date}）。"])
    return sanitize_scope_copy("\n".join(lines).rstrip() + "\n")
