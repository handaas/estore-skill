#!/usr/bin/env python3
"""Offline interactive E-Store Channel Operations & Verification Board HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from estore_channel_model import build_estore_channel_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def render_estore_board_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline E-Store Matrix & Operations Board HTML."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    enabled = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    ext_on = bool(enabled.get("extended_enabled", True))
    deep_on = bool(enabled.get("deep_probe_enabled", False))
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}
    forensics = core.get("estore_forensics") if isinstance(core.get("estore_forensics"), Mapping) else {}
    model = core.get("estore_channel") or build_estore_channel_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    charts: List[str] = []
    if model.get("platforms"):
        charts.append(
            _chart_block(
                "电商平台覆盖广度",
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    "names": [p["platform"] for p in model["platforms"]],
                    "values": [p["count"] for p in model["platforms"]],
                },
            )
        )
    sales_stores = [s for s in (model.get("stores") or []) if s.get("sales_amount_num", 0) > 0]
    if sales_stores:
        top_s = sorted(sales_stores, key=lambda x: x["sales_amount_num"], reverse=True)[:8][::-1]
        charts.append(
            _chart_block(
                "当前页关联网店销售额样本对比（严禁外推全网GMV）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [str(s["shop_name"])[:16] for s in top_s],
                    "values": [s["sales_amount_num"] for s in top_s],
                },
            )
        )
    if not charts:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        charts.append(
            _chart_block(
                "网店维度证据覆盖度（样本销量不外推全司 GMV）",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<div class="chart-grid">{"".join(charts)}</div>'

    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(k["label"])}</div>'
        f'<div class="kv">{_esc(k["value"])}</div>'
        f'<div class="kh">{_esc(k["hint"])}</div></div>'
        for k in model.get("kpis") or []
    )
    disc_html = (
        '<div class="notice">'
        + "".join(f'<div>• {_esc(d)}</div>' for d in model.get("disclosures") or [])
        + "</div>"
    )
    sub_agg = model.get("subsidiary_aggregation") if isinstance(model.get("subsidiary_aggregation"), Mapping) else {}
    sub_agg_html = ""
    if sub_agg.get("triggered"):
        sub_list = [x for x in (sub_agg.get("subsidiaries") or []) if isinstance(x, Mapping)]
        parent_row = (
            f'<tr><td><span class="badge">母公司本级</span></td>'
            f'<td><strong>{_esc(sub_agg.get("parent_entity") or model.get("subject_name"))}</strong></td>'
            f'<td>查询主体本级</td>'
            f'<td>{_esc(sub_agg.get("parent_store_count", 0))}</td>'
            f'<td>-</td><td>-</td><td>-</td></tr>'
        )
        sub_tr = "".join(
            f'<tr><td><span class="badge" style="background:#fef3c7;color:#92400e;">核心运营主体</span></td>'
            f'<td><strong>{_esc(x.get("entity"))}</strong></td>'
            f'<td>{_esc(x.get("relation"))}</td>'
            f'<td>{_esc(x.get("fetched_store_count", 0))}（标称 {_esc(x.get("profile_shop_count", "-"))}）</td>'
            f'<td>{_esc(x.get("profile_item_count", "-"))}</td>'
            f'<td>{_esc(x.get("avg_rate", "-"))} / {_esc(x.get("earliest_open", "-"))}</td>'
            f'<td>{_esc(x.get("categories", "-"))}</td></tr>'
            for x in sub_list
        )
        sub_agg_html = (
            '<div class="card">'
            '<div class="panel-title">集团母公司与核心运营主体网店分布对照（分主体独立列示）</div>'
            f'<div style="font-size:12px;color:var(--muted);margin-bottom:10px;">{_esc(sub_agg.get("trigger_reason"))}；{_esc(sub_agg.get("dedup_note"))}</div>'
            '<table><thead><tr><th>层级标注</th><th>主体全称</th><th>关联性质</th><th>采得明细/标称店数</th><th>在售商品数</th><th>评分 / 最早开店</th><th>核心类目</th></tr></thead>'
            f'<tbody>{parent_row}{sub_tr}</tbody></table></div>'
        )

    entity_opts = list(dict.fromkeys(str(s.get("entity_group") or "母公司本级") for s in (model.get("stores") or [])))
    ent_sel_html = (
        '<select id="entSel" onchange="filterEstore()"><option value="">全部主体</option>'
        + "".join(f'<option value="{_esc(e)}">{_esc(e)}</option>' for e in entity_opts)
        + '</select>'
    )
    store_rows = "".join(
        f'<tr data-status="{_esc(s["status"])}" data-entity="{_esc(s.get("entity_group", "母公司本级"))}">'
        f'<td><span class="badge" style="{"background:#fef3c7;color:#92400e;" if s.get("entity_group", "母公司本级") != "母公司本级" else ""}">{_esc(s.get("entity_group", "母公司本级"))}</span></td>'
        f'<td><strong>{_esc(s["shop_name"])}</strong></td>'
        f'<td>{_esc(s["owner"])}</td>'
        f'<td><span class="badge">{_esc(s["relation_note"])}</span></td>'
        f'<td>{_esc(s["open_time"])}</td>'
        f'<td>{_esc(s["status"])}</td>'
        f'<td>{_esc(s["sales_amount_display"])}</td>'
        f'<td>{_esc(s["fans_display"])}</td>'
        f'<td>{_esc(s["score"])}</td></tr>'
        for s in model.get("stores") or []
    ) or '<tr><td colspan="9" style="color:#64748b;">当前未返回关联网店记录。</td></tr>'

    indep_card_html = ""
    if ext_on:
        indep_rows = "".join(
            f'<tr><td><strong>{_esc(s["site_name"])}</strong></td><td>{_esc(s["url"])}</td>'
            f'<td>{_esc(s["platform_tech"])}</td><td>{_esc(s["country"])}</td><td>{_esc(s["owner"])}</td></tr>'
            for s in model.get("indep_sites") or []
        ) or '<tr><td colspan="5" style="color:#64748b;">本次未返回独立站网店扩展记录。</td></tr>'
        indep_card_html = f'<div class="card"><div class="panel-title">独立站与跨境站点扩展线索</div><table><thead><tr><th>站点名称</th><th>链接/域名</th><th>建站形态</th><th>市场区域</th><th>主体关联提示</th></tr></thead><tbody>{indep_rows}</tbody></table></div>'

    hygiene_html = (
        f'<div class="notice" style="border-left-color:#0284c7;background:var(--badge);color:var(--badge-fg);">'
        f'<strong>数据问题发现以及处理方式：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    forensics_html = ""
    if findings or cross_rows:
        f_tr = "".join(
            f'<tr><td><span class="badge">{_esc(f.get("layer"))}</span></td><td><strong>{_esc(f.get("title"))}</strong></td>'
            f'<td>{_esc(f.get("risk_level"))}</td><td>{_esc(f.get("evidence"))}</td><td>{_esc(f.get("action"))}</td></tr>'
            for f in findings
        )
        c_tbl = ""
        if deep_on and cross_rows:
            c_tr = "".join(
                f'<tr><td><strong>{_esc(c.get("核验维度"))}</strong></td><td><code>{_esc(c.get("来源MCP"))}</code></td><td>{_esc(c.get("核查结果"))}</td><td><span class="badge">{_esc(c.get("关注级别"))}</span></td></tr>'
                for c in cross_rows
            )
            c_tbl = f'<div class="panel-title" style="margin-top:14px;">子公司归属与商标底座交叉核验</div><table><thead><tr><th>核验维度</th><th>数据来源</th><th>核查结果</th><th>关注级别</th></tr></thead><tbody>{c_tr}</tbody></table>'
        forensics_html = (
            '<div class="card"><div class="panel-title">关联网店归属剥离与渠道穿透研判</div>'
            f'<table><thead><tr><th>层级</th><th>研判主题</th><th>关注级别</th><th>客观事实依据</th><th>运营建议</th></tr></thead><tbody>{f_tr}</tbody></table>'
            f'{c_tbl}</div>'
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · 网店渠道生态与店铺运营看板</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.85;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.kl{{font-size:12px;color:var(--muted);}}.kv{{font-size:22px;font-weight:700;color:var(--navy);margin:4px 0;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);}}
.chart-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:16px;}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:15px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-canvas{{width:100%;height:280px;}}
.filter-bar{{display:flex;gap:10px;margin-bottom:10px;}}
.filter-bar input,.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:13px;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}}th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;}}td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11.5px;}}
@media print{{.actions,.filter-bar{{display:none !important;}}}}
</style>
</head>
<body>
<div class="topbar">
  <div>
    <h1>{_esc(model.get('subject_name'))} · 网店渠道矩阵与运营核验看板</h1>
    <div class="sub">生成时间：{_esc(model.get('generated_at'))} | 严格区分“关联网店”与“查询主体自营” | 离线自包含</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn" onclick="window.print()">打印/导出 PDF</button>
  </div>
</div>
<div class="wrap">
  {hygiene_html}
  {disc_html}
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {sub_agg_html}
  {forensics_html}
  <div class="card">
    <div class="panel-title">关联网店当前响应明细与归属核验</div>
    <div class="filter-bar">
      <input id="qStore" type="search" placeholder="筛选店铺、所属主体或所属企业..." oninput="filterEstore()">
      {ent_sel_html}
      <select id="stSel" onchange="filterEstore()"><option value="">全部状态</option><option value="在营">在营</option><option value="已下线">已下线</option></select>
    </div>
    <table><thead><tr><th>所属主体</th><th>店铺名称</th><th>所属企业</th><th>关联性质说明</th><th>开店时间</th><th>状态</th><th>销售额样本</th><th>粉丝数</th><th>评分</th></tr></thead><tbody id="storeBody">{store_rows}</tbody></table>
  </div>
  {indep_card_html}
</div>
<script>{vendor_js}</script>
<script>
function filterEstore(){{
  var q=(document.getElementById('qStore').value||'').trim().toLowerCase();
  var st=document.getElementById('stSel').value||'';
  var entEl=document.getElementById('entSel');
  var ent=entEl?(entEl.value||''):'';
  document.querySelectorAll('#storeBody tr[data-status]').forEach(function(tr){{
    var ok=(!q||tr.textContent.toLowerCase().indexOf(q)>=0)&&(!st||tr.getAttribute('data-status')===st)&&(!ent||tr.getAttribute('data-entity')===ent);
    tr.style.display=ok?'':'none';
  }});
}}
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function')return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var c=frame.querySelector('.chart-canvas');
    if(!c)return;
    try{{
      var spec=JSON.parse(c.getAttribute('data-spec')||'null');
      var opt=handaasChartOption(spec);
      if(!opt)return;
      c.style.display='block';
      var chart=echarts.init(c);
      chart.setOption(opt);
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-static');if(st)st.style.display='none';
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    if 'class="chart-canvas"' in html_doc:
        return embed_static_charts(html_doc, vendor_path)
    return html_doc


def write_estore_board_html(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_estore_board_html(payload), encoding="utf-8")
    return out
