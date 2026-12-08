#!/usr/bin/env python3
"""L3 domain-internal + L4 cross-MCP deep forensic analysis for estore-skill."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional


def _norm(s: Any) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")


def analyze_estore_forensics(
    model: Mapping[str, Any],
    *,
    cross_probe: Optional[Mapping[str, Any]] = None,
    deep_probe_enabled: bool = False,
    extended_enabled: bool = True,
) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    subject = str(model.get("subject_name") or "")
    subj_norm = _norm(subject)
    stores = [s for s in (model.get("stores") or []) if isinstance(s, Mapping)]
    platforms = [p for p in (model.get("platforms") or []) if isinstance(p, Mapping)]

    sub_agg = model.get("subsidiary_aggregation") if isinstance(model.get("subsidiary_aggregation"), Mapping) else {}
    parent_stores = [s for s in stores if str(s.get("entity_group") or "母公司本级") == "母公司本级"]
    sub_stores = [s for s in stores if str(s.get("entity_group") or "母公司本级") != "母公司本级"]

    # Subsidiary auto-aggregation highlight (parent vs core operating subsidiaries)
    if sub_agg.get("triggered"):
        subs_list = [x for x in (sub_agg.get("subsidiaries") or []) if isinstance(x, Mapping)]
        sub_desc = "；".join(
            f"「{x.get('entity', '-')}」标称 {x.get('profile_shop_count', '-')} 店/{x.get('profile_item_count', '-')} 商品、本次采得 {x.get('fetched_store_count', 0)} 店明细"
            for x in subs_list[:3]
        )
        findings.append({
            "layer": "集团主体口径拆解",
            "title": f"母公司本级直属网店 {len(parent_stores)} 家，已补充采集 {len(subs_list)} 家核心运营主体共 {len(sub_stores)} 家网店明细",
            "risk_level": "核心发现",
            "evidence": f"{sub_agg.get('trigger_reason') or '已分主体采集'}；运营主体明细：{sub_desc or '-'}。",
            "action": "母公司本级与核心运营主体网店已按「所属主体」独立分列，商业分析请结合实际股权/并表口径单独引用，避免未去重直接加总。",
        })

    # Self-operated vs associated-entity separation (evaluated on parent stores to avoid false alarms on tagged subsidiary rows)
    self_cnt = 0
    other_owners: List[str] = []
    closed_cnt = 0
    for s in stores:
        own = str(s.get("owner") or "").strip()
        onorm = _norm(own)
        eg = str(s.get("entity_group") or "母公司本级")
        if eg == "母公司本级" and onorm and subj_norm and (subj_norm in onorm or onorm in subj_norm):
            self_cnt += 1
        elif eg == "母公司本级" and own and own != "-":
            other_owners.append(own)
        if any(k in str(s.get("status") or "") for k in ("下线", "关", "停", "注")):
            closed_cnt += 1

    if parent_stores:
        non_self = len(parent_stores) - self_cnt
        if non_self > 0:
            findings.append({
                "layer": "主体归属剥离",
                "title": "母公司关联网店中存在异名所属企业（需区分自营与经销）",
                "risk_level": "中关注" if non_self / len(parent_stores) >= 0.5 else "提示参考",
                "evidence": f"母公司本级 {len(parent_stores)} 家关联网店中，直属目标企业主体 {self_cnt} 家，其余 {non_self} 家登记在其他主体名下（示例：{'、'.join(list(dict.fromkeys(other_owners))[:3]) or '-'}）。",
                "action": "注意区分，不宜直接将非直属主体店铺销售额直接并入目标公司电商自营营收，应结合股权/授权关系剥离经销与代运营渠道。",
            })
    if stores and closed_cnt > 0:
        findings.append({
            "layer": "店铺生命周期",
            "title": "检出已下线/关停网店记录",
            "risk_level": "中关注" if closed_cnt / len(stores) >= 0.4 else "提示参考",
            "evidence": f"当前列示 {len(stores)} 家店铺中有 {closed_cnt} 家状态为已下线/关停（占比约 {closed_cnt / len(stores) * 100:.0f}%）。",
            "action": "排查关店原因系品牌渠道整合升级还是平台违规清退/运营收缩。",
        })

    # Platform concentration
    if len(platforms) >= 2:
        tot_p = sum(float(p.get("count") or 0) for p in platforms)
        if tot_p > 0:
            top_p = max(platforms, key=lambda x: float(x.get("count") or 0))
            share = float(top_p.get("count") or 0) / tot_p * 100.0
            if share >= 70.0:
                findings.append({
                    "layer": "渠道集中度",
                    "title": "单一电商平台流量依赖度偏高",
                    "risk_level": "提示参考",
                    "evidence": f"已披露 {len(platforms)} 个平台中，「{top_p.get('platform', '-')}」占比约 {share:.0f}%。",
                    "action": "评估单一平台佣金/投流政策变化对线上转化成本的敏感性。",
                })

    # Extended indep site / cumulative sales (only when extended_enabled)
    if extended_enabled:
        indep = [x for x in (model.get("indep_sites") or []) if isinstance(x, Mapping)]
        if indep:
            findings.append({
                "layer": "跨境独立站",
                "title": "识别跨境/品牌独立站 DTC 触点",
                "risk_level": "提示参考",
                "evidence": f"扩展核查识别独立站记录 {len(indep)} 条，具备直面海外或私域消费者触达能力。",
                "action": "结合海关出口与海外商标布局核验独立站合规及履约体系。",
            })

    # Affiliate ownership & trademark backing (ONLY when deep_probe_enabled)
    cross_rows: List[Dict[str, Any]] = []
    sub_ecs: List[Dict[str, Any]] = []
    if deep_probe_enabled and isinstance(cross_probe, Mapping) and cross_probe.get("probed"):
        affs = list(cross_probe.get("affiliate_names") or [])
        aff_norms = {_norm(a) for a in affs if _norm(a)}
        matched_aff = [o for o in set(other_owners) if any(_norm(o) in an or an in _norm(o) for an in aff_norms)]
        ext_third_party = [o for o in set(other_owners) if o not in matched_aff]
        cross_rows.append({
            "核验维度": "异名店铺主体与持股子公司/分支穿透对照",
            "来源MCP": "工商与网店商标专项数据",
            "核查结果": f"穿透子公司/分支 {len(affs)} 家；异名店铺所属主体中命中集团关联方 {len(matched_aff)} 家、外部/未穿透主体 {len(ext_third_party)} 家",
            "关注级别": "中关注" if ext_third_party else "提示参考",
        })
        tm_cnt = int(cross_probe.get("tm_count") or 0)
        tm_val = int(cross_probe.get("tm_valid") or 0)
        cross_rows.append({
            "核验维度": "线上旗舰店与商标品牌底座对齐",
            "来源MCP": "工商与网店商标专项数据",
            "核查结果": f"主体商标总量 {tm_cnt} 件（当前有效 {tm_val} 件），对照母公司关联网店 {len(parent_stores)} 家" + (f"、运营主体补采 {len(sub_stores)} 家" if sub_stores else ""),
            "关注级别": "中关注" if (stores and tm_val == 0) else "提示参考",
        })
        if matched_aff or ext_third_party:
            findings.append({
                "layer": "关联主体权属穿透",
                "title": "关联网店异名主体股权穿透核验",
                "risk_level": "中关注" if ext_third_party else "提示参考",
                "evidence": f"穿透对外投资与分支机构共 {len(affs)} 家，确认 {len(matched_aff)} 家为集团关联方运营主体，{len(ext_third_party)} 家属外部经销或未穿透主体。",
                "action": "尽调/营收评估时仅将集团并表关联方店铺纳入内口径，外部主体店铺列作授权渠道线索。",
            })
        sub_ecs = [dict(x) for x in (cross_probe.get("subsidiary_ec_profiles") or []) if isinstance(x, Mapping)]
        if sub_ecs:
            def _sub_rank(x: Mapping[str, Any]) -> tuple[int, int, int]:
                sc = int(x["shop_count"]) if str(x.get("shop_count", "")).isdigit() else 0
                ic = int(x["item_count"]) if str(x.get("item_count", "")).isdigit() else 0
                return (sc, ic, int(x.get("category_count") or 0))
            sub_ecs.sort(key=_sub_rank, reverse=True)
            top_sub = sub_ecs[0]
            rel_txt = str(top_sub.get("relation") or "集团关联运营主体（独立口径）")
            cross_rows.append({
                "核验维度": "控股/同品牌运营主体电商补采（独立口径）",
                "来源MCP": "工商与网店商标专项数据",
                "核查结果": "；".join(
                    f"{x['subsidiary']}（{x.get('relation', '独立口径')}；店铺 {x.get('shop_count', '-')} 家、商品 {x.get('item_count', '-')} 件、评分 {x['avg_rate']}、最早开店 {x['earliest_open']}、覆盖 {x['category_count']} 类：{x['categories'] or '-'}）"
                    for x in sub_ecs[:3]
                ),
                "关注级别": "中关注",
            })
            if not sub_agg.get("triggered"):
                findings.append({
                    "layer": "集团电商主体识别",
                    "title": f"母体直属网店稀少（仅 {len(parent_stores)} 家），穿透命中核心运营主体「{top_sub['subsidiary']}」（{top_sub.get('shop_count', '-')} 店 / {top_sub.get('item_count', '-')} 商品 / {top_sub['category_count']} 类目）",
                    "risk_level": "中关注",
                    "evidence": f"母体仅返回 {len(parent_stores)} 家关联网店，但{rel_txt}「{top_sub['subsidiary']}」最早开店 {top_sub['earliest_open']}、店铺 {top_sub.get('shop_count', '-')} 家、商品 {top_sub.get('item_count', '-')} 件、平均评分 {top_sub['avg_rate']}、覆盖 {top_sub['category_count']} 个类目（{top_sub['categories'] or '-'}）。",
                    "action": "建议以实际电商运营主体单独检索核验完整旗舰店明细，避免与母公司口径混同或重复加总。",
                })

    if not findings:
        findings.append({
            "layer": "基线核查",
            "title": "网店渠道矩阵基线复核",
            "risk_level": "提示参考",
            "evidence": f"当前口径核验关联网店 {len(stores)} 家、覆盖平台 {len(platforms)} 个，未检出显著关店或主体混同异常。",
            "action": "样本销售额不外推全网 GMV，重大商业决策建议结合平台后台或审计数据核验。",
        })

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "extended_enabled": bool(extended_enabled),
        "self_store_count": self_cnt,
        "other_owner_count": max(0, len(parent_stores) - self_cnt),
        "parent_store_count": len(parent_stores),
        "subsidiary_store_count": len(sub_stores),
        "findings": findings,
        "cross_verifications": cross_rows,
        "subsidiary_ec_profiles": sub_ecs,
        "summary_kpis": [
            {"label": "母公司/运营主体店铺", "value": f"{len(parent_stores)}/{len(sub_stores)} 家", "hint": "母公司本级与核心运营主体独立分列"},
            {"label": "深度研判信号", "value": f"{len(findings)} 项", "hint": "归属剥离、生命周期" + ("及子公司主体穿透" if deep_probe_enabled else "")},
        ],
    }
