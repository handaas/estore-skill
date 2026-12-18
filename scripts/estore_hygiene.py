#!/usr/bin/env python3
"""First-step MCP data hygiene (dedup, rating/sales anomaly flags, date normalization) for estore-skill."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}


def norm_key(val: Any) -> str:
    if val in (None, ""):
        return ""
    s = str(val).strip().replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s.casefold() in _SENTINELS else s.casefold()


def _to_float(val: Any) -> float | None:
    if val in (None, ""):
        return None
    try:
        s = re.sub(r"[,¥￥元万件人+\s]", "", str(val))
        return float(s) if s and s != "-" else None
    except (TypeError, ValueError):
        return None


def clean_category_list(raw_list: Sequence[Any]) -> Tuple[List[str], int]:
    """Normalize noisy category labels (strip quotes, trailing '>', deduplicate)."""
    cleaned: List[str] = []
    seen: set[str] = set()
    removed = 0
    for item in raw_list or []:
        s = str(item or "").strip().strip('"').strip("'").strip("“”")
        s = re.sub(r"\s*>\s*$", "", s).strip()
        s = re.sub(r"\s+", " ", s)
        if not s or s.lower() in _SENTINELS or s in (",", "，", "、", ";", "；"):
            removed += 1
            continue
        k = s.casefold()
        if k in seen:
            removed += 1
            continue
        seen.add(k)
        cleaned.append(s)
    return cleaned, removed


def clean_estore_payload(
    payload: Any,
    *,
    dataset: str = "电商店铺明细",
    key_fields: Sequence[str] = ("shopName", "eshopName", "storeName", "shop_name", "eshopUrl", "shopUrl", "url", "链接", "platform", "enterpriseName"),
    date_fields: Sequence[str] = ("eshopFoundTime", "openTime", "createTime", "open_time", "开店时间"),
) -> Tuple[Any, Dict[str, Any]]:
    if not isinstance(payload, Mapping) and not isinstance(payload, list):
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}
    list_key: str | None = None
    if isinstance(payload, list):
        rows = payload
    else:
        rows = []
        for k in ("eshopList", "resultList", "list", "items", "records", "data"):
            if isinstance(payload.get(k), list):
                list_key = k
                rows = payload[k]
                break
        if list_key is None:
            return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    raw_count = 0
    dedup_removed = 0
    seen: set[Tuple[str, ...]] = set()
    cleaned: List[Any] = []
    anomalies: List[Dict[str, str]] = []
    now_year = dt.datetime.now().year

    for raw in rows:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        row = dict(raw)
        name_lbl = str(row.get("shopName") or row.get("eshopName") or row.get("storeName") or row.get("店铺名称") or "-")[:28]
        for df in date_fields:
            dv = row.get(df)
            if isinstance(dv, str) and dv.strip():
                m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", dv)
                if m:
                    y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    row[df] = f"{y:04d}-{mo:02d}-{da:02d}"
                    if y < 1995 or y > now_year + 1:
                        anomalies.append({"dataset": dataset, "item": name_lbl, "issue": f"开店日期越界({dv})"})
        for rk in ("score", "rate", "shopScore", "综合评分"):
            rv = _to_float(row.get(rk))
            if rv is not None and (rv < 0 or rv > 10.0):
                anomalies.append({"dataset": dataset, "item": name_lbl, "issue": f"店铺评分越界({row.get(rk)})"})
        for sk in ("salesAmount", "saleAmount", "fansCount", "fans"):
            sv = _to_float(row.get(sk))
            if sv is not None and sv < 0:
                anomalies.append({"dataset": dataset, "item": name_lbl, "issue": f"负值指标({sk}={row.get(sk)})"})
        sig = tuple(norm_key(row.get(k)) for k in key_fields)
        if any(sig):
            if sig in seen:
                dedup_removed += 1
                continue
            seen.add(sig)
        cleaned.append(row)

    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    if isinstance(payload, list):
        return cleaned, audit
    out = dict(payload)
    out[list_key] = cleaned
    return out, audit


def summarize_hygiene(audits: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    raw_total = sum(int(a.get("raw_count") or 0) for a in audits)
    dedup_total = sum(int(a.get("dedup_removed") or 0) for a in audits)
    clean_total = sum(int(a.get("clean_count") or 0) for a in audits)
    anoms: List[Dict[str, str]] = []
    for a in audits:
        anoms.extend(a.get("anomalies") or [])
    parts = [f"核查网店与扩展明细 {raw_total} 条，清洗后有效 {clean_total} 条"]
    if dedup_total:
        parts.append(f"去重剔除 {dedup_total} 条")
    if anoms:
        parts.append(f"标注日期/评分异常 {len(anoms)} 处")
    return {
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "clean_records": clean_total,
        "anomaly_count": len(anoms),
        "anomalies": anoms[:10],
        "datasets": [dict(a) for a in audits],
        "summary_text": "；".join(parts) + "。",
    }
