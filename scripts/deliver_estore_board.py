#!/usr/bin/env python3
"""Offline interactive E-Store Channel Operations, Lifecycle Audit & Verification Board HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from estore_channel_model import build_estore_channel_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _chart_block(title: str, subtitle: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">矢量图表</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _status_pill(status: str) -> str:
    s = str(status or "-")
    if "在营" in s:
        return '<span class="pill-ok">在营</span>'
    if any(k in s for k in ("下线", "关", "停", "注")):
        return '<span class="pill-risk">已下线</span>'
    return f'<span class="badge">{_esc(s)}</span>'


def render_estore_board_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline E-Store Matrix, Lifecycle Audit & Operations Board HTML."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    enabled = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    deep_on = bool(enabled.get("deep_probe_enabled", False))
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}
    forensics = core.get("estore_forensics") if isinstance(core.get("estore_forensics"), Mapping) else {}
    model = core.get("estore_channel") or build_estore_channel_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    lifecycle = model.get("lifecycle") if isinstance(model.get("lifecycle"), Mapping) else {}
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    charts: List[str] = []
    # Chart 1: Real store counts by platform (guard against degenerate 1-bar platform distribution)
    plat_actual = [
        p for p in (model.get("platform_actual_counts") or lifecycle.get("platform_actual_counts") or [])
        if isinstance(p, Mapping) and int(p.get("total") or 0) > 0
    ]
    if len(plat_actual) >= 2:
        has_exp_plat = any(int(p.get("expired") or 0) > 0 for p in plat_actual)
        if has_exp_plat:
            plat_spec: Dict[str, Any] = {
                "type": "bar",
                "orient": "v",
                "stack": "plat",
                "unit": "家",
                "names": [str(p["platform"]) for p in plat_actual],
                "series": [
                    {"name": "在营店铺", "data": [int(p.get("active") or 0) for p in plat_actual], "color": "#059669"},
                    {"name": "已下线店铺", "data": [int(p.get("expired") or 0) for p in plat_actual], "color": "#d97706"},
                ],
            }
            plat_title = "实采网店平台分布（在营 vs 已下线）"
        else:
            plat_spec = {
                "type": "bar",
                "orient": "v",
                "unit": "家",
                "names": [str(p["platform"]) for p in plat_actual],
                "series": [
                    {"name": "在营店铺", "data": [int(p.get("active") or p.get("total") or 0) for p in plat_actual], "color": "#059669"},
                ],
            }
            plat_title = "实采在营网店平台分布（家）"
        charts.append(
            _chart_block(
                plat_title,
                "按店铺链接域名与站点特征精准还原渠道平台分布",
                "bar",
                plat_spec,
            )
        )
    else:
        # Fallback to multi-bucket channel entity group or trademark status breakdown so Chart 1 is never a degenerate 1-bar 100% chart
        ent_counts: Dict[str, int] = {}
        for s in (model.get("stores") or []):
            eg = str(s.get("entity_group") or "母公司本级")
            ent_counts[eg] = ent_counts.get(eg, 0) + 1
        tm_stat = dict(((forensics.get("trademark_summary") or {}).get("tm_status_stat")) or {})
        tm_items = sorted(((str(k), int(v)) for k, v in tm_stat.items() if int(v or 0) > 0), key=lambda kv: kv[1], reverse=True)[:7]
        if len(ent_counts) >= 2:
            ent_items = sorted(ent_counts.items(), key=lambda kv: kv[1], reverse=True)
            charts.append(
                _chart_block(
                    "集团各运营主体实采网店分布（家）",
                    "按母公司与核心运营主体拆分实采店铺归属结构",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "unit": "家",
                        "names": [k[:18] for k, _ in ent_items][::-1],
                        "values": [v for _, v in ent_items][::-1],
                    },
                )
            )
        elif len(tm_items) >= 2:
            charts.append(
                _chart_block(
                    "主体商标法律状态结构分布（件）",
                    "对照商标类别覆盖底座与确权分布状态",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "unit": "件",
                        "names": [k[:14] for k, _ in tm_items][::-1],
                        "values": [v for _, v in tm_items][::-1],
                    },
                )
            )

    # Chart 2: Open-Year Lifecycle Cohort (Active vs Expired)
    cohorts = [c for c in (lifecycle.get("open_year_cohorts") or []) if isinstance(c, Mapping) and int(c.get("total") or 0) > 0]
    if len(cohorts) >= 2:
        has_exp_yr = any(int(c.get("expired") or 0) > 0 for c in cohorts)
        yr_series = (
            [
                {"name": "在营店铺", "data": [int(c.get("active") or 0) for c in cohorts], "color": "#0284c7"},
                {"name": "已下线店铺", "data": [int(c.get("expired") or 0) for c in cohorts], "color": "#dc2626"},
            ]
            if has_exp_yr
            else [{"name": "在营店铺", "data": [int(c.get("active") or c.get("total") or 0) for c in cohorts], "color": "#0284c7"}]
        )
        charts.append(
            _chart_block(
                "网店开店年份队列与存续结构",
                "按开店年份追踪拓店节奏及各年份在营留存分布",
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    **({"stack": "yr"} if has_exp_yr else {}),
                    "unit": "家",
                    "names": [f"{c['year']}年" for c in cohorts],
                    "series": yr_series,
                },
            )
        )

    def _shop_label(store_obj: Mapping[str, Any], name_counts: Mapping[str, int]) -> str:
        nm = str(store_obj.get("shop_name") or "-")[:14]
        plat = str(store_obj.get("platform") or "").strip()
        if name_counts.get(str(store_obj.get("shop_name") or ""), 0) > 1 and plat and plat != "-":
            return f"{nm}({plat})"
        return nm

    # Chart 3: Top flagship stores by Fans (if >= 2 stores available)
    fans_stores = [s for s in (model.get("stores") or []) if float(s.get("fans_num") or 0) > 0]
    if len(fans_stores) >= 2 and len(charts) < 4:
        top_f = sorted(fans_stores, key=lambda x: float(x.get("fans_num") or 0), reverse=True)[:8][::-1]
        fn_cnt: Dict[str, int] = {}
        for s in top_f:
            k = str(s.get("shop_name") or "")
            fn_cnt[k] = fn_cnt.get(k, 0) + 1
        charts.append(
            _chart_block(
                "核心店铺粉丝规模对比（万人）",
                "仅统计当前列示已披露粉丝数店铺，反映头部旗舰店流量沉淀差异",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "unit": "万",
                    "names": [_shop_label(s, fn_cnt) for s in top_f],
                    "values": [round(float(s["fans_num"]) / 1e4, 2) for s in top_f],
                },
            )
        )

    # Chart 4: Prefer multi-bucket trademark legal status distribution (rich 6+ bars) or sales sample (>= 2 stores)
    tm_stat_all = dict(((forensics.get("trademark_summary") or {}).get("tm_status_stat")) or {})
    tm_chart_items = sorted(
        ((str(k), int(v)) for k, v in tm_stat_all.items() if int(v or 0) > 0),
        key=lambda kv: kv[1],
        reverse=True,
    )[:7]
    sales_stores = [s for s in (model.get("stores") or []) if float(s.get("sales_amount_num") or 0) > 0]
    if len(sales_stores) >= 3 and len(charts) < 4:
        top_s = sorted(sales_stores, key=lambda x: float(x["sales_amount_num"]), reverse=True)[:8][::-1]
        sn_cnt: Dict[str, int] = {}
        for s in top_s:
            k = str(s.get("shop_name") or "")
            sn_cnt[k] = sn_cnt.get(k, 0) + 1
        charts.append(
            _chart_block(
                "当前页关联网店销售额样本对比（万元）",
                "仅限当前分页披露样本，不代表企业全网 GMV 或年度营收",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "unit": "万",
                    "names": [_shop_label(s, sn_cnt) for s in top_s],
                    "values": [round(float(s["sales_amount_num"]) / 1e4, 1) for s in top_s],
                },
            )
        )
    elif len(tm_chart_items) >= 3 and len(charts) < 4:
        charts.append(
            _chart_block(
                "主体商标法律状态分布结构（件）",
                "基于公开商标登记底座统计已注册、审查中与异议/复审分布",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "unit": "件",
                    "names": [k[:14] for k, _ in tm_chart_items][::-1],
                    "values": [v for _, v in tm_chart_items][::-1],
                },
            )
        )
    elif len(sales_stores) >= 2 and len(charts) < 4:
        top_s = sorted(sales_stores, key=lambda x: float(x["sales_amount_num"]), reverse=True)[:8][::-1]
        sn_cnt2: Dict[str, int] = {}
        for s in top_s:
            k = str(s.get("shop_name") or "")
            sn_cnt2[k] = sn_cnt2.get(k, 0) + 1
        charts.append(
            _chart_block(
                "当前页关联网店销售额样本对比（万元）",
                "仅限当前分页披露样本，不代表企业全网 GMV 或年度营收",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "unit": "万",
                    "names": [_shop_label(s, sn_cnt2) for s in top_s],
                    "values": [round(float(s["sales_amount_num"]) / 1e4, 1) for s in top_s],
                },
            )
        )

    if not charts:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        charts.append(
            _chart_block(
                "网店维度证据覆盖度",
                "当前查询覆盖率指示（样本销量不外推全司 GMV）",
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

    # Store Lifecycle & Channel Mix Summary Card (rendered whenever stores or overseas info exists)
    lifecycle_html = ""
    if lifecycle.get("total_stores") or lifecycle.get("foreign_store_count"):
        lc_rows = [
            ("在营店铺 / 已下线店铺", f"在营 {lifecycle.get('active_count', 0)} 家 / 已下线 {lifecycle.get('expired_count', 0)} 家（在营率约 {lifecycle.get('active_rate_pct') if lifecycle.get('active_rate_pct') is not None else '-'}%，闭店率约 {lifecycle.get('expired_rate_pct') if lifecycle.get('expired_rate_pct') is not None else '-'}%）"),
            ("开店时间跨度与平均店龄", f"最早开店 {lifecycle.get('earliest_open_date', '-')} ｜ 最近开店 {lifecycle.get('latest_open_date', '-')} ｜ 平均店龄 {lifecycle.get('avg_tenure_years') if lifecycle.get('avg_tenure_years') is not None else '-'} 年（最长：「{lifecycle.get('longest_store_name', '-')}」）"),
        ]
        if lifecycle.get("foreign_store_count") is not None and int(lifecycle.get("foreign_store_count") or 0) > 0:
            lc_rows.append((
                "国内 vs 跨境海外渠道",
                f"国内 {lifecycle.get('domestic_store_count', 0)} 家（约 {lifecycle.get('domestic_share_pct', 0)}%，平台：{lifecycle.get('domestic_platforms', '-')}） / 海外 {lifecycle.get('foreign_store_count', 0)} 家（约 {lifecycle.get('foreign_share_pct', 0)}%，平台：{lifecycle.get('foreign_platforms', '-')}）",
            ))
        lc_tr = "".join(f'<tr><td style="width:24%;font-weight:700;">{_esc(k)}</td><td>{_esc(v)}</td></tr>' for k, v in lc_rows)
        lifecycle_html = (
            '<div class="card">'
            '<div class="panel-title"><span>网店生命周期、店龄沉淀与海内外渠道结构</span><span class="badge">存续审计</span></div>'
            f'<table><thead><tr><th>审计维度</th><th>核查结果</th></tr></thead><tbody>{lc_tr}</tbody></table>'
            '</div>'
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
            '<div class="panel-title"><span>集团母公司与核心运营主体网店分布对照（分主体独立列示）</span><span class="badge">独立口径</span></div>'
            f'<div style="font-size:12px;color:var(--muted);margin-bottom:10px;">{_esc(sub_agg.get("trigger_reason"))}；{_esc(sub_agg.get("dedup_note"))}</div>'
            '<table><thead><tr><th>层级标注</th><th>主体全称</th><th>关联性质</th><th>采得明细/标称店数</th><th>在售商品数</th><th>评分 / 最早开店</th><th>核心类目</th></tr></thead>'
            f'<tbody>{parent_row}{sub_tr}</tbody></table></div>'
        )

    stores_list = list(model.get("stores") or [])
    store_card_html = ""
    if stores_list:
        entity_opts = list(dict.fromkeys(str(s.get("entity_group") or "母公司本级") for s in stores_list))
        ent_sel_html = (
            '<select id="entSel" onchange="filterEstore()"><option value="">全部主体</option>'
            + "".join(f'<option value="{_esc(e)}">{_esc(e)}</option>' for e in entity_opts)
            + '</select>'
        )
        store_rows = "".join(
            f'<tr data-status="{_esc(s["status"])}" data-entity="{_esc(s.get("entity_group", "母公司本级"))}">'
            f'<td><span class="badge" style="{"background:#fef3c7;color:#92400e;" if s.get("entity_group", "母公司本级") != "母公司本级" else ""}">{_esc(s.get("entity_group", "母公司本级"))}</span></td>'
            f'<td><strong>{_esc(s["shop_name"])}</strong><div style="font-size:11px;color:var(--muted);">{_esc(s.get("categories") or "-")}</div></td>'
            f'<td>{_esc(s.get("platform") or "-")}</td>'
            f'<td>{_esc(s["owner"])}</td>'
            f'<td>{_esc(s["open_time"])}<div style="font-size:11px;color:var(--muted);">{_esc(s.get("tenure_display") or "-")}</div></td>'
            f'<td>{_status_pill(s["status"])}</td>'
            f'<td class="num-col">{_esc(s["fans_display"])}</td>'
            f'<td class="num-col">{_esc(s.get("favorable_rate") or "-")} / {_esc(s["score"])}</td>'
            f'<td class="num-col">{_esc(s["sales_amount_display"])}</td></tr>'
            for s in stores_list
        )
        store_card_html = (
            '<div class="card">'
            '<div class="panel-title"><span>关联网店当前响应明细与生命周期核验</span><span class="badge">'
            f'共 {len(stores_list)} 家店铺</span></div>'
            '<div class="filter-bar">'
            '<input id="qStore" type="search" placeholder="筛选店铺、平台、所属主体或类目..." oninput="filterEstore()">'
            f'{ent_sel_html}'
            '<select id="stSel" onchange="filterEstore()"><option value="">全部状态</option><option value="在营">在营</option><option value="已下线">已下线</option></select>'
            '<button class="btn-mini" onclick="exportEstoreCsv()">导出 CSV</button>'
            '</div>'
            '<table id="storeTbl"><thead><tr><th>所属主体</th><th>店铺名称 / 主营类目</th><th>平台</th><th>所属企业</th><th>开店时间 / 店龄</th><th>状态</th><th>粉丝数</th><th>好评率 / 评分</th><th>销售额样本</th></tr></thead>'
            f'<tbody id="storeBody">{store_rows}</tbody></table></div>'
        )

    # Zero empty shell: ONLY render independent sites card when actual records exist
    indep_card_html = ""
    indep_list = list(model.get("indep_sites") or [])
    if indep_list:
        indep_rows = "".join(
            f'<tr><td><strong>{_esc(s["site_name"])}</strong></td><td>{_esc(s["url"])}</td>'
            f'<td>{_esc(s["platform_tech"])}</td><td>{_esc(s["country"])}</td><td>{_esc(s["owner"])}</td></tr>'
            for s in indep_list
        )
        indep_card_html = (
            '<div class="card"><div class="panel-title"><span>独立站与跨境站点明细</span><span class="badge">'
            f'共 {len(indep_list)} 条</span></div>'
            '<table><thead><tr><th>站点名称</th><th>链接/域名</th><th>建站形态</th><th>市场区域</th><th>主体关联提示</th></tr></thead>'
            f'<tbody>{indep_rows}</tbody></table></div>'
        )

    hygiene_html = (
        f'<div class="notice" style="border-left-color:#0284c7;background:var(--badge);color:var(--badge-fg);">'
        f'<strong>数据问题发现以及处理方式：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    forensics_html = ""
    if findings or cross_rows:
        f_tbl = ""
        if findings:
            f_tr = "".join(
                f'<tr><td><span class="badge">{_esc(f.get("layer"))}</span></td><td><strong>{_esc(f.get("title"))}</strong></td>'
                f'<td>{_esc(f.get("risk_level"))}</td><td>{_esc(f.get("evidence"))}</td><td>{_esc(f.get("action"))}</td></tr>'
                for f in findings
            )
            f_tbl = f'<table><thead><tr><th>分析维度</th><th>核查事项</th><th>关注级别</th><th>客观事实依据</th><th>运营建议</th></tr></thead><tbody>{f_tr}</tbody></table>'
        c_tbl = ""
        if deep_on and cross_rows:
            c_tr = "".join(
                f'<tr><td><strong>{_esc(c.get("核验维度"))}</strong></td><td>{_esc(c.get("数据来源") or c.get("来源MCP") or "公开工商与商标数据")}</td><td>{_esc(c.get("核查结果"))}</td><td><span class="badge">{_esc(c.get("关注级别"))}</span></td></tr>'
                for c in cross_rows
            )
            c_tbl = f'<div class="panel-title" style="margin-top:14px;"><span>子公司归属与商标底座核验</span><span class="badge">关联穿透</span></div><table><thead><tr><th>核验维度</th><th>数据来源</th><th>核查结果</th><th>关注级别</th></tr></thead><tbody>{c_tr}</tbody></table>'
        forensics_html = (
            '<div class="card"><div class="panel-title"><span>关联店铺的运营状态、经营主体与平台</span><span class="badge">深度核验</span></div>'
            f'{f_tbl}{c_tbl}</div>'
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
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 65%,#0284c7);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.88;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:5px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.wrap{{max-width:1380px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:14px;}}
.kl{{font-size:12px;color:var(--muted);font-weight:600;}}.kv{{font-size:21px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);}}
.chart-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:16px;}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:15px 18px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-4px 0 8px;}}
.chart-canvas{{width:100%;height:285px;}}
.filter-bar{{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input,.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;white-space:nowrap;}}td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;}}
@media print{{.actions,.filter-bar,.btn-mini{{display:none !important;}}}}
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
  {lifecycle_html}
  {sub_agg_html}
  {forensics_html}
  {store_card_html}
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
function exportEstoreCsv(){{
  var tbl=document.getElementById('storeTbl');
  if(!tbl)return;
  var rows=[];
  tbl.querySelectorAll('tr').forEach(function(tr){{
    if(tr.style.display==='none')return;
    var cols=[];
    tr.querySelectorAll('th,td').forEach(function(cell){{
      cols.push('"'+(cell.textContent||'').replace(/\\s+/g,' ').trim().replace(/"/g,'""')+'"');
    }});
    if(cols.length)rows.push(cols.join(','));
  }});
  var blob=new Blob(['\\uFEFF'+rows.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
  var a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='网店渠道与生命周期明细.csv';
  document.body.appendChild(a);a.click();setTimeout(function(){{URL.revokeObjectURL(a.href);a.remove();}},300);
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
      var chart=echarts.init(c);
      chart.setOption(opt);
      frame.setAttribute('data-chart-state','ready');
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
