#!/usr/bin/env python3
"""Deep forensic analysis for estore-skill: store lifecycle (active vs expired), channel mix, ownership & trademark moat."""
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
    lifecycle = model.get("lifecycle") if isinstance(model.get("lifecycle"), Mapping) else {}

    sub_agg = model.get("subsidiary_aggregation") if isinstance(model.get("subsidiary_aggregation"), Mapping) else {}
    parent_stores = [s for s in stores if str(s.get("entity_group") or "母公司本级") == "母公司本级"]
    sub_stores = [s for s in stores if str(s.get("entity_group") or "母公司本级") != "母公司本级"]

    # 1. Subsidiary auto-aggregation highlight (parent vs core operating subsidiaries)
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

    # 2. Store Lifecycle & Tenure Audit (explicitly separating Active vs Expired/Closed via isExpired)
    active_cnt = int(lifecycle.get("active_count") or 0)
    expired_cnt = int(lifecycle.get("expired_count") or 0)
    avg_tenure = lifecycle.get("avg_tenure_years")
    earliest_open = str(lifecycle.get("earliest_open_date") or "-")
    longest_shop = str(lifecycle.get("longest_store_name") or "-")
    max_tenure = lifecycle.get("max_tenure_years")
    if stores:
        if expired_cnt > 0:
            exp_ratio = round(expired_cnt / len(stores) * 100.0, 1)
            exp_names = [str(s.get("shop_name") or "-") for s in stores if s.get("is_expired") is True][:4]
            exp_years = sorted({str(s.get("open_time") or "")[:4] for s in stores if s.get("is_expired") is True and len(str(s.get("open_time") or "")) >= 4})
            yr_hint = f"，开店年份集中于 {'/'.join(exp_years)} 年" if exp_years else ""
            findings.append({
                "layer": "店铺生命周期审计",
                "title": f"检出在营 {active_cnt} 家 / 已下线 {expired_cnt} 家（闭店率约 {exp_ratio}%）",
                "risk_level": "中关注" if exp_ratio >= 30.0 else "提示参考",
                "evidence": f"当前列示 {len(stores)} 家网店中，在营 {active_cnt} 家、已下线 {expired_cnt} 家（示例：{'、'.join(exp_names)}{yr_hint}）；最早开店 {earliest_open}" + (f"（平均店龄 {avg_tenure} 年）" if avg_tenure is not None else "") + "。",
                "action": "排查已下线店铺系多品牌/细分频道战略收缩整合，还是平台考核清退；评估营收能力时仅统计在营主力店铺。",
            })
        elif active_cnt > 0:
            tenure_bit = f"平均店龄 {avg_tenure} 年、最长运营店铺「{longest_shop}」（约 {max_tenure} 年）" if (avg_tenure is not None and max_tenure is not None) else f"最早开店 {earliest_open}"
            findings.append({
                "layer": "店铺生命周期审计",
                "title": f"当前列示 {active_cnt} 家网店全部处于在营状态（闭店率 0%）",
                "risk_level": "核心发现",
                "evidence": f"已核验 {len(stores)} 家关联网店（含在营 {active_cnt} 家、已下线 0 家），{tenure_bit}；主力旗舰矩阵存续稳定性良好。",
                "action": "持续跟踪长龄旗舰店粉丝沉淀与动销率走势，结合季度大促节奏监测主营平台流量份额变化。",
            })

    # 3. Domestic vs Cross-Border Channel Mix
    dom_n = lifecycle.get("domestic_store_count")
    for_n = lifecycle.get("foreign_store_count")
    for_share = lifecycle.get("foreign_share_pct")
    if dom_n is not None and for_n is not None and for_n > 0:
        for_plats = str(lifecycle.get("foreign_platforms") or "-")
        dom_plats = str(lifecycle.get("domestic_platforms") or "-")
        findings.append({
            "layer": "国内外渠道结构",
            "title": f"具备海内外双渠道布局：国内 {dom_n} 店 / 海外 {for_n} 店（海外占比约 {for_share}%）",
            "risk_level": "核心发现",
            "evidence": f"国内覆盖 {dom_plats}（商品 {lifecycle.get('domestic_product_count') or '-'} 件），海外覆盖 {for_plats}（商品 {lifecycle.get('foreign_product_count') or '-'} 件）。",
            "action": "结合目标海外市场商标确权、当地合规认证与物流履约网络，评估跨境收入抗单一区域政策波动的韧性。",
        })

    # 4. Self-operated vs associated-entity separation (evaluated on parent stores)
    self_cnt = 0
    other_owners: List[str] = []
    for s in stores:
        own = str(s.get("owner") or "").strip()
        onorm = _norm(own)
        eg = str(s.get("entity_group") or "母公司本级")
        if eg == "母公司本级" and onorm and subj_norm and (subj_norm in onorm or onorm in subj_norm):
            self_cnt += 1
        elif eg == "母公司本级" and own and own != "-":
            other_owners.append(own)

    if parent_stores:
        non_self = len(parent_stores) - self_cnt
        if non_self > 0:
            findings.append({
                "layer": "主体归属剥离",
                "title": "母公司关联网店中存在异名所属企业（需区分自营与经销）",
                "risk_level": "中关注" if non_self / len(parent_stores) >= 0.5 else "提示参考",
                "evidence": f"母公司本级 {len(parent_stores)} 家关联网店中，直属目标企业主体 {self_cnt} 家，其余 {non_self} 家登记在其他主体名下（示例：{'、'.join(list(dict.fromkeys(other_owners))[:3]) or '-'}）。",
                "action": "注意区分，不宜直接将非直属主体店铺销售额并入目标公司电商自营营收，应结合股权/授权关系剥离经销与代运营渠道。",
            })

    # 5. Platform concentration (actual store distribution)
    plat_actual = [p for p in (lifecycle.get("platform_actual_counts") or []) if isinstance(p, Mapping)]
    if len(plat_actual) >= 2:
        tot_p = sum(int(p.get("total") or 0) for p in plat_actual)
        if tot_p > 0:
            top_p = max(plat_actual, key=lambda x: int(x.get("total") or 0))
            share = int(top_p.get("total") or 0) / tot_p * 100.0
            if share >= 65.0:
                findings.append({
                    "layer": "渠道平台集中度",
                    "title": f"实采店铺向单一平台「{top_p.get('platform', '-')}」集中（占比约 {share:.1f}%）",
                    "risk_level": "提示参考",
                    "evidence": f"实采 {tot_p} 家店铺分布于 {len(plat_actual)} 个平台，其中「{top_p.get('platform', '-')}」占 {top_p.get('total', 0)} 家（在营 {top_p.get('active', 0)} 家、下线 {top_p.get('expired', 0)} 家）。",
                    "action": "关注主导平台佣金、流量分发与考核政策变化对转化成本的敏感性，适度均衡多平台布局。",
                })

    # 6. Extended indep site (only when extended_enabled and populated)
    if extended_enabled:
        indep = [x for x in (model.get("indep_sites") or []) if isinstance(x, Mapping)]
        if indep:
            findings.append({
                "layer": "跨境独立站",
                "title": "识别跨境/品牌独立站 DTC 触点",
                "risk_level": "提示参考",
                "evidence": f"扩展核查识别独立站记录 {len(indep)} 条，具备直面海外或私域消费者触达能力。",
                "action": "结合海外商标布局与目标市场合规要求核验独立站履约及数据安全体系。",
            })

    # 7. Affiliate ownership & trademark backing (ONLY when deep_probe_enabled)
    cross_rows: List[Dict[str, Any]] = []
    sub_ecs: List[Dict[str, Any]] = []
    if deep_probe_enabled and isinstance(cross_probe, Mapping) and cross_probe.get("probed"):
        affs = list(cross_probe.get("affiliate_names") or [])
        aff_norms = {_norm(a) for a in affs if _norm(a)}
        matched_aff = [o for o in set(other_owners) if any(_norm(o) in an or an in _norm(o) for an in aff_norms)]
        ext_third_party = [o for o in set(other_owners) if o not in matched_aff]
        inv_tot = int(cross_probe.get("invest_total") or cross_probe.get("invest_count") or 0)
        br_tot = int(cross_probe.get("branch_total") or cross_probe.get("branch_count") or 0)
        cross_rows.append({
            "核验维度": "异名店铺、参股企业及分支机构对照",
            "数据来源": "工商对外投资与分支机构登记",
            "核查结果": f"已核查对外投资企业 {inv_tot} 家、分支机构 {br_tot} 家（共识别关联主体 {len(affs)} 家）；母体异名店铺命中集团关联方 {len(matched_aff)} 家、外部或待核查主体 {len(ext_third_party)} 家",
            "关注级别": "中关注" if ext_third_party else "提示参考",
        })
        tm_cnt = int(cross_probe.get("tm_count") or 0)
        tm_val = int(cross_probe.get("tm_valid") or 0)
        tm_cls = int(cross_probe.get("tm_class_count") or 0)
        tm_yr = int(cross_probe.get("tm_this_year") or 0)
        cls_txt = f"，覆盖 {tm_cls}/45 国际分类" if tm_cls > 0 else ""
        yr_txt = f"，年内新增申请 {tm_yr} 件" if tm_yr > 0 else ""
        cross_rows.append({
            "核验维度": "线上旗舰店与商标品牌底座对齐",
            "数据来源": "国家商标公开登记概况",
            "核查结果": f"主体商标总量 {tm_cnt:,} 件（当前有效 {tm_val:,} 件{cls_txt}{yr_txt}），对照母公司关联网店 {len(parent_stores)} 家" + (f"、运营主体补采 {len(sub_stores)} 家" if sub_stores else ""),
            "关注级别": "中关注" if (stores and tm_val == 0) else "提示参考",
        })
        if matched_aff or ext_third_party:
            findings.append({
                "layer": "关联主体权属穿透",
                "title": "关联网店异名主体股权穿透核验",
                "risk_level": "中关注" if ext_third_party else "提示参考",
                "evidence": f"已核查对外投资企业与分支机构共 {len(affs)} 家，确认 {len(matched_aff)} 家为集团关联方运营主体，{len(ext_third_party)} 家属外部经销或未穿透主体。",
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
                "数据来源": "电商产品画像与店铺明细",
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
        "active_store_count": active_cnt,
        "expired_store_count": expired_cnt,
        "findings": findings,
        "cross_verifications": cross_rows,
        "subsidiary_ec_profiles": sub_ecs,
        "trademark_summary": {
            "tm_count": int(cross_probe.get("tm_count") or 0),
            "tm_valid": int(cross_probe.get("tm_valid") or 0),
            "tm_invalid": int(cross_probe.get("tm_invalid") or 0),
            "tm_this_year": int(cross_probe.get("tm_this_year") or 0),
            "tm_class_count": int(cross_probe.get("tm_class_count") or 0),
            "tm_missing_classes": list(cross_probe.get("tm_missing_classes") or []),
            "tm_status_stat": dict(cross_probe.get("tm_status_stat") or {}),
        } if (deep_probe_enabled and isinstance(cross_probe, Mapping) and cross_probe.get("tm_probed")) else {},
        "summary_kpis": [
            {"label": "母公司/运营主体店铺", "value": f"{len(parent_stores)}/{len(sub_stores)} 家", "hint": "母公司本级与核心运营主体独立分列"},
            {"label": "在营/已下线店铺", "value": f"{active_cnt}/{expired_cnt} 家", "hint": "按店铺存续状态精准区分在营与已下线店铺"},
            {"label": "店铺相关发现", "value": f"{len(findings)} 项", "hint": "店铺营业状态及经营主体" + ("，以及商标和子公司关联" if deep_probe_enabled else "")},
        ],
    }
