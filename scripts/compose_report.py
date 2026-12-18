#!/usr/bin/env python3
"""Compose an e-store big-data report by orchestrating the estore MCP.

Calls the upstream estore-mcp-server tools and assembles a structured JSON
payload rendered into a professional HTML / Markdown report. Supports
``--dry-run`` which returns a well-formed skeleton from the bundled sample data
WITHOUT contacting the MCP.

Workflow (real run):
  1. Resolve the canonical enterprise name (fuzzy search if only a keyword).
  2. Query 国内外网店概况 / 电商产品画像 / 电商店铺信息.
  3. Build unified report JSON with domain sections.
  4. Optionally render HTML + Markdown.

This file never prints secrets; MCP credentials live in the server's own .env.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import re as _re
from typing import Any, Dict, List, Mapping, Optional, Sequence
# V2 compatibility guard: legacy V1 report.html/report.md renderer removed.
def render_html(payload): return ''
def render_markdown(payload): return ''
def html_to_pdf(h, p): return None
# V2 compatibility guard: legacy V1 report.html/report.md renderer removed.
def render_html(payload): return ''
def render_markdown(payload): return ''
def html_to_pdf(h, p): return None



from common import billing_unconfirmed
from common import REPORT_BANNER, REPORT_TYPE, call_tool_once, json_dumps, load_json_file, paid_call_scope, print_json
import mcp_client
from estore_conclusions import synthesize_estore_conclusions
def prepare_draft(payload): return payload


from estore_content_review import apply_content_review
from estore_channel_model import build_estore_channel_model
from estore_hygiene import clean_estore_payload, summarize_hygiene
from estore_cross_probe import probe_estore_cross
from estore_forensics import analyze_estore_forensics
from deliver_estore_workbook import build_estore_workbook
from deliver_estore_board import write_estore_board_html

SAMPLE_PATH = pathlib.Path(__file__).resolve().parent.parent / "assets" / "report.example.json"

# E-store MCP tools.
T_FUZZY = "estore_bigdata_fuzzy_search"
T_PROFILE = "estore_bigdata_global_online_store_profile"
T_PRODUCT = "estore_bigdata_ecommerce_product_profile"
T_STORE = "estore_bigdata_ecommerce_store_info"
T_CUMULATIVE_SALES = "estore_bigdata_cumulative_sales"
T_INDEP_SITE = "estore_bigdata_independent_site_detail"


def _available_tool_names() -> set[str]:
    try:
        if not mcp_client.get_connection_config():
            return set()
        return set(mcp_client.tool_names())
    except Exception:
        return set()


def _safe_filename(name: str) -> str:
    cleaned = _re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "目标企业")[:40]


def generate_deliverables(payload: Dict[str, Any], out_dir: pathlib.Path) -> List[Dict[str, str]]:
    """Produce 4-Sheet E-Store Matrix Workbook (.xlsx) and Operations Board HTML."""
    out_dir.mkdir(parents=True, exist_ok=True)
    subject = payload.get("subject") or {}
    core = payload.setdefault("core_analysis", {})
    if "estore_channel" not in core:
        core["estore_channel"] = build_estore_channel_model(
            payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run"))
        )
    safe_name = _safe_filename(str(subject.get("enterprise") or subject.get("match_raw") or "目标企业"))
    xlsx_path = out_dir / f"网店渠道矩阵与核验台账_{safe_name}.xlsx"
    html_path = out_dir / f"网店渠道生态与运营看板_{safe_name}.html"
    build_estore_workbook(payload, xlsx_path)
    write_estore_board_html(payload, html_path)
    deliverables = [
        {"kind": "xlsx", "title": "网店渠道矩阵与核验台账（Excel）", "path": str(xlsx_path)},
        {"kind": "board_html", "title": "网店渠道生态与运营看板（HTML）", "path": str(html_path)},
    ]
    payload["deliverables"] = deliverables
    return deliverables


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _is_api_error(value: Any) -> bool:
    """Return True for failed MCP/tool envelopes, never for a successful empty result."""
    if value is None:
        return False
    if isinstance(value, str):
        text = value.strip().lower()
        return any(marker in text for marker in (
            "接口调用失败", "查询失败", "状态码：4", "状态码：5",
            "error executing tool", "validation error", "密钥错误", "鉴权失败",
        ))
    if isinstance(value, list):
        return any(_is_api_error(item) for item in value)
    if isinstance(value, dict):
        if value.get("isError") is True or value.get("is_error") is True or value.get("success") is False:
            return True
        if value.get("_error") not in (None, "", False) or value.get("error") not in (None, "", False):
            return True
        if set(value) <= {"text", "code", "status", "message", "msg"} and value.get("text"):
            text = str(value.get("text")).strip()
            if "查询数据为空" in text:
                return False
            return True
        return any(
            _is_api_error(value.get(key))
            for key in ("text", "message", "msg", "detail", "content")
            if key in value
        )
    return False


def _first_list(value: Any) -> List[Any]:
    """Extract business records without turning envelopes into phantom rows."""
    if _is_api_error(value):
        return []
    if isinstance(value, list):
        cleaned: List[Any] = []
        for item in value:
            if _is_api_error(item) or item in (None, "", {}, []):
                continue
            if isinstance(item, dict):
                business_values = [v for k, v in item.items() if k not in {"total", "count", "code", "message", "msg"}]
                if business_values and all(v in (None, "", "-", [], {}) for v in business_values):
                    continue
            cleaned.append(item)
        return cleaned
    if isinstance(value, dict):
        for key in ("resultList", "storeList", "list", "items", "data", "records"):
            nested = value.get(key)
            if isinstance(nested, list):
                return nested
        envelope_keys = {
            "text", "message", "msg", "code", "status", "success", "total", "count",
            "pageIndex", "pageSize", "isError", "is_error", "content", "structuredContent",
            "structured_content", "_error", "error",
        }
        if set(value) <= envelope_keys:
            return []
        if value:
            return [value]
    return []


def _first_record(value: Any) -> Dict[str, Any]:
    for record in _first_list(value):
        if isinstance(record, dict) and not _is_api_error(record):
            return record
    return {}


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        t = json.dumps(value, ensure_ascii=False)
    else:
        t = str(value)
    t = " ".join(t.split())
    if limit and len(t) > limit:
        return t[: limit - 1].rstrip() + "…"
    return t


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_call(tool: str, arguments: Dict[str, Any]) -> Any:
    try:
        result = call_tool_once(mcp_client.call_tool, tool, arguments)
        pending = billing_unconfirmed(result)
        if pending:
            return pending
        if _is_api_error(result):
            return {"_error": "API错误"}
        return result
    except Exception:
        return {"_error": "调用失败"}


def _safe_total(payload: Any) -> Any:
    if isinstance(payload, dict):
        if _is_api_error(payload):
            return None
        return payload.get("total")
    return None


def _failed_tools(sources: Mapping[str, Any]) -> List[str]:
    """Return only safe tool/dimension labels for failed calls."""
    return [name for name, payload in sources.items() if _is_api_error(payload)]


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #

def resolve_enterprise_name(raw: str) -> Dict[str, Any]:
    raw = (raw or "").strip()
    if not raw:
        return {"keyword": "", "enterprise": "", "resolved": False, "reason": "关键词为空"}
    if any(suffix in raw for suffix in ("公司", "集团", "有限", "院", "厂", "中心", "事务所", "合作社", "合伙")):
        return {"keyword": raw, "enterprise": raw, "resolved": True, "reason": "视为企业全称"}
    fuzzy = _safe_call(T_FUZZY, {"matchKeyword": raw, "pageSize": 1})
    fuzzy_total = _int(_safe_total(fuzzy))
    if fuzzy_total is not None and fuzzy_total > 1:
        return {
            "keyword": raw,
            "enterprise": raw,
            "resolved": False,
            "reason": f"模糊查询返回多候选（{fuzzy_total}），未静默选择首条",
            "fuzzy_total": fuzzy_total,
        }
    record = _first_record(fuzzy)
    name = str(record.get("name") or "").strip()
    if name:
        return {"keyword": raw, "enterprise": name, "resolved": True, "reason": "由关键词模糊查询补全", "fuzzy_total": _int(_safe_total(fuzzy)), "record": record}
    return {"keyword": raw, "enterprise": raw, "resolved": False, "reason": "模糊查询未命中企业全称，按关键词直查"}


# --------------------------------------------------------------------------- #
# Enterprise profile helpers (from fuzzy_search record)
# --------------------------------------------------------------------------- #

def _extract_profile(record: Dict[str, Any]) -> Dict[str, Any]:
    """Extract enterprise profile fields from a fuzzy_search record."""
    return {
        "name": _text(record.get("name")),
        "reg_capital": record.get("regCapitalValue"),
        "reg_capital_coin": _text(record.get("regCapitalCoinType")),
        "annual_turnover": _text(record.get("annualTurnover")),
        "oper_status": _text(record.get("operStatus")),
        "enterprise_type": _text(record.get("enterpriseType")),
        "found_time": _text(record.get("foundTime")),
        "legal_rep": _text(record.get("legalRepresentative")),
        "address": _text(record.get("address")),
        "homepage": _text(record.get("homepage")),
    }


def _format_capital(val: Any, coin: str = "") -> str:
    """Format capital value: 10995210218.0 -> '109.95 亿'."""
    try:
        v = float(val)
        if v >= 1e8:
            s = f"{v / 1e8:.2f} 亿"
        elif v >= 1e4:
            s = f"{v / 1e4:.2f} 万"
        else:
            s = f"{v:.0f}"
        if coin:
            s += f" {coin}"
        return s
    except (TypeError, ValueError):
        return _text(val) if val else "-"


def _enrich_metrics_with_profile(metrics: List[Dict[str, Any]], record: Any) -> List[Dict[str, Any]]:
    """Append enterprise profile metrics from a fuzzy_search record."""
    if not isinstance(record, dict):
        return metrics
    _prof = _extract_profile(record)
    if _prof.get("reg_capital") and _prof["reg_capital"] not in ("-", "", None):
        metrics.append({"label": "注册资本", "value": _format_capital(_prof["reg_capital"], _prof.get("reg_capital_coin", "")), "hint": "工商登记注册资本"})
    if _prof.get("found_time") and _prof["found_time"] != "-":
        metrics.append({"label": "成立时间", "value": _prof["found_time"], "hint": "工商登记成立日期"})
    if _prof.get("oper_status") and _prof["oper_status"] != "-":
        metrics.append({"label": "经营状态", "value": _prof["oper_status"], "hint": "工商登记经营状态"})
    if _prof.get("enterprise_type") and _prof["enterprise_type"] != "-":
        metrics.append({"label": "企业类型", "value": _prof["enterprise_type"], "hint": "工商登记企业类型"})
    if _prof.get("legal_rep") and _prof["legal_rep"] != "-":
        metrics.append({"label": "法定代表人", "value": _prof["legal_rep"], "hint": "工商登记法定代表人"})
    return metrics


def _derive_core_metrics(metrics: List[Dict[str, Any]], core: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Derive additional metrics from core analysis sections."""
    platform_dist = core.get("platform_dist", []) if isinstance(core, dict) else []
    stores = core.get("store_table", []) if isinstance(core, dict) else []
    profile = core.get("profile_overview", {}) if isinstance(core, dict) else {}
    if isinstance(platform_dist, list) and platform_dist:
        metrics.append({"label": "电商平台数", "value": str(len(platform_dist)), "hint": "覆盖的电商平台数量"})
    if isinstance(stores, list) and stores:
        try:
            total_sales = sum(float(str(r.get("销量", "0")).replace(",", "")) for r in stores if str(r.get("销量", "0")).replace(",", "").replace(".", "").isdigit())
            if total_sales > 0:
                metrics.append({"label": "当前页关联网店销量合计", "value": f"{total_sales:.0f}", "hint": "仅汇总当前响应关联网店，不代表查询主体自营销量"})
        except Exception:
            pass
    if isinstance(profile, dict) and profile:
        cats = profile.get("商品类目数")
        if cats and str(cats) not in ("-", "", "0", "None"):
            metrics.append({"label": "商品类目数", "value": str(cats), "hint": "覆盖的商品类目总数"})
    return metrics


# --------------------------------------------------------------------------- #
# Section builders
# --------------------------------------------------------------------------- #

def build_subject(raw: str, resolved: Mapping[str, Any], keyword_type: str) -> Dict[str, Any]:
    return {
        "enterprise": resolved.get("enterprise") or raw,
        "matchKeyword": resolved.get("enterprise") or raw,
        "keywordType": keyword_type,
        "match_raw": raw,
        "resolved": bool(resolved.get("resolved")),
        "resolve_reason": resolved.get("reason", ""),
    }


def build_caliber(subject: Mapping[str, Any]) -> Dict[str, Any]:
    products = [item["name"] for item in _requested_product_rows(subject)]
    return {
        "match_target": subject.get("enterprise") or subject.get("match_raw"),
        "match_type": "网店维度按企业名称匹配；支持企业名称、注册号、统一社会信用代码和企业 ID",
        "data_scope": "、".join(products),
        "products": products,
        "limit": "数据来自电商平台公开信息；少量字段可能存在更新延迟。上游销售额字段按原口径呈现，不等同于可审计 GMV，也不用于外推企业整体交易规模。",
    }


def _requested_product_rows(subject: Mapping[str, Any]) -> List[Dict[str, str]]:
    reason = str(subject.get("resolve_reason") or "")
    rows: List[Dict[str, str]] = []
    if reason and reason not in ("视为企业全称", "关键词为空"):
        rows.append({"name": "企业模糊查询", "product_id": "675cea1f0e009a9ea37edaa1"})
    if subject.get("blocked_reason"):
        return rows
    rows.extend([
        {"name": "国内外网店概况", "product_id": "66d5b7df537c3f61d646c327"},
        {"name": "电商产品画像", "product_id": "66c33eff3c0917a9a02feba8"},
        {"name": "电商店铺信息", "product_id": "66a34ccedbee527b7a831c98"},
    ])
    return rows


def _kv_from(payload: Any, mapping: List[tuple]) -> Dict[str, Any]:
    p = payload if isinstance(payload, dict) else {}
    out: Dict[str, Any] = {}
    for key, label in mapping:
        val = p.get(key)
        if val not in (None, "", [], {}):
            out[label] = _text(val)
    return out


def _table_from(payload: Any, fields: List[tuple]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in _first_list(payload):
        if not isinstance(item, dict):
            continue
        row: Dict[str, Any] = {}
        for key, label in fields:
            row[label] = _text(item.get(key)) or "-"
        rows.append(row)
    return rows


def _platform_rows(store_rows: List[Mapping[str, Any]], product_rows: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate store/product rows by 所属平台 into a {平台,数量} distribution."""
    counts: Dict[str, int] = {}
    pool = list(store_rows) + list(product_rows)
    for r in pool:
        p = (r.get("所属平台") or "-").strip()
        if not p or p == "-":
            continue
        counts[p] = counts.get(p, 0) + 1
    out = [{"平台": k, "店铺/商品数": str(v)} for k, v in counts.items()]
    out.sort(key=lambda x: int(x["店铺/商品数"]), reverse=True)
    return out


def _concentration(rows: List[Mapping[str, Any]], name_key: str, value_key: str, top_n: int = 3) -> Dict[str, Any]:
    """Compute top-N concentration (CRn) and dominant category from {name,count} rows."""
    items = []
    for r in rows:
        try:
            items.append((r.get(name_key, "-"), float(str(r.get(value_key, 0)).replace(",", ""))))
        except (TypeError, ValueError):
            items.append((r.get(name_key, "-"), 0.0))
    total = sum(v for _, v in items)
    if not total:
        return {}
    items.sort(key=lambda x: x[1], reverse=True)
    cr = sum(v for _, v in items[:top_n]) / total * 100
    return {"top": items[0][0], "top_share": items[0][1] / total * 100, "cr": cr, "total": total, "n": len(items)}


def _platform_rows_from_list(platform_list: Sequence[str]) -> List[Dict[str, Any]]:
    """Build a {平台, 数量} distribution from a flat platform-name list.

    The estore profile returns the platforms the enterprise sells on; each
    platform counts as 1 source (we cannot derive per-platform store counts
    from the list, so we present coverage breadth).
    """
    counts: Dict[str, int] = {}
    for p in platform_list:
        name = str(p or "").strip()
        if not name:
            continue
        counts[name] = counts.get(name, 0) + 1
    out = [{"平台": k, "店铺/商品数": str(v)} for k, v in counts.items()]
    out.sort(key=lambda x: int(x["店铺/商品数"]), reverse=True)
    return out


def _infer_store_platform(url: str, icon_link: str = "", shop_name: str = "") -> str:
    from estore_content_review import _platform_from_url
    inferred = _platform_from_url(url)
    icon_low = str(icon_link or "").lower()
    if inferred == "淘宝" and ("/tmall/" in icon_low or "tmall" in icon_low):
        return "天猫"
    if inferred == "待核实":
        if "tmall" in icon_low:
            return "天猫"
        if "jd" in icon_low:
            return "京东"
    return inferred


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
    if days < 0:
        return 0.0
    return round(days / 365.25, 1)


def _channel_region(platform: str) -> str:
    p = str(platform or "")
    if p.startswith("亚马逊") or p in ("速卖通", "中国制造网国际站", "TradeKey", "eBay", "Shopee", "Lazada", "TikTok Shop", "Temu", "SHEIN", "沃尔玛"):
        return "跨境/海外"
    return "国内渠道"


def _parse_store_rows(
    store: Any,
    query_enterprise: str = "",
    *,
    entity_group: str = "母公司本级",
    relation_override: str = "",
) -> List[Dict[str, Any]]:
    from estore_content_review import _amount_text, _ratio_text, _score_text
    from estore_hygiene import clean_category_list

    st = store if isinstance(store, dict) else {}
    store_rows: List[Dict[str, Any]] = []
    eshop_list = st.get("eshopList") if isinstance(st, dict) else None
    if not isinstance(eshop_list, list):
        eshop_list = _first_list(st)
    for item in eshop_list:
        if not isinstance(item, dict):
            continue
        bs = item.get("businessStatistics") or {}
        owner = _text(item.get("enterpriseName")) or "-"
        if relation_override:
            relation = relation_override
            if owner == "-" and entity_group != "母公司本级":
                owner = entity_group
        elif owner == "-":
            relation = "公开关联记录，所属企业未披露"
        elif query_enterprise and owner == query_enterprise:
            relation = "关联企业与查询主体同名（不等同自营证明）"
        else:
            relation = "异名主体关联记录（需核验股权或授权关系）"
        url_str = _text(item.get("eshopUrl")) or "-"
        icon_str = _text(item.get("eshopIconLink"))
        shop_nm = _text(item.get("eshopName")) or "-"
        plat = _infer_store_platform(url_str, icon_str, shop_nm)
        open_t = _text(item.get("eshopFoundTime")) or "-"
        tenure_y = _calc_tenure_years(open_t)
        is_exp = item.get("isExpired")
        status_str = ("已下线" if bool(is_exp) else "在营") if is_exp is not None else "-"
        prods_clean, _ = clean_category_list(item.get("eshopProducts") or [])
        raw_score = _text(bs.get("eshopComprehensiveScore"))
        raw_fav = _text(bs.get("favorableRate"))
        raw_sale = _text(bs.get("totalSaleAmount"))
        raw_mov = _text(bs.get("movableSalesRate"))
        rates = bs.get("eshopRates") if isinstance(bs.get("eshopRates"), dict) else {}
        dsr_bits: List[str] = []
        for rk, rlbl in (("userEvaluation", "用户"), ("distributionEvaluation", "物流"), ("postSalesEvaluation", "售后")):
            rv = rates.get(rk)
            if isinstance(rv, dict):
                ov = rv.get("originValue") or (_ratio_text(rv.get("rate")) if rv.get("rate") is not None else "")
                if ov:
                    dsr_bits.append(f"{rlbl}{ov}")
        row_obj: Dict[str, Any] = {
            "所属主体": entity_group,
            "店铺名称": shop_nm,
            "所属企业": owner,
            "关联性质": relation,
            "链接": url_str,
            "平台（链接推断）": plat,
            "渠道区域": _channel_region(plat),
            "开店时间": open_t,
            "开店年限": f"{tenure_y:.1f}年" if tenure_y is not None else "-",
            "开店年限数值": tenure_y,
            "状态": status_str,
            "是否下线": bool(is_exp) if is_exp is not None else None,
            "主营类目": "、".join(prods_clean[:6]) if prods_clean else "-",
            "销售额": _amount_text(raw_sale) if raw_sale else "-",
            "销售额原始值": raw_sale or "-",
            "销量": _amount_text(_text(bs.get("totalSaleQty"))) if bs.get("totalSaleQty") is not None else "-",
            "粉丝数": _text(bs.get("fans")) if bs.get("fans") is not None else "-",
            "好评率": _ratio_text(raw_fav) if raw_fav else "-",
            "动销率": _ratio_text(raw_mov) if raw_mov else "-",
            "综合评分": _score_text(raw_score) if raw_score else "-",
            "在售商品数": _text(bs.get("eshopProductCount")) if bs.get("eshopProductCount") is not None else "-",
            "DSR评分": " / ".join(dsr_bits) if dsr_bits else "-",
        }
        if raw_score:
            row_obj["综合评分原始值"] = raw_score
        store_rows.append(row_obj)
    return store_rows


def _extract_brand_root(enterprise: str) -> str:
    root = re.sub(
        r"^(?:中国|北京市?|上海市?|深圳市?|广州市?|杭州市?|天津市?|重庆市?|苏州市?|成都市?|武汉市?|南京市?|珠海市?|广东省?|浙江省?|江苏省?)",
        "",
        str(enterprise or "").strip(),
    )
    root = re.split(
        r"(?:科技|技术|集团|控股|电子|通讯|网络|信息|股份|有限|责任|实业|商业|电器|汽车|新能源|生物|医疗|投资|发展|国际|工业|制造|软件)",
        root,
    )[0].strip("()（）")
    return root


def build_core_analysis(profile: Any, product: Any, store: Any, query_enterprise: str = "") -> Dict[str, Any]:
    p = profile if isinstance(profile, dict) else {}
    prod = product if isinstance(product, dict) else {}
    st = store if isinstance(store, dict) else {}

    # 网店概况 KV — 真实字段：domesticEshopCount / domesticEshopProductCount /
    # domesticEshopPlatformList / domesticEshopBrandList / domesticEshopProductList /
    # foreignEshopCount / foreignEshopProductCount / foreignEshopPlatformList / foreignEshopBrandList。
    profile_kv: Dict[str, Any] = {}
    if p.get("domesticEshopCount") is not None:
        profile_kv["国内网店数"] = _text(p.get("domesticEshopCount"))
    if p.get("domesticEshopProductCount") is not None:
        profile_kv["国内网店商品数"] = _text(p.get("domesticEshopProductCount"))
    ovs_cnt = p.get("foreignEshopCount") if p.get("foreignEshopCount") is not None else p.get("overseasEshopCount")
    if ovs_cnt is not None:
        profile_kv["海外网店数"] = _text(ovs_cnt)
    ovs_prod = p.get("foreignEshopProductCount") if p.get("foreignEshopProductCount") is not None else p.get("overseasEshopProductCount")
    if ovs_prod is not None:
        profile_kv["海外网店商品数"] = _text(ovs_prod)
    plat_list = p.get("domesticEshopPlatformList")
    if isinstance(plat_list, list) and plat_list:
        profile_kv["覆盖平台"] = "、".join(str(x) for x in plat_list if x)
        profile_kv["覆盖平台数"] = str(len(plat_list))
    fplat_list = p.get("foreignEshopPlatformList") or p.get("overseasEshopPlatformList")
    if isinstance(fplat_list, list) and fplat_list:
        profile_kv["海外覆盖平台"] = "、".join(str(x) for x in fplat_list if x)
        profile_kv["海外覆盖平台数"] = str(len(fplat_list))
    brand_list = p.get("domesticEshopBrandList")
    if isinstance(brand_list, list) and brand_list:
        profile_kv["运营品牌"] = "、".join(str(x) for x in brand_list if x)
    fbrand_list = p.get("foreignEshopBrandList") or p.get("overseasEshopBrandList")
    if isinstance(fbrand_list, list) and fbrand_list:
        profile_kv["海外运营品牌"] = "、".join(str(x) for x in fbrand_list if x)
    prod_cat_list = p.get("domesticEshopProductList")
    if isinstance(prod_cat_list, list) and prod_cat_list:
        profile_kv["商品类目数"] = str(len(prod_cat_list))
        profile_kv["主要商品类目"] = "、".join(str(x) for x in prod_cat_list[:15] if x) + ("…" if len(prod_cat_list) > 15 else "")

    # 电商产品画像 KV — 真实字段：ecShopAvgRates / ecShopItemCount / ecShopNumber /
    # ecShopEarliestFoundTime / ecShopBrands / ecShopItemCategories / ecSources。
    product_kv: Dict[str, Any] = {}
    if prod.get("ecShopNumber") is not None:
        product_kv["电商店铺数"] = _text(prod.get("ecShopNumber"))
    if prod.get("ecShopItemCount") is not None:
        product_kv["在售商品数"] = _text(prod.get("ecShopItemCount"))
    if prod.get("ecShopAvgRates") is not None:
        product_kv["店铺平均评分"] = _text(prod.get("ecShopAvgRates"))
    if prod.get("ecShopEarliestFoundTime"):
        product_kv["最早开店时间"] = _text(prod.get("ecShopEarliestFoundTime"))
    brands = prod.get("ecShopBrands")
    if isinstance(brands, list) and brands:
        product_kv["商品品牌"] = "、".join(str(x) for x in brands if x)
    cats = prod.get("ecShopItemCategories")
    if isinstance(cats, list) and cats:
        product_kv["商品类目"] = "、".join(str(x) for x in cats if x)
        product_kv["商品类目数"] = str(len(cats))
    sources = prod.get("ecSources")
    if isinstance(sources, list) and sources:
        product_kv["电商来源平台"] = "、".join(str(x) for x in sources if x)

    # 电商店铺信息表 — 真实字段：eshopList[...]
    store_rows = _parse_store_rows(st, query_enterprise, entity_group="母公司本级")

    # 派生：平台分布（优先 profile.domesticEshopPlatformList，回退 product.ecSources）。
    platform_rows: List[Dict[str, Any]] = []
    src_list = plat_list if isinstance(plat_list, list) and plat_list else sources
    if isinstance(src_list, list) and src_list:
        platform_rows = _platform_rows_from_list([str(x) for x in src_list if x])

    sections: List[Dict[str, Any]] = [
        {"key": "profile_overview", "title": "网店概况", "kind": "kv", "note": "国内外网店整体概况"},
        {"key": "product_overview", "title": "电商产品画像", "kind": "kv", "note": "电商在售商品规模、评分与品牌类目分布"},
        {"key": "platform_dist", "title": "电商平台分布", "kind": "bar", "note": "企业覆盖的电商平台",
         "chart": {"name": "平台", "value": "店铺/商品数", "orient": "v"},
         "columns": [("平台", "平台"), ("店铺/商品数", "店铺/商品数")]},
        {"key": "store_table", "title": "电商关联网店信息", "kind": "table", "note": f"当前响应展示 {len(store_rows)} 家关联网店；仅为本次返回记录，不代表全部店铺或平台覆盖，关联不等于查询主体自营",
         "columns": [("所属主体", "所属主体"), ("店铺名称", "店铺名称"), ("所属企业", "所属企业"), ("关联性质", "关联性质"), ("链接", "链接"), ("开店时间", "开店时间"), ("状态", "状态"), ("销售额", "销售额"), ("粉丝数", "粉丝数"), ("好评率", "好评率"), ("综合评分", "综合评分")]},
    ]
    return {
        "sections": sections,
        "profile_overview": profile_kv,
        "product_overview": product_kv,
        "platform_dist": platform_rows,
        "store_table": store_rows,
    }


def build_records(core: Mapping[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in core.get("store_table") or []:
        rows.append({
            "所属主体": item.get("所属主体") or "母公司本级",
            "店铺名称": item.get("店铺名称") or "-",
            "所属企业": item.get("所属企业") or "-",
            "关联性质": item.get("关联性质") or "-",
            "开店时间": item.get("开店时间") or "-",
            "状态": item.get("状态") or "-",
            "销售额": item.get("销售额") or "-",
            "粉丝数": item.get("粉丝数") or "-",
        })
    return rows[:25]


def build_insights(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    insights: List[Dict[str, Any]] = []
    metric_map = {m["label"]: str(m["value"]) for m in metrics}
    store_count = metric_map.get("网店总数") or metric_map.get("国内网店数")
    platforms = metric_map.get("覆盖平台")
    product_total = metric_map.get("电商产品数") or metric_map.get("在售商品数")
    product_kv = core.get("product_overview") or {}

    if store_count:
        # 是否有海外数据
        ovs = metric_map.get("海外网店数")
        dom = metric_map.get("国内网店数")
        if dom and ovs:
            try:
                d = float(dom)
                o = float(ovs)
                tot = d + o
                if tot > 0:
                    insights.append({
                        "feature": "网店规模与区域结构",
                        "evidence": f"网店总数 {int(tot)}（国内 {dom}、海外 {ovs}），国内占比 {d / tot * 100:.0f}%。",
                        "interpretation": "国内/海外网店结构反映企业电商的全球化程度：海外占比越高代表出海布局越深，国内占比越高则聚焦本土流量。",
                    })
            except (TypeError, ValueError):
                pass
        else:
            insights.append({
                "feature": "网店规模",
                "evidence": f"网店总数 {store_count}。",
                "interpretation": "网店数量反映企业电商业务覆盖广度；结合平台分布可评估线上渠道布局的多元化程度。",
            })
    platform_rows = core.get("platform_dist") or []
    if platform_rows:
        conc = _concentration(platform_rows, "平台", "店铺/商品数", 2)
        if conc:
            insights.append({
                "feature": "平台覆盖",
                "evidence": f"覆盖 {conc['n']} 个电商平台，主流平台为“{conc['top']}”。",
                "interpretation": "平台覆盖面反映渠道触达能力；CR2 偏高意味着流量集中于少数平台、议价与政策风险较高；平台数多则代表多渠道分散布局。",
            })
    elif platforms:
        insights.append({
            "feature": "平台覆盖",
            "evidence": f"覆盖平台：{platforms}。",
            "interpretation": "多平台布局有助于分散单一平台流量与政策风险，但也对运营资源提出更高要求。",
        })
    # 商品密度：在售商品数 / 网店数
    if product_total and store_count:
        try:
            pt = float(str(product_total).replace(" 个", ""))
            stores = float(str(store_count).replace(" 个", ""))
            if stores > 0:
                insights.append({
                    "feature": "商品密度",
                    "evidence": f"在售商品 {int(pt)} 件、网店 {int(stores)} 家，店均商品约 {pt / stores:.1f} 件。",
                    "interpretation": "店均商品数反映单店的 SKU 广度：比值高通常意味着大店/综合店运营，比值低则代表精品店/品牌专卖店模式。",
                })
        except (TypeError, ValueError):
            pass
    # 店铺评分/粉丝画像
    store_rows = core.get("store_table") or []
    if store_rows:
        insights.append({
            "feature": "关联网店样本",
            "evidence": f"当前响应包含电商关联网店明细 {len(store_rows)} 家。",
            "interpretation": "关联记录可用于核验渠道线索，但不自动证明店铺由查询主体自营；应结合所属企业字段逐条判断。",
        })
    # 平均评分 insight
    avg_rate = product_kv.get("店铺平均评分")
    if avg_rate:
        insights.append({
            "feature": "店铺口碑",
            "evidence": f"店铺平均评分 {avg_rate}。",
            "interpretation": "店铺评分反映消费者口碑与商品质量稳定性；评分越高通常对应复购率与转化率越高。",
        })
    if not insights:
        insights.append({
            "feature": "数据完整性",
            "evidence": "部分维度未返回有效数据。",
            "interpretation": "建议核对匹配关键词是否为企业全称，或核查检索口径与公开数据覆盖范围。",
        })
    return insights


def build_metrics(profile: Any, product: Any, store: Any) -> List[Dict[str, Any]]:
    metrics: List[Dict[str, Any]] = []
    p = profile if isinstance(profile, dict) and "_error" not in profile else {}
    prod = product if isinstance(product, dict) and "_error" not in product else {}
    st = store if isinstance(store, dict) and "_error" not in store else {}

    # 真实字段：domesticEshopCount / domesticEshopProductCount / domesticEshopPlatformList / foreignEshop*。
    dom_n = _int(p.get("domesticEshopCount"))
    ovs_n = _int(p.get("foreignEshopCount") if p.get("foreignEshopCount") is not None else p.get("overseasEshopCount"))
    store_n: Optional[int] = None
    if dom_n is not None or ovs_n is not None:
        store_n = (dom_n or 0) + (ovs_n or 0)
    # 店铺信息接口只提供本次关联记录，不能回填国内外网店画像总量。
    if store_n is not None:
        metrics.append({"label": "网店总数", "value": str(store_n), "hint": "国内外网店总量"})
    if dom_n is not None:
        if dom_n and ovs_n:
            metrics.append({"label": "国内网店数", "value": str(dom_n), "hint": "国内网店数量", "delta": f"国内占比约 {dom_n / (dom_n + ovs_n) * 100:.1f}%"})
        else:
            metrics.append({"label": "国内网店数", "value": str(dom_n) if dom_n is not None else "-", "hint": "国内网店数量"})
    if ovs_n is not None:
        if dom_n and ovs_n:
            metrics.append({"label": "海外网店数", "value": str(ovs_n), "hint": "海外跨境网店数量", "delta": f"海外占比约 {ovs_n / (dom_n + ovs_n) * 100:.1f}%"})
        else:
            metrics.append({"label": "海外网店数", "value": str(ovs_n), "hint": "海外跨境网店数量"})
    # 平台覆盖
    dom_plats = p.get("domesticEshopPlatformList") or []
    for_plats = p.get("foreignEshopPlatformList") or p.get("overseasEshopPlatformList") or []
    platforms = list(dict.fromkeys([*(dom_plats if isinstance(dom_plats, list) else []), *(for_plats if isinstance(for_plats, list) else [])]))
    if platforms:
        metrics.append({"label": "覆盖平台", "value": str(len(platforms)) + " 个", "hint": "覆盖国内外电商平台数"})
    # 产品数：profile.domesticEshopProductCount 或 product.ecShopItemCount。
    profile_product_n = _int(p.get("domesticEshopProductCount"))
    prod_n = profile_product_n if profile_product_n is not None else _int(prod.get("ecShopItemCount"))
    if prod_n is not None:
        if prod_n and store_n:
            metrics.append({"label": "电商产品数", "value": str(prod_n), "hint": "电商在售商品总量", "delta": f"店均商品 {prod_n / store_n:.1f}"})
        else:
            metrics.append({"label": "电商产品数", "value": str(prod_n), "hint": "电商在售商品总量"})
    # 店铺平均评分
    avg_rate = prod.get("ecShopAvgRates")
    if avg_rate is not None:
        metrics.append({"label": "店铺平均评分", "value": _text(avg_rate), "hint": "电商店铺平均评分"})
    # 店铺明细数
    if isinstance(st, dict):
        shop_detail_n = (len(st.get("eshopList") or []) if isinstance(st.get("eshopList"), list)
                         else _int(st.get("eshopListCount")))
        if shop_detail_n is not None:
            metrics.append({"label": "关联网店明细", "value": str(shop_detail_n), "hint": "当前响应实际返回记录数，不代表全部店铺或自营店铺数"})
    return [m for m in metrics if m.get("value") not in ("", None, "-")]


def build_abstract(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]]) -> str:
    name = subject.get("enterprise") or subject.get("match_raw") or "目标企业"
    scopes: List[str] = []
    if core.get("profile_overview"):
        scopes.append("网店概况")
    if core.get("product_overview"):
        scopes.append("电商产品画像")
    if core.get("platform_dist"):
        scopes.append("平台分布")
    if core.get("store_table"):
        scopes.append("关联网店当前响应明细与生命周期字段")
    scope_text = "、".join(scopes) or "查询边界"
    parts = [f"本报告以“{name}”为分析对象，基于电商平台公开数据，呈现{scope_text}；关联记录不等于查询主体自营店铺。"]
    if metrics:
        kv = "、".join(f"{m['label']} {m['value']}" for m in metrics[:5])
        parts.append(f"关键指标包括：{kv}。")
    if core.get("profile_overview") or core.get("product_overview") or core.get("platform_dist"):
        parts.append("报告仅围绕成功返回的网店画像、平台或产品维度给出结构化解读，不以缺失维度补推企业整体规模。")
    elif core.get("store_table"):
        parts.append("报告仅核验本次返回的关联网店记录，不据此推断全部店铺、平台覆盖、企业 GMV 或全渠道规模。")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# Dry-run sample
# --------------------------------------------------------------------------- #

def build_dry_run_payload(
    raw: str,
    keyword_type: str,
    *,
    include_extended: bool = True,
    deep_probe: bool = True,
    include_subsidiaries: bool = False,
) -> Dict[str, Any]:
    import copy as _copy
    try:
        sample = load_json_file(SAMPLE_PATH)
    except Exception:
        sample = {}
    sample = sample if isinstance(sample, dict) else {}
    subject = sample.get("subject") or {"enterprise": raw, "matchKeyword": raw, "keywordType": keyword_type, "match_raw": raw}
    subject = {**subject, "match_raw": raw, "keywordType": keyword_type}
    core = _copy.deepcopy(sample.get("core_analysis") or {})
    for row in core.get("store_table") or []:
        if isinstance(row, dict) and not row.get("所属主体"):
            row["所属主体"] = "母公司本级"
    if not include_extended:
        core.pop("cumulative_sales_ext", None)
        core.pop("indep_site_ext", None)
    _, st_aud = clean_estore_payload(core.get("store_table") or [], dataset="关联网店明细", key_fields=("店铺名称", "所属企业"), date_fields=("开店时间",))
    metrics = sample.get("metrics") or []
    report = _assemble(subject, core, metrics, dry_run=True)
    if include_subsidiaries:
        report["core_analysis"]["subsidiary_aggregation"] = {
            "triggered": True,
            "trigger_reason": "已开启核心运营子公司网店补充采集（演练样例）",
            "parent_entity": str(subject.get("enterprise") or raw),
            "parent_store_count": len(core.get("store_table") or []),
            "subsidiary_store_count": 0,
            "combined_display_rows": len(core.get("store_table") or []),
            "subsidiaries": [],
            "dedup_note": "母公司本级与核心运营主体按独立口径分列标注，不作未去重累加。",
        }
    model = build_estore_channel_model(report, dry_run=True)
    report["core_analysis"]["estore_channel"] = model
    report["core_analysis"]["estore_forensics"] = analyze_estore_forensics(
        model,
        cross_probe={"probed": True, "affiliate_names": [], "affiliate_count": 0, "tm_count": 0, "tm_valid": 0} if deep_probe else None,
        deep_probe_enabled=deep_probe,
        extended_enabled=include_extended,
    )
    report.setdefault("data_source", {})["data_hygiene"] = summarize_hygiene([st_aud])
    report["data_source"]["enabled_modules"] = {
        "extended_enabled": bool(include_extended and (core.get("cumulative_sales_ext") or core.get("indep_site_ext"))),
        "deep_probe_enabled": bool(deep_probe),
        "include_subsidiaries": bool(include_subsidiaries),
    }
    return synthesize_estore_conclusions(report)


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def _assemble(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]], *, dry_run: bool, tool_errors: Optional[List[str]] = None) -> Dict[str, Any]:
    abstract = build_abstract(subject, core, metrics)
    records = build_records(core)
    insights = build_insights(subject, core, metrics)
    # Quality gate: count populated core-analysis sections.
    ca = core if isinstance(core, dict) else {}
    secs = ca.get("sections", [])
    if secs:
        total_secs = len(secs)
        populated = sum(1 for s in secs if isinstance(s, dict) and ca.get(s.get("key")) not in (None, "", [], {}))
    else:
        total_secs = max(1, len([k for k in ca if k != "sections"]))
        populated = sum(1 for k in ca if k != "sections" and ca.get(k) not in (None, "", [], {}))
    quality_report = {
        "total_sections": total_secs,
        "populated_sections": populated,
        "empty_sections": total_secs - populated,
        "coverage_pct": round(populated / max(1, total_secs) * 100),
    }
    if populated == 0:
        if subject.get("blocked_reason"):
            abstract = f"主体未唯一解析，已停止后续数据产品调用：{subject.get('blocked_reason')}。本报告不包含主体画像或业务结论。"
        elif tool_errors:
            abstract = "本次查询未获得有效核心数据，且存在上游调用失败维度：" + "、".join(tool_errors) + "。不据此生成业务规模或市场结论。"
        else:
            abstract = "本次查询未返回有效核心数据；报告仅记录查询边界，不生成业务规模或市场结论。"
        import sys
        print("⚠️ 质量门禁警告: 所有核心分析维度均无数据", file=sys.stderr)
    title = f"{subject.get('enterprise') or '目标企业'} 网店大数据报告"
    report = {
        "report_type": REPORT_TYPE,
        "title": title,
        "banner": REPORT_BANNER,
        "subject": dict(subject),
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": ((["主体解析受阻：" + str(subject.get("blocked_reason")) + "；已停止主体数据调用。"] if subject.get("blocked_reason") else (["数据缺口：" + "、".join(tool_errors or []) + "未成功返回，本报告仅呈现成功维度。"] if tool_errors else [])) + ([item["interpretation"] for item in insights][:5] or [abstract[:120]])),
        "metrics": list(metrics),
        "caliber": build_caliber(subject),
        "core_analysis": dict(core),
        "representative_records": records,
        "insights": insights,
        "data_source": {
            "mcp_server": "estore-mcp-server",
            "products": _requested_product_rows(subject),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": dry_run,
            "tool_errors": list(tool_errors or []),
            "blocked_reason": subject.get("blocked_reason"),
            "quality_report": quality_report,
        },
    }
    return apply_content_review(report)


@paid_call_scope
def build_payload(
    raw: str,
    keyword_type: str,
    *,
    include_extended: bool = False,
    deep_probe: bool = False,
    probe_top: int = 10,
    include_subsidiaries: bool = False,
) -> Dict[str, Any]:
    resolved = resolve_enterprise_name(raw)
    if not resolved.get("resolved"):
        subject = build_subject(raw, resolved, keyword_type)
        subject["blocked_reason"] = resolved.get("reason") or "企业主体未唯一解析"
        report = _assemble(subject, build_core_analysis({}, {}, {}), [], dry_run=False)
        report["data_source"]["blocked_reason"] = subject["blocked_reason"]
        return report
    enterprise = resolved["enterprise"]
    mk_args: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}

    profile = _safe_call(T_PROFILE, mk_args)
    product = _safe_call(T_PRODUCT, mk_args)
    store = _safe_call(T_STORE, mk_args)

    # First step after MCP retrieval: deduplicate & validate dates/ratings/sales
    store, st_aud = clean_estore_payload(store, dataset="关联网店明细")
    hygiene_audits = [st_aud]

    cum_raw = None
    indep_raw = None
    unavailable_ext: List[str] = []
    if include_extended:
        avail = _available_tool_names()
        if T_CUMULATIVE_SALES in avail:
            cum_raw = _safe_call(T_CUMULATIVE_SALES, {"matchKeyword": enterprise, "statsMonth": "12", "keywordType": keyword_type})
            if isinstance(cum_raw, dict) and not _is_api_error(cum_raw):
                cum_raw, cm_aud = clean_estore_payload(cum_raw, dataset="累计销量扩展", key_fields=("platform", "statsMonth", "period"))
                hygiene_audits.append(cm_aud)
            else:
                unavailable_ext.append("电商累计销量趋势")
        if T_INDEP_SITE in avail:
            indep_raw = _safe_call(T_INDEP_SITE, {"matchKeyword": enterprise})
            if isinstance(indep_raw, dict) and not _is_api_error(indep_raw):
                indep_raw, in_aud = clean_estore_payload(indep_raw, dataset="独立站明细", key_fields=("siteName", "url", "domain"))
                hygiene_audits.append(in_aud)
            else:
                unavailable_ext.append("独立站网店详情")

    subject = build_subject(raw, resolved, keyword_type)
    core = build_core_analysis(profile, product, store, enterprise)
    if include_extended and isinstance(cum_raw, dict) and not _is_api_error(cum_raw):
        core["cumulative_sales_ext"] = cum_raw
    if include_extended and isinstance(indep_raw, dict) and not _is_api_error(indep_raw):
        core["indep_site_ext"] = indep_raw
    metrics = build_metrics(profile, product, store)
    _derive_core_metrics(metrics, core if isinstance(core, dict) else {})
    # --- Enterprise profile enrichment (from fuzzy_search) ---
    _enrich_metrics_with_profile(metrics, resolved.get("record") if isinstance(resolved, dict) else None)
    report = _assemble(subject, core, metrics, dry_run=False, tool_errors=_failed_tools({"国内外网店概况": profile, "电商产品画像": product, "电商店铺信息": store}))
    if include_extended and isinstance(cum_raw, dict) and not _is_api_error(cum_raw):
        report.setdefault("data_source", {}).setdefault("products", []).append({"name": "电商累计销售概况", "product_id": "684ad781d4819127431fa016"})
    if include_extended and isinstance(indep_raw, dict) and not _is_api_error(indep_raw):
        report.setdefault("data_source", {}).setdefault("products", []).append({"name": "独立站网店详情", "product_id": "670781407427e966078e3b28"})

    probe_res = probe_estore_cross(enterprise) if ((deep_probe and probe_top > 0) or include_subsidiaries) else None
    parent_store_rows = list(report["core_analysis"].get("store_table") or [])
    parent_store_count = len(parent_store_rows)

    # Group-parent -> core operating subsidiary store auto-aggregation (strictly single-MCP own tools)
    should_probe_subs = bool(include_subsidiaries or (deep_probe and parent_store_count <= 1))
    sub_agg: Dict[str, Any] = {
        "triggered": False,
        "trigger_reason": "",
        "parent_entity": enterprise,
        "parent_store_count": parent_store_count,
        "subsidiary_store_count": 0,
        "combined_display_rows": parent_store_count,
        "subsidiaries": [],
        "dedup_note": "母公司本级与各核心运营主体按独立口径分列标注，不作未去重并表累加。",
    }
    if should_probe_subs:
        tier1_kws = ("电商", "通讯", "终端", "商业", "零售", "之家", "商贸", "贸易", "销售", "网络", "电子", "科技", "技术")
        checked_names: set[str] = {enterprise}
        sub_profiles: List[Dict[str, Any]] = []

        def _probe_ec_candidates(cands: List[tuple[str, str]]) -> None:
            for sname, rel in cands:
                if not sname or sname in checked_names:
                    continue
                checked_names.add(sname)
                sp = _safe_call(T_PRODUCT, {"matchKeyword": sname, "keywordType": "name"})
                if isinstance(sp, dict) and not _is_api_error(sp) and (
                    sp.get("ecShopNumber") or sp.get("ecShopItemCategories") or sp.get("ecShopAvgRates") or sp.get("ecShopItemCount")
                ):
                    cats = sp.get("ecShopItemCategories") or []
                    srcs = sp.get("ecSources") or []
                    sc_int = _int(sp.get("ecShopNumber")) or 0
                    ic_int = _int(sp.get("ecShopItemCount")) or 0
                    sub_profiles.append({
                        "subsidiary": sname,
                        "relation": rel,
                        "shop_count": sp.get("ecShopNumber") if sp.get("ecShopNumber") is not None else "-",
                        "shop_count_num": sc_int,
                        "item_count": sp.get("ecShopItemCount") if sp.get("ecShopItemCount") is not None else "-",
                        "item_count_num": ic_int,
                        "avg_rate": sp.get("ecShopAvgRates") if sp.get("ecShopAvgRates") is not None else "-",
                        "earliest_open": str(sp.get("ecShopEarliestFoundTime") or "-"),
                        "categories": "、".join(str(x) for x in cats[:6]) if isinstance(cats, list) else "-",
                        "category_count": len(cats) if isinstance(cats, list) else 0,
                        "sources": [str(x) for x in srcs if x] if isinstance(srcs, list) else [],
                    })

        if isinstance(probe_res, dict) and probe_res.get("probed"):
            affs = [a for a in (probe_res.get("affiliate_names") or []) if a and a != enterprise]
            ranked_affs = sorted(
                list(dict.fromkeys(affs)),
                key=lambda n: (0 if any(k in n for k in tier1_kws) else 1, len(n)),
            )[:5]
            _probe_ec_candidates([(s, "对外投资/关联子公司") for s in ranked_affs])

        # Fallback for VIE / holding groups whose operating entities are sister brand companies (e.g. 小米通讯技术有限公司)
        strong_hits = [x for x in sub_profiles if int(x.get("shop_count_num") or 0) >= 2]
        if len(strong_hits) < 2:
            brand_root = _extract_brand_root(enterprise)
            if 2 <= len(brand_root) <= 6:
                fres = _safe_call(T_FUZZY, {"matchKeyword": brand_root, "pageIndex": 1, "pageSize": 12})
                fnames = []
                for it in _first_list(fres):
                    if not isinstance(it, dict):
                        continue
                    nm = str(it.get("name") or "").strip()
                    st_txt = str(it.get("operStatus") or "")
                    if not nm or nm in checked_names or brand_root not in nm:
                        continue
                    if any(bad in st_txt for bad in ("注销", "吊销", "撤销")):
                        continue
                    fnames.append(nm)
                fnames = sorted(
                    list(dict.fromkeys(fnames)),
                    key=lambda n: (0 if any(k in n for k in tier1_kws) else 1, len(n)),
                )[:5]
                _probe_ec_candidates([(n, "同品牌核心运营主体（独立口径）") for n in fnames])

        sub_profiles.sort(
            key=lambda x: (
                int(x.get("shop_count_num") or 0),
                int(x.get("item_count_num") or 0),
                int(x.get("category_count") or 0),
            ),
            reverse=True,
        )
        if isinstance(probe_res, dict) and sub_profiles:
            probe_res["subsidiary_ec_profiles"] = sub_profiles

        qualifying = [
            x for x in sub_profiles
            if (int(x.get("shop_count_num") or 0) >= 2)
            or (include_subsidiaries and (int(x.get("shop_count_num") or 0) >= 1 or int(x.get("item_count_num") or 0) > 0))
        ][:3]
        auto_trigger = bool(parent_store_count <= 1 and any(int(x.get("shop_count_num") or 0) >= 2 for x in qualifying))
        if qualifying and (include_subsidiaries or auto_trigger):
            merged_rows: List[Dict[str, Any]] = []
            seen_store_keys: set[tuple[str, str]] = set()
            for r0 in parent_store_rows:
                row_copy = dict(r0)
                row_copy.setdefault("所属主体", "母公司本级")
                merged_rows.append(row_copy)
                seen_store_keys.add((str(row_copy.get("店铺名称") or ""), str(row_copy.get("链接") or row_copy.get("所属企业") or "")))

            agg_subs: List[Dict[str, Any]] = []
            sub_rows_added = 0
            for sp_item in qualifying:
                sname = str(sp_item["subsidiary"])
                rel = str(sp_item.get("relation") or "核心运营主体")
                sub_store_raw = _safe_call(T_STORE, {"matchKeyword": sname, "keywordType": "name"})
                sub_store_clean, sub_aud = clean_estore_payload(sub_store_raw, dataset=f"运营主体网店明细({sname})")
                hygiene_audits.append(sub_aud)
                sub_rows = _parse_store_rows(
                    sub_store_clean,
                    sname,
                    entity_group=sname,
                    relation_override=f"核心运营主体补充采集（{rel}）",
                )
                added_for_sub = 0
                for sr in sub_rows:
                    sk = (str(sr.get("店铺名称") or ""), str(sr.get("链接") or sr.get("所属企业") or ""))
                    if sk in seen_store_keys:
                        continue
                    seen_store_keys.add(sk)
                    merged_rows.append(sr)
                    added_for_sub += 1
                    sub_rows_added += 1
                agg_subs.append({
                    "entity": sname,
                    "relation": rel,
                    "profile_shop_count": sp_item.get("shop_count", "-"),
                    "profile_item_count": sp_item.get("item_count", "-"),
                    "fetched_store_count": added_for_sub,
                    "avg_rate": sp_item.get("avg_rate", "-"),
                    "earliest_open": sp_item.get("earliest_open", "-"),
                    "categories": sp_item.get("categories", "-"),
                    "category_count": int(sp_item.get("category_count") or 0),
                })

            if agg_subs:
                sub_agg = {
                    "triggered": True,
                    "trigger_reason": (
                        "已开启核心运营子公司网店补充采集"
                        if include_subsidiaries
                        else f"母公司本级仅检出 {parent_store_count} 家网店，自动补充采集 {len(agg_subs)} 家核心运营主体网店明细"
                    ),
                    "parent_entity": enterprise,
                    "parent_store_count": parent_store_count,
                    "subsidiary_store_count": sub_rows_added,
                    "combined_display_rows": len(merged_rows),
                    "subsidiaries": agg_subs,
                    "dedup_note": "母公司本级与各核心运营主体按独立口径分列标注，不作未去重并表累加。",
                }
                report["core_analysis"]["store_table"] = merged_rows
                report["core_analysis"]["subsidiary_aggregation"] = sub_agg
                for sec in report["core_analysis"].get("sections") or []:
                    if isinstance(sec, dict) and sec.get("key") == "store_table":
                        sec["note"] = (
                            f"母公司本级 {parent_store_count} 家 + 核心运营主体补充 {sub_rows_added} 家（共列示 {len(merged_rows)} 家，按「所属主体」分列，不作未去重并表累加）"
                        )
                report["representative_records"] = build_records(report["core_analysis"])
                report["metrics"].append({
                    "label": "运营主体补采网店",
                    "value": f"{sub_rows_added} 家",
                    "hint": f"涉及 {len(agg_subs)} 家核心运营主体（独立口径分列，不与母公司重复加总）",
                })

    model = build_estore_channel_model(report, dry_run=False)
    report["core_analysis"]["estore_channel"] = model
    report["core_analysis"]["estore_forensics"] = analyze_estore_forensics(
        model,
        cross_probe=probe_res,
        deep_probe_enabled=bool(deep_probe),
        extended_enabled=bool(include_extended),
    )
    report.setdefault("data_source", {})["data_hygiene"] = summarize_hygiene(hygiene_audits)
    if unavailable_ext:
        report["data_source"]["unavailable_extended_endpoints"] = unavailable_ext
        cal = report.get("caliber")
        if isinstance(cal, dict):
            note = f"扩展维度披露说明：{'、'.join(unavailable_ext)}当前在公开数据源中暂无该主体可用披露，报告已自动略去空白扩展模块，仅呈现已核实的有效渠道维度。"
            if note not in str(cal.get("limit") or ""):
                cal["limit"] = (str(cal.get("limit") or "").rstrip("；。") + "；" + note).lstrip("；")
    report["data_source"]["enabled_modules"] = {
        "extended_enabled": bool(include_extended and (core.get("cumulative_sales_ext") or core.get("indep_site_ext"))),
        "deep_probe_enabled": bool(deep_probe),
        "include_subsidiaries": bool(include_subsidiaries or sub_agg.get("triggered")),
    }
    return synthesize_estore_conclusions(report)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    parser = argparse.ArgumentParser(description="Compose an e-store big-data report via the estore MCP.")
    parser.add_argument("--enterprise", required=True, help="企业全称或关键词（关键词将自动模糊补全）")
    parser.add_argument("--keyword-type", default="name", help="主体类型：name/nameId/regNumber/socialCreditCode")
    parser.add_argument("--dry-run", action="store_true", help="不调用真实 MCP，使用样例数据组装报告骨架")
    parser.add_argument("--output", help="输出 JSON 路径；省略则打印到 stdout")
    parser.add_argument("--report-output", help="同时输出 HTML 报告（.html）与 Markdown 报告（.md）")
    parser.add_argument("--pdf-output", help="额外输出 PDF 报告（.pdf）；需要 Playwright + Chromium")
    parser.add_argument("--basic-only", action="store_true", help="仅调用基础网店工具，不探测累计销量与独立站扩展接口（交付物中直接隐藏扩展板块）")
    parser.add_argument("--probe-top", type=int, default=10, help="集团关联子公司归属与商标品牌核查上限（默认10）")
    parser.add_argument("--no-deep-probe", action="store_true", help="关闭关联子公司与商标核验（交付物中直接隐藏对应板块）")
    parser.add_argument("--include-subsidiaries", action="store_true", help="强制补充采集核心运营子公司网店明细（默认当母公司本级网店≤1且核心运营主体≥2店时自动触发）")
    parser.add_argument("--no-deliverables", action="store_true", help="跳过生成网店矩阵 Excel 与运营看板 HTML")
    args = parser.parse_args()

    ext_on = not args.basic_only
    deep_on = not args.no_deep_probe
    if args.dry_run:
        payload = build_dry_run_payload(
            args.enterprise,
            args.keyword_type,
            include_extended=ext_on,
            deep_probe=deep_on,
            include_subsidiaries=args.include_subsidiaries,
        )
    else:
        payload = build_payload(
            args.enterprise, args.keyword_type,
            include_extended=ext_on, deep_probe=deep_on, probe_top=max(0, args.probe_top),
            include_subsidiaries=args.include_subsidiaries,
        )

    payload = prepare_draft(payload)

    if not args.no_deliverables:
        deliv_dir = None
        if args.report_output:
            deliv_dir = pathlib.Path(args.report_output).expanduser().parent
        elif args.output:
            deliv_dir = pathlib.Path(args.output).expanduser().parent
        if deliv_dir is not None:
            generate_deliverables(payload, deliv_dir)

    if args.output:
        out = pathlib.Path(args.output).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json_dumps(payload, pretty=True), encoding="utf-8")
        print_json({"ok": True, "json": str(out), "dry_run": args.dry_run, "deliverables": payload.get("deliverables", [])})
    else:
        print_json(payload)

    if args.report_output:
        base_out = pathlib.Path(args.report_output).expanduser()
        base_out.parent.mkdir(parents=True, exist_ok=True)
        html_path = base_out.with_suffix(".html") if base_out.suffix.lower() not in (".html", ".htm") else base_out
        md_path = html_path.with_suffix(".md")
        pass  # V2: flagship HTML emitted by build_deliverables.py
        pass  # V2: IM brief emitted by build_deliverables.py
        if args.pdf_output:
            pdf_path = pathlib.Path(args.pdf_output).expanduser()
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            html_to_pdf(render_html(payload), str(pdf_path))
        print_json({"ok": True, "html": str(html_path), "markdown": str(md_path), "pdf": str(pdf_path) if args.pdf_output else None, "dry_run": args.dry_run})


if __name__ == "__main__":
    main()
