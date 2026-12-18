#!/usr/bin/env python3
"""Domain data model for estore-skill deliverables (E-Store Matrix Workbook, Operations Board & Lifecycle Audit)."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Optional


def _num(val: Any) -> Optional[float]:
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


def _int_val(val: Any) -> Optional[int]:
    n = _num(val)
    return int(round(n)) if n is not None else None


def _text(val: Any, default: str = "-") -> str:
    if val is None:
        return default
    t = " ".join(str(val).split())
    return t if t else default


def _calc_tenure_years(open_date: str, ref_date: Optional[dt.date] = None) -> Optional[float]:
    s = str(open_date or "").strip()[:10]
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if not m:
        return None
    try:
        d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    today = ref_date or dt.date.today()
    days = (today - d).days
    return round(max(0, days) / 365.25, 1)


def _infer_platform(row: Mapping[str, Any]) -> str:
    p = _text(row.get("平台（链接推断）") or row.get("平台"), "")
    if p and p != "-":
        return p
    url = _text(row.get("链接") or row.get("url"), "").lower()
    if "jd.com" in url or "jd.hk" in url:
        return "京东"
    if "tmall" in url:
        return "天猫"
    if "taobao.com" in url:
        return "淘宝"
    if "jinritemai.com" in url or "douyin.com" in url:
        return "抖音"
    if "amazon.com.mx" in url:
        return "亚马逊(墨西哥)"
    if "amazon.ca" in url:
        return "亚马逊(加拿大)"
    if "amazon.com.br" in url:
        return "亚马逊(巴西)"
    if "amazon.com" in url:
        return "亚马逊(美国)"
    if "aliexpress" in url:
        return "速卖通"
    if "1688.com" in url:
        return "1688"
    if "suning.com" in url:
        return "苏宁"
    return "待核实"


def _channel_region(platform: str) -> str:
    p = str(platform or "")
    if p.startswith("亚马逊") or p in ("速卖通", "中国制造网国际站", "TradeKey", "eBay", "Shopee", "Lazada", "TikTok Shop", "Temu", "SHEIN", "沃尔玛"):
        return "跨境/海外"
    return "国内渠道"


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


def _fmt_sales(val: float, has_any: bool) -> str:
    if not has_any or val <= 0:
        return "-"
    if val >= 1e8:
        return f"¥{val / 1e8:.2f}亿"
    if val >= 1e4:
        return f"¥{val / 1e4:.1f}万"
    return f"¥{val:,.0f}"


def build_estore_channel_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build normalized E-Store Profile, Lifecycle Audit, Channel Mix & Platform Matrix model."""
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
            "count": int(n) if n is not None else 1,
            "count_display": _text(p.get("店铺/商品数") or p.get("覆盖状态")),
        })

    store_rows: List[Dict[str, Any]] = []
    sample_sales_sum = 0.0
    sample_sales_n = 0
    total_fans_sum = 0
    active_cnt = 0
    expired_cnt = 0
    unknown_status_cnt = 0
    tenure_vals: List[float] = []
    earliest_date = ""
    latest_date = ""
    longest_store_name = "-"
    longest_tenure = -1.0
    cohort_map: Dict[str, Dict[str, int]] = {}
    plat_store_map: Dict[str, Dict[str, int]] = {}
    entity_map: Dict[str, Dict[str, Any]] = {}

    for s in stores_raw:
        sale_val = _num(s.get("销售额原始值") or s.get("销售额"))
        qty_val = _num(s.get("销量"))
        fans_val = _num(s.get("粉丝数"))
        score_val = _num(s.get("综合评分"))
        sku_val = _num(s.get("在售商品数"))
        if sale_val is not None and sale_val > 0:
            sample_sales_sum += sale_val
            sample_sales_n += 1
        if fans_val is not None and fans_val > 0:
            total_fans_sum += int(fans_val)

        plat = _infer_platform(s)
        ch_reg = _text(s.get("渠道区域"), _channel_region(plat))
        open_t = _text(s.get("开店时间"))
        tenure_y = s.get("开店年限数值") if isinstance(s.get("开店年限数值"), (int, float)) else _calc_tenure_years(open_t)
        status_str = _text(s.get("状态"))
        is_expired = s.get("是否下线")
        if is_expired is None:
            if any(k in status_str for k in ("下线", "关", "停", "注")):
                is_expired = True
            elif "在营" in status_str:
                is_expired = False

        if is_expired is True:
            expired_cnt += 1
        elif is_expired is False:
            active_cnt += 1
        else:
            unknown_status_cnt += 1

        if tenure_y is not None:
            tenure_vals.append(float(tenure_y))
            if float(tenure_y) > longest_tenure:
                longest_tenure = float(tenure_y)
                longest_store_name = _text(s.get("店铺名称"))
        if re.match(r"^\d{4}-\d{2}-\d{2}$", open_t[:10]):
            d10 = open_t[:10]
            if not earliest_date or d10 < earliest_date:
                earliest_date = d10
            if not latest_date or d10 > latest_date:
                latest_date = d10
            yr = d10[:4]
            cm = cohort_map.setdefault(yr, {"active": 0, "expired": 0, "unknown": 0})
            if is_expired is True:
                cm["expired"] += 1
            elif is_expired is False:
                cm["active"] += 1
            else:
                cm["unknown"] += 1

        pm = plat_store_map.setdefault(plat, {"active": 0, "expired": 0, "unknown": 0})
        if is_expired is True:
            pm["expired"] += 1
        elif is_expired is False:
            pm["active"] += 1
        else:
            pm["unknown"] += 1

        eg = _text(s.get("所属主体"), "母公司本级")
        em = entity_map.setdefault(eg, {"entity": eg, "active": 0, "expired": 0, "total": 0, "sales_sum": 0.0, "fans_sum": 0})
        em["total"] += 1
        if is_expired is True:
            em["expired"] += 1
        elif is_expired is False:
            em["active"] += 1
        if sale_val is not None and sale_val > 0:
            em["sales_sum"] += sale_val
        if fans_val is not None and fans_val > 0:
            em["fans_sum"] += int(fans_val)

        store_rows.append({
            "entity_group": eg,
            "shop_name": _text(s.get("店铺名称")),
            "owner": _text(s.get("所属企业")),
            "relation_note": _text(s.get("关联性质"), "关联记录不等于查询主体自营证明"),
            "url": _text(s.get("链接")),
            "platform": plat,
            "channel_region": ch_reg,
            "open_time": open_t,
            "tenure_years": tenure_y,
            "tenure_display": f"{tenure_y:.1f}年" if tenure_y is not None else "-",
            "status": status_str,
            "is_expired": is_expired,
            "categories": _text(s.get("主营类目")),
            "sales_amount_display": _text(s.get("销售额")),
            "sales_amount_num": sale_val if sale_val is not None else 0.0,
            "sales_qty_display": _text(s.get("销量")),
            "sales_qty_num": qty_val if qty_val is not None else 0.0,
            "fans_display": _text(s.get("粉丝数")),
            "fans_num": fans_val if fans_val is not None else 0.0,
            "favorable_rate": _text(s.get("好评率")),
            "movable_sales_rate": _text(s.get("动销率")),
            "score": _text(s.get("综合评分")),
            "score_num": score_val,
            "sku_count": _text(s.get("在售商品数")),
            "sku_count_num": int(sku_val) if sku_val is not None else 0,
            "dsr_rates": _text(s.get("DSR评分")),
        })

    # Domestic vs overseas summary from profile_overview
    dom_store_n = _int_val(profile_kv.get("国内网店数"))
    for_store_n = _int_val(profile_kv.get("海外网店数"))
    dom_prod_n = _int_val(profile_kv.get("国内网店商品数"))
    for_prod_n = _int_val(profile_kv.get("海外网店商品数"))
    global_store_tot = (dom_store_n or 0) + (for_store_n or 0)
    dom_share_pct = round((dom_store_n or 0) / global_store_tot * 100.0, 1) if global_store_tot > 0 else None
    for_share_pct = round((for_store_n or 0) / global_store_tot * 100.0, 1) if global_store_tot > 0 else None

    total_rows = len(store_rows)
    active_rate_pct = round(active_cnt / total_rows * 100.0, 1) if total_rows > 0 else None
    expired_rate_pct = round(expired_cnt / total_rows * 100.0, 1) if total_rows > 0 else None
    avg_tenure = round(sum(tenure_vals) / len(tenure_vals), 1) if tenure_vals else None

    open_year_cohorts = [
        {"year": yr, "active": v["active"], "expired": v["expired"], "total": v["active"] + v["expired"] + v["unknown"]}
        for yr, v in sorted(cohort_map.items())
    ]
    platform_actual_counts = [
        {"platform": p, "active": v["active"], "expired": v["expired"], "total": v["active"] + v["expired"] + v["unknown"]}
        for p, v in sorted(plat_store_map.items(), key=lambda kv: (-(kv[1]["active"] + kv[1]["expired"] + kv[1]["unknown"]), kv[0]))
    ]
    entity_breakdown = list(entity_map.values())

    lifecycle_summary = {
        "total_stores": total_rows,
        "active_count": active_cnt,
        "expired_count": expired_cnt,
        "unknown_status_count": unknown_status_cnt,
        "active_rate_pct": active_rate_pct,
        "expired_rate_pct": expired_rate_pct,
        "earliest_open_date": earliest_date or _text(product_kv.get("最早开店时间")),
        "latest_open_date": latest_date or "-",
        "avg_tenure_years": avg_tenure,
        "max_tenure_years": longest_tenure if longest_tenure >= 0 else None,
        "longest_store_name": longest_store_name,
        "open_year_cohorts": open_year_cohorts,
        "platform_actual_counts": platform_actual_counts,
        "entity_breakdown": entity_breakdown,
        "domestic_store_count": dom_store_n,
        "foreign_store_count": for_store_n,
        "global_store_total": global_store_tot if (dom_store_n is not None or for_store_n is not None) else None,
        "domestic_share_pct": dom_share_pct,
        "foreign_share_pct": for_share_pct,
        "domestic_product_count": dom_prod_n,
        "foreign_product_count": for_prod_n,
        "domestic_platforms": _text(profile_kv.get("覆盖平台")),
        "foreign_platforms": _text(profile_kv.get("海外覆盖平台")),
        "total_fans_sum": total_fans_sum,
    }

    sub_agg = dict(core.get("subsidiary_aggregation") or {}) if isinstance(core.get("subsidiary_aggregation"), Mapping) else {}
    parent_cnt = sum(1 for r in store_rows if r.get("entity_group") == "母公司本级")
    sub_cnt = len(store_rows) - parent_cnt

    disclosures: List[str] = [
        "【边界声明】公开电商店铺属于“关联检索记录”，不等于查询主体 100% 自营或经审计控股店铺。",
        "【销售额口径】本台账与看板汇总的销售额/销量仅限当前分页成功返回样本，不可外推为企业全网 GMV 或年度总营业收入。",
    ]
    if sub_agg.get("triggered"):
        disclosures.append(
            f"【母子公司分列口径】{sub_agg.get('trigger_reason') or '已按所属主体分列母公司本级与核心运营主体网店明细'}；"
            f"当前明细含母公司本级 {parent_cnt} 家、核心运营主体 {sub_cnt} 家，各主体独立展示，不作未去重并表累加。"
        )
    unavail = ds.get("unavailable_extended_endpoints") or []
    if unavail:
        disclosures.append(
            f"【扩展维度说明】当前主体在公开渠道暂未披露{'、'.join(str(x) for x in unavail)}，已自动略去空白扩展板块。"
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
            "label": "国内 / 海外网店概况",
            "value": f"{dom_store_n or 0} / {for_store_n or 0} 家" if for_store_n else f"{dom_store_n or total_rows} 家",
            "hint": f"海外占比约 {for_share_pct}%" if for_share_pct else "国内网店概况统计数量",
        }
    )

    lifecycle_kpi_val = f"在营 {active_cnt} / 下线 {expired_cnt}" if total_rows else "-"
    lifecycle_kpi_hint = (
        f"在营率约 {active_rate_pct}%（平均店龄 {avg_tenure} 年，最早开店 {lifecycle_summary['earliest_open_date']}）"
        if (active_rate_pct is not None and avg_tenure is not None)
        else (f"在营率约 {active_rate_pct}%" if active_rate_pct is not None else "基于店铺状态与开店时间核验")
    )

    kpis = [
        {"label": "母公司标称网店", "value": _text(str(global_store_tot) if global_store_tot else (profile_kv.get("国内网店数") or product_kv.get("产品画像店铺数") or product_kv.get("电商店铺数") or str(parent_cnt))), "hint": "母公司概况字段标称国内外网店总量（不等同全自营）"},
        sample_store_kpi,
        {"label": "店铺生命周期健康度", "value": lifecycle_kpi_val, "hint": lifecycle_kpi_hint},
        {"label": "样本累计销售额(当前页)", "value": _fmt_sales(sample_sales_sum, sample_sales_n > 0), "hint": "仅汇总当前列示非空店铺样本，分主体核验、不外推全网GMV"},
        {"label": "样本累计粉丝规模", "value": f"{total_fans_sum / 1e4:.1f}万" if total_fans_sum >= 1e4 else (f"{total_fans_sum:,}" if total_fans_sum > 0 else "-"), "hint": f"覆盖 {len(platform_actual_counts) or len(plat_rows)} 个实采平台（{ '、'.join(p['platform'] for p in platform_actual_counts[:4]) or _text(profile_kv.get('覆盖平台')) }）"},
    ]

    return {
        "subject_name": subject_name,
        "generated_at": _text(ds.get("generated_at")),
        "dry_run": bool(dry_run or ds.get("dry_run")),
        "kpis": kpis,
        "lifecycle": lifecycle_summary,
        "profile_overview": [{"label": k, "value": _text(v)} for k, v in profile_kv.items()],
        "product_overview": [{"label": k, "value": _text(v)} for k, v in product_kv.items()],
        "platforms": plat_rows,
        "platform_actual_counts": platform_actual_counts,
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
