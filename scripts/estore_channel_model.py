#!/usr/bin/env python3
"""Domain data model for estore-skill deliverables (E-Store Matrix Workbook & Operations Board HTML)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    text = str(val).replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _text(val: Any, default: str = "-") -> str:
    if val is None:
        return default
    t = " ".join(str(val).split())
    return t if t else default


def _parse_cum_sales(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return []
    items = []
    for k in ("resultList", "list", "items", "data", "monthList"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    if not items and any(k in raw for k in ("totalSaleAmount", "saleAmount", "totalSaleQty", "statsMonth")):
        items = [raw]
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        out.append({
            "period_or_platform": _text(item.get("month") or item.get("statsMonth") or item.get("platform") or "累计统计样本"),
            "sale_amount": _text(item.get("totalSaleAmount") or item.get("saleAmount") or item.get("amount")),
            "sale_qty": _text(item.get("totalSaleQty") or item.get("saleQty") or item.get("qty")),
            "shop_count": _text(item.get("eshopCount") or item.get("shopCount")),
            "note": "平台统计跨度样本值，不等同企业经审计财务营收",
        })
    return out


def _parse_indep_sites(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return []
    items = []
    for k in ("resultList", "siteList", "eshopList", "list", "items", "data"):
        if isinstance(raw.get(k), list):
            items = raw[k]
            break
    if not items and any(k in raw for k in ("siteUrl", "domain", "shopName", "eshopName")):
        items = [raw]
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        out.append({
            "site_name": _text(item.get("siteName") or item.get("eshopName") or item.get("shopName") or item.get("domain")),
            "url": _text(item.get("siteUrl") or item.get("eshopUrl") or item.get("url") or item.get("domain")),
            "platform_tech": _text(item.get("platform") or item.get("framework") or item.get("siteType") or "独立站/跨境站点"),
            "country": _text(item.get("country") or item.get("market") or item.get("region")),
            "owner": _text(item.get("enterpriseName") or item.get("owner") or "关联记录（待核验主体归属）"),
        })
    return out


def build_estore_channel_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build normalized E-Store Profile, Platform Mix, Store Records & Cumulative/Indep-Site model."""
    subject = dict(payload.get("subject") or {})
    core = dict(payload.get("core_analysis") or {})
    ds = dict(payload.get("data_source") or {})

    subject_name = _text(subject.get("enterprise") or subject.get("match_raw"), "目标企业")
    profile_kv = dict(core.get("profile_overview") or {}) if isinstance(core.get("profile_overview"), Mapping) else {}
    product_kv = dict(core.get("product_overview") or {}) if isinstance(core.get("product_overview"), Mapping) else {}
    platforms = [dict(r) for r in (core.get("platform_dist") or []) if isinstance(r, Mapping)]
    stores_raw = [dict(r) for r in (core.get("store_table") or []) if isinstance(r, Mapping)]
    cum_sales = _parse_cum_sales(core.get("cumulative_sales_ext"))
    indep_sites = _parse_indep_sites(core.get("indep_site_ext"))
    metrics = [dict(r) for r in (payload.get("metrics") or []) if isinstance(r, Mapping)]
    insights = [dict(r) for r in (payload.get("insights") or []) if isinstance(r, Mapping)]

    plat_rows: List[Dict[str, Any]] = []
    for p in platforms:
        n = _num(p.get("店铺/商品数"))
        plat_rows.append({
            "platform": _text(p.get("平台")),
            "count": int(n) if n is not None else 0,
            "count_display": _text(p.get("店铺/商品数")),
        })

    store_rows: List[Dict[str, Any]] = []
    sample_sales_sum = 0.0
    sample_sales_n = 0
    for s in stores_raw:
        sale_val = _num(s.get("销售额"))
        qty_val = _num(s.get("销量"))
        fans_val = _num(s.get("粉丝数"))
        score_val = _num(s.get("综合评分"))
        if sale_val is not None:
            sample_sales_sum += sale_val
            sample_sales_n += 1
        store_rows.append({
            "entity_group": _text(s.get("所属主体"), "母公司本级"),
            "shop_name": _text(s.get("店铺名称")),
            "owner": _text(s.get("所属企业")),
            "relation_note": _text(s.get("关联性质"), "关联记录不等于查询主体自营证明"),
            "url": _text(s.get("链接")),
            "open_time": _text(s.get("开店时间")),
            "status": _text(s.get("状态")),
            "sales_amount_display": _text(s.get("销售额")),
            "sales_amount_num": sale_val if sale_val is not None else 0.0,
            "sales_qty_display": _text(s.get("销量")),
            "fans_display": _text(s.get("粉丝数")),
            "fans_num": fans_val if fans_val is not None else 0.0,
            "favorable_rate": _text(s.get("好评率")),
            "score": _text(s.get("综合评分")),
            "score_num": score_val,
            "sku_count": _text(s.get("在售商品数")),
        })

    sub_agg = dict(core.get("subsidiary_aggregation") or {}) if isinstance(core.get("subsidiary_aggregation"), Mapping) else {}
    parent_cnt = sum(1 for r in store_rows if r.get("entity_group") == "母公司本级")
    sub_cnt = len(store_rows) - parent_cnt

    disclosures: List[str] = [
        "【边界声明】公开电商店铺属于“关联检索记录”，不等于查询主体 100% 自营或经审计控股店铺。",
        "【严禁外推 GMV】本台账与看板汇总的销售额/销量仅限当前分页成功返回样本，不可外推为企业全网 GMV 或年度总营业收入。",
    ]
    if sub_agg.get("triggered"):
        disclosures.append(
            f"【母子公司分列口径】{sub_agg.get('trigger_reason') or '已按所属主体分列母公司本级与核心运营主体网店明细'}；"
            f"当前明细含母公司本级 {parent_cnt} 家、核心运营主体 {sub_cnt} 家，各主体独立展示，不作未去重并表累加。"
        )
    if dry_run or ds.get("dry_run"):
        disclosures.append("当前使用样例骨架数据进行离线看板与台账验证，实际数值需运行非 dry-run 实测。")

    sample_store_kpi = (
        {
            "label": "母公司 / 运营主体明细",
            "value": f"{parent_cnt} / {sub_cnt} 家",
            "hint": "按「所属主体」独立标注，不作未去重并表累加",
        }
        if sub_agg.get("triggered")
        else {
            "label": "当前页样本店铺数",
            "value": str(len(store_rows)),
            "hint": "本次实际落盘关联网店明细数",
        }
    )
    kpis = [
        {"label": "母公司标称网店", "value": _text(profile_kv.get("国内网店数") or product_kv.get("电商店铺数") or str(parent_cnt)), "hint": "母公司概况字段标称网店数（不等同全自营）"},
        {"label": "覆盖电商平台数", "value": str(len(plat_rows)), "hint": _text(profile_kv.get("覆盖平台") or product_kv.get("电商来源平台"))},
        sample_store_kpi,
        {"label": "样本累计销售额(当前页)", "value": f"¥{sample_sales_sum/1e8:.2f}亿" if sample_sales_sum >= 1e8 else (f"¥{sample_sales_sum/1e4:.1f}万" if sample_sales_sum >= 1e4 else (f"¥{sample_sales_sum:,.0f}" if sample_sales_n else "-")), "hint": "仅汇总当前列示非空店铺样本，分主体核验、不外推全网GMV"},
        {"label": "独立站 / 累计监控线索", "value": f"{len(indep_sites)} / {len(cum_sales)}", "hint": "独立站详情与月度累计扩展记录条数"},
    ]

    return {
        "subject_name": subject_name,
        "generated_at": _text(ds.get("generated_at")),
        "dry_run": bool(dry_run or ds.get("dry_run")),
        "kpis": kpis,
        "profile_overview": [{"label": k, "value": _text(v)} for k, v in profile_kv.items()],
        "product_overview": [{"label": k, "value": _text(v)} for k, v in product_kv.items()],
        "platforms": plat_rows,
        "stores": store_rows,
        "parent_store_count": parent_cnt,
        "subsidiary_store_count": sub_cnt,
        "subsidiary_aggregation": sub_agg,
        "cumulative_sales": cum_sales,
        "indep_sites": indep_sites,
        "metrics": metrics,
        "insights": insights,
        "disclosures": disclosures,
    }
