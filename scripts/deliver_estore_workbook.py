#!/usr/bin/env python3
"""Generate Multi-Sheet E-Store Matrix, Lifecycle Audit & Verification Workbook (.xlsx) for estore-skill."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from estore_channel_model import build_estore_channel_model
from v2_visual_kit import DOMAIN_GLOSSARY, _extract_caliber, _extract_hygiene_summary, sanitize_scope_copy

_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")
_AMBER_FILL = PatternFill("solid", fgColor="FFFEF3C7")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")
_WARN_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF92400E")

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


def _banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, _xl_clean(title)).font = _TITLE_FONT
    ws.cell(2, 1, _xl_clean(subtitle)).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    return 4


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, center_cols: set[int] | None = None, empty_msg: str = "当前未返回对应维度记录。") -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = max(ws.column_dimensions[get_column_letter(idx)].width or 0, w)
        c = ws.cell(start_row, idx, h)
        c.fill = _NAVY_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    if not rows:
        ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=len(headers))
        c = ws.cell(start_row + 1, 1, empty_msg)
        c.fill = _ZEBRA_FILL
        c.font = _MUTED_FONT
        for idx in range(1, len(headers) + 1):
            ws.cell(start_row + 1, idx).border = _BORDER
        ws.row_dimensions[start_row + 1].height = 24
        return start_row + 3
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
        ws.row_dimensions[cur].height = max(22, min(110, max_ln * 15 + 8))
        cur += 1
    return cur + 1


_PROFILE_LABELS = {
    "产品画像店铺数": "商品概况所列店铺数",
    "产品画像店铺平均评分": "商品概况所列店铺平均评分",
}


def _finding_row(finding: Mapping[str, Any]) -> list[Any]:
    layer = finding.get("layer")
    title = str(finding.get("title") or "-")
    evidence = str(finding.get("evidence") or "-")
    action = finding.get("action")
    if layer == "集团主体口径拆解":
        layer = "母公司及运营子公司"
        title = title.replace("已补充采集", "另列").replace("家网店明细", "家网店")
        evidence = evidence.removeprefix("已开启核心运营子公司网店补充采集；运营主体明细：")
        evidence = evidence.replace("标称 ", "公开概况列有 ").replace("本次采得 ", "本表列有 ")
        action = "按所属企业查看网店明细。计算集团合计时需核实纳入范围和重复店铺。"
    elif layer == "店铺生命周期审计":
        layer = "店铺经营状态"
        title = title.replace("闭店率", "样本下线占比").replace("检出在营", "样本在营")
        evidence = evidence.replace("；主力旗舰矩阵存续稳定性良好", "")
        action = "可按开店时间和经营状态核对各平台当前运营的店铺。"
    elif layer == "渠道平台集中度":
        title = title.replace("实采店铺向单一平台", "样本中平台").replace("集中（占比约", "店铺数最多（约")
        evidence = evidence.replace("实采 ", "样本 ")
        action = "如需比较各平台的经营表现，可另行核实平台销售额和经营费用。"
    elif layer == "主体归属剥离":
        layer = "店铺登记主体"
        action = "据工商登记及品牌授权核实店铺归属。自营营收以企业财报披露为准。"
    level = finding.get("risk_level")
    level = {"核心发现": "主要情况", "提示参考": "供参考", "中关注": "待复核"}.get(level, level)
    return [layer, title, level, evidence, action]


def _insight_row(insight: Mapping[str, Any]) -> list[Any]:
    return [
        insight.get("feature", "-"),
        str(insight.get("evidence") or "-")
        .replace("上游平台清单", "公开平台名录")
        .replace("产品画像返回店铺平均评分", "商品概况所列店铺平均评分"),
        str(insight.get("interpretation") or "-")
        .replace(
            "网店数量为上游画像字段，仅表示该产品覆盖的网店记录数；不代表实际经营门店、全渠道规模或销量。",
            "网店数按商品概况中列出的记录统计。实际在营门店数以店铺明细为准。",
        )
        .replace(
            "该清单只表示上游出现过的平台，不代表各平台店铺数、销量份额或集中度；未计算 CR2/CR3。",
            "名录列出平台名称。店铺数、销量份额或集中度需要分平台统计。",
        )
        .replace("状态仅描述本次返回记录；", "经营状态按样本店铺记录列示。")
        .replace("网店画像总数", "概况所列网店数为")
        .replace("，不能据此推算全量在营/停业比例。", "。全部店铺的经营状态需按完整名录另行统计。")
        .replace(
            "评分为上游平台展示值，满分制与统计口径未说明；不证明商品质量、复购率或转化率。",
            "评分为平台展示值，公开资料未说明满分及计算方法。",
        ),
        "公开数据",
    ]


def build_estore_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write E-Store Operations, Lifecycle Audit, Platform Matrix & Forensics Workbook (.xlsx)."""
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
    wb = openpyxl.Workbook()

    # Sheet 1: 关联网店概况
    ws1 = wb.active
    ws1.title = "关联网店概况"
    r = _banner(ws1, 3, f"{model['subject_name']} · 关联网店概况", f"生成时间：{model['generated_at']} | 销售额按表内样本店铺统计")
    ws1.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    c_warn = ws1.cell(r, 1, "本表包含关联主体运营的店铺。销售额来自店铺样本，公司营业收入以财报为准。")
    c_warn.fill = _AMBER_FILL
    c_warn.font = _WARN_FONT
    ws1.row_dimensions[r].height = 24
    r += 2
    ws1.cell(r, 1, "网店主要指标").font = _SEC_FONT
    r = _table(
        ws1,
        r + 1,
        ["指标名称", "数值", "统计说明"],
        [
            [
                _PROFILE_LABELS.get(k["label"], k["label"]),
                k["value"], k["hint"],
            ]
            for k in model["kpis"]
        ],
        [24, 22, 58],
        wrap_cols={3},
    )
    sub_agg = model.get("subsidiary_aggregation") if isinstance(model.get("subsidiary_aggregation"), Mapping) else {}
    if sub_agg.get("triggered"):
        ws1.cell(r, 1, "母公司与运营子公司的网店数").font = _SEC_FONT
        sub_overview_rows = [
            ["母公司本级", sub_agg.get("parent_entity") or model["subject_name"], f"有明细的网店 {sub_agg.get('parent_store_count', 0)} 家"]
        ] + [
            [
                str(x.get("entity") or "-"),
                f"公开登记 {x.get('profile_shop_count', '-')} 店 / {x.get('profile_item_count', '-')} 商品",
                f"有明细的网店 {x.get('fetched_store_count', 0)} 家；评分 {x.get('avg_rate', '-')}；最早开店 {x.get('earliest_open', '-')}；{x.get('relation', '-')}",
            ]
            for x in (sub_agg.get("subsidiaries") or [])
            if isinstance(x, Mapping)
        ]
        r = _table(ws1, r + 1, ["所属主体", "主体网店/商品概况", "网店明细统计"], sub_overview_rows, [26, 26, 56], wrap_cols={1, 3})
    ws1.cell(r, 1, "网店与商品概况").font = _SEC_FONT
    kv_rows = (
        [["网店概况", _PROFILE_LABELS.get(kv["label"], kv["label"]), kv["value"]] for kv in model["profile_overview"]]
        + [["商品概况", _PROFILE_LABELS.get(kv["label"], kv["label"]), kv["value"]] for kv in model["product_overview"]]
    )
    _table(ws1, r + 1, ["类别", "项目", "数值"], kv_rows, [16, 26, 62], wrap_cols={3})
    ws1.freeze_panes = "A8"

    # Sheet 2: 店铺状态与平台分布
    ws2 = wb.create_sheet("店铺状态与平台分布")
    r2 = _banner(ws2, 4, f"{model['subject_name']} · 店铺状态与平台分布", "按平台和开店年份统计在营、已下线店铺")
    ws2.cell(r2, 1, "各平台店铺数量").font = _SEC_FONT
    plat_actual = list(model.get("platform_actual_counts") or lifecycle.get("platform_actual_counts") or [])
    r2 = _table(
        ws2,
        r2 + 1,
        ["电商平台", "在营店铺数", "已下线店铺数", "样本店铺数"],
        [[p["platform"], p["active"], p["expired"], p["total"]] for p in plat_actual]
        or [[p["platform"], p["count_display"], "-", p["count"]] for p in model["platforms"]],
        [24, 16, 16, 16],
        center_cols={2, 3, 4},
        empty_msg="未返回电商平台分布信息。",
    )
    cohorts = list(lifecycle.get("open_year_cohorts") or [])
    if cohorts:
        ws2.cell(r2, 1, "各开店年份的店铺数量").font = _SEC_FONT
        r2 = _table(
            ws2,
            r2 + 1,
            ["开店年份", "在营店铺数", "已下线店铺数", "年度合计"],
            [[f"{c['year']}年", c["active"], c["expired"], c["total"]] for c in cohorts],
            [18, 16, 16, 16],
            center_cols={1, 2, 3, 4},
        )
    ws2.cell(r2, 1, "店铺经营情况").font = _SEC_FONT
    _table(
        ws2,
        r2 + 1,
        ["事项", "依据", "说明", "资料来源"],
        [_insight_row(i) for i in model["insights"]],
        [22, 42, 48, 16],
        wrap_cols={2, 3},
    )
    ws2.freeze_panes = "A5"

    # Sheet 3: 关联网店明细
    ws3 = wb.create_sheet("关联网店明细")
    p_cnt = int(model.get("parent_store_count") or 0)
    s_cnt = int(model.get("subsidiary_store_count") or 0)
    s3_sub = (
        f"母公司本级 {p_cnt} 家 + 核心运营主体补充 {s_cnt} 家（共列示 {len(model['stores'])} 家，在营 {lifecycle.get('active_count', 0)} / 已下线 {lifecycle.get('expired_count', 0)}，按「所属主体」分列）"
        if sub_agg.get("triggered")
        else f"展示 {len(model['stores'])} 家关联网店样本（在营 {lifecycle.get('active_count', 0)} / 已下线 {lifecycle.get('expired_count', 0)}）"
    )
    r3 = _banner(ws3, 12, f"{model['subject_name']} · 关联网店明细与经营状态", s3_sub)
    _table(
        ws3,
        r3,
        ["所属主体", "店铺名称", "平台", "所属企业", "开店时间", "开店年限", "存续状态", "在售SKU", "粉丝数", "好评率", "综合评分", "销售额样本"],
        [
            [
                s.get("entity_group", "母公司本级"), s["shop_name"], s.get("platform", "-"), s["owner"],
                s["open_time"], s.get("tenure_display", "-"), s["status"], s.get("sku_count", "-"),
                s["fans_display"], s.get("favorable_rate", "-"), s["score"], s["sales_amount_display"],
            ]
            for s in model["stores"]
        ],
        [22, 26, 14, 24, 13, 11, 10, 11, 13, 12, 10, 16],
        wrap_cols={1, 2, 4},
        center_cols={3, 5, 6, 7, 11},
        empty_msg="当前未返回关联网店明细。",
    )
    ws3.freeze_panes = "A5"

    # Optional Sheet 4: 累计销量与独立站 — ONLY emit if real data exists (ZERO empty shells!)
    if model.get("cumulative_sales") or model.get("indep_sites"):
        ws4 = wb.create_sheet("累计销量与独立站")
        r4 = _banner(ws4, 5, f"{model['subject_name']} · 累计销量与跨境独立站明细", "数据范围以所列站点及统计周期为准")
        if model.get("cumulative_sales"):
            ws4.cell(r4, 1, "累计销量").font = _SEC_FONT
            r4 = _table(
                ws4, r4 + 1,
                ["统计周期/维度", "累计销售额样本", "累计销量样本", "关联店铺数", "口径备注"],
                [[c["period_or_platform"], c["sale_amount"], c["sale_qty"], c["shop_count"], c["note"]] for c in model["cumulative_sales"]],
                [22, 18, 18, 14, 42], wrap_cols={5},
            )
        if model.get("indep_sites"):
            ws4.cell(r4, 1, "跨境/独立站网店明细").font = _SEC_FONT
            _table(
                ws4, r4 + 1,
                ["站点名称", "站点 URL / 域名", "平台/建站形态", "目标市场", "主体关联提示"],
                [[s["site_name"], s["url"], s["platform_tech"], s["country"], s["owner"]] for s in model["indep_sites"]],
                [26, 36, 18, 14, 28], wrap_cols={2, 5},
            )
        ws4.freeze_panes = "A5"

    # Sheet 4/5: 店铺与经营主体核查
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    if findings or cross_rows:
        ws5 = wb.create_sheet("店铺与经营主体核查" if deep_on else "网店归属核查")
        r5 = _banner(ws5, 5, f"{model['subject_name']} · 经营主体与店铺状态核查", "按母公司和其他运营主体分列店铺" + ("，另列子公司和商标登记记录" if deep_on else ""))
        if findings:
            ws5.cell(r5, 1, "经营状态和运营主体核查").font = _SEC_FONT
            r5 = _table(
                ws5, r5 + 1,
                ["类别", "核查事项", "关注事项", "公开记录", "说明"],
                [_finding_row(f) for f in findings],
                [18, 28, 12, 46, 44],
                wrap_cols={2, 4, 5}, center_cols={1, 3},
            )
        if deep_on and cross_rows:
            ws5.cell(r5, 1, "子公司、商标及品牌核查").font = _SEC_FONT
            _table(
                ws5, r5 + 1,
                ["核验维度", "数据来源", "核查结果", "关注级别"],
                [
                    [
                        {
                            "线上旗舰店与商标品牌底座对齐": "旗舰店与商标登记",
                            "控股/同品牌运营主体电商补采（独立口径）": "关联企业的网店及商品",
                        }.get(c.get("核验维度"), c.get("核验维度")),
                        "网店与商品明细" if c.get("数据来源") == "电商产品画像与店铺明细" else c.get("数据来源") or c.get("来源MCP") or "公开工商与商标数据",
                        str(c.get("核查结果") or "-").replace("母体异名店铺命中集团关联方", "母公司关联网店中登记在集团其他企业名下的店铺有"),
                        {"提示参考": "供参考", "中关注": "待复核"}.get(c.get("关注级别"), c.get("关注级别")),
                    ]
                    for c in cross_rows
                ],
                [28, 28, 56, 14],
                wrap_cols={1, 3}, center_cols={4},
            )
        ws5.freeze_panes = "A5"

    # Final Sheet: 统计说明与术语
    ws_cal = wb.create_sheet("统计说明与术语")
    cf = _extract_caliber(payload)
    _ = _extract_hygiene_summary(payload)
    rc = _banner(ws_cal, 3, f"{model['subject_name']} · 统计说明与术语", "数据范围、资料来源及术语")
    ws_cal.cell(rc, 1, "一、口径与边界").font = _SEC_FONT
    rc = _table(
        ws_cal, rc + 1,
        ["口径项", "详细说明", "核验备注"],
        [
            ["数据范围", str(cf.get("data_scope") or "-").replace("电商产品画像", "商品概况"), "本次查询的记录"],
            ["参考依据", cf.get("reference_basis", "-"), "公开登记渠道"],
            ["需要注意的点", cf.get("attention_text", "-"), "边界说明"],
        ],
        [20, 66, 22], wrap_cols={2, 3},
    )
    ws_cal.cell(rc, 1, "二、指标口径与专业术语注释").font = _SEC_FONT
    _table(
        ws_cal, rc + 1,
        ["专业术语 / 指标", "定义与解读说明", "适用范围"],
        [[t, d, "通用口径"] for t, d in DOMAIN_GLOSSARY],
        [26, 62, 18], wrap_cols={2},
    )
    ws_cal.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
