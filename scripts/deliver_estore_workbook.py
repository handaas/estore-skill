#!/usr/bin/env python3
"""Generate 4-Sheet E-Store Matrix & Cross-Platform Operations Workbook (.xlsx) for estore-skill."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from estore_channel_model import build_estore_channel_model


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


def _banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, title).font = _TITLE_FONT
    ws.cell(2, 1, subtitle).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    return 4


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, center_cols: set[int] | None = None, empty_msg: str = "当前未返回对应维度记录。") -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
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
            cell = ws.cell(cur, c_i, val if val not in (None, "") else "-")
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            horiz = "center" if c_i in center_cols else ("right" if isinstance(val, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(110, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def build_estore_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write E-Store Operations, Platform Distribution & Forensics Workbook (.xlsx)."""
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
    wb = openpyxl.Workbook()

    # Sheet 1: 网店矩阵总览
    ws1 = wb.active
    ws1.title = "网店矩阵总览"
    hyg_txt = f" | 数据清洗：{hygiene.get('summary_text')}" if hygiene.get("summary_text") else ""
    r = _banner(ws1, 3, f"{model['subject_name']} · 关联网店运营概况总览", f"生成时间：{model['generated_at']} | 样本销售额仅代表当前返回店铺，严禁外推全网 GMV{hyg_txt}")
    ws1.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    c_warn = ws1.cell(r, 1, "⚠️ 口径警告：关联网店不等于查询主体 100% 自营店铺；样本销售额不作为公司财报营收依据。")
    c_warn.fill = _AMBER_FILL
    c_warn.font = _WARN_FONT
    ws1.row_dimensions[r].height = 24
    r += 2
    ws1.cell(r, 1, "核心运营指标").font = _SEC_FONT
    r = _table(
        ws1,
        r + 1,
        ["指标名称", "展示值", "口径边界说明"],
        [[k["label"], k["value"], k["hint"]] for k in model["kpis"]],
        [24, 22, 56],
        wrap_cols={3},
    )
    sub_agg = model.get("subsidiary_aggregation") if isinstance(model.get("subsidiary_aggregation"), Mapping) else {}
    if sub_agg.get("triggered"):
        ws1.cell(r, 1, "集团母公司与核心运营主体网店分布对照（独立口径）").font = _SEC_FONT
        sub_overview_rows = [
            ["母公司本级", sub_agg.get("parent_entity") or model["subject_name"], f"采得明细 {sub_agg.get('parent_store_count', 0)} 家（独立口径）"]
        ] + [
            [
                str(x.get("entity") or "-"),
                f"标称 {x.get('profile_shop_count', '-')} 店 / {x.get('profile_item_count', '-')} 商品",
                f"采得明细 {x.get('fetched_store_count', 0)} 家；评分 {x.get('avg_rate', '-')}；最早开店 {x.get('earliest_open', '-')}；{x.get('relation', '-')}",
            ]
            for x in (sub_agg.get("subsidiaries") or [])
            if isinstance(x, Mapping)
        ]
        r = _table(ws1, r + 1, ["所属主体", "主体网店/商品概况", "补充采集明细与口径说明"], sub_overview_rows, [26, 26, 54], wrap_cols={1, 3})
    ws1.cell(r, 1, "网店概况与电商产品画像").font = _SEC_FONT
    kv_rows = (
        [["网店概况", kv["label"], kv["value"]] for kv in model["profile_overview"]]
        + [["产品画像", kv["label"], kv["value"]] for kv in model["product_overview"]]
    )
    _table(ws1, r + 1, ["来源模块", "字段名", "返回值"], kv_rows, [16, 26, 62], wrap_cols={3})
    ws1.freeze_panes = "A8"

    # Sheet 2: 平台分布与评分
    ws2 = wb.create_sheet("平台分布与评分")
    r2 = _banner(ws2, 3, f"{model['subject_name']} · 电商平台覆盖广度与洞察", "平台计数反映覆盖广度，不等同自营店数量")
    ws2.cell(r2, 1, "平台覆盖矩阵").font = _SEC_FONT
    r2 = _table(
        ws2,
        r2 + 1,
        ["电商平台", "分布值(展示)", "数值参考"],
        [[p["platform"], p["count_display"], p["count"]] for p in model["platforms"]],
        [28, 18, 16],
        center_cols={2},
        empty_msg="未返回电商平台分布信息。",
    )
    ws2.cell(r2, 1, "结构化电商运营洞察").font = _SEC_FONT
    _table(
        ws2,
        r2 + 1,
        ["洞察主题", "事实依据", "解读建议"],
        [[i.get("feature", "-"), i.get("evidence", "-"), i.get("interpretation", "-")] for i in model["insights"]],
        [22, 42, 48],
        wrap_cols={2, 3},
    )
    ws2.freeze_panes = "A5"

    # Sheet 3: 关联网店明细
    ws3 = wb.create_sheet("关联网店明细")
    p_cnt = int(model.get("parent_store_count") or 0)
    s_cnt = int(model.get("subsidiary_store_count") or 0)
    s3_sub = (
        f"母公司本级 {p_cnt} 家 + 核心运营主体补充 {s_cnt} 家（共列示 {len(model['stores'])} 家，按「所属主体」分列，不作未去重并表累加）"
        if sub_agg.get("triggered")
        else f"展示 {len(model['stores'])} 家关联网店样本（标注所属主体与关联性质）"
    )
    r3 = _banner(ws3, 10, f"{model['subject_name']} · 关联网店当前响应明细", s3_sub)
    _table(
        ws3,
        r3,
        ["所属主体", "店铺名称", "所属企业", "关联性质说明", "开店时间", "状态", "销售额样本", "销量样本", "粉丝数", "综合评分"],
        [
            [
                s.get("entity_group", "母公司本级"), s["shop_name"], s["owner"], s["relation_note"], s["open_time"],
                s["status"], s["sales_amount_display"], s["sales_qty_display"],
                s["fans_display"], s["score"],
            ]
            for s in model["stores"]
        ],
        [24, 26, 24, 28, 14, 10, 16, 14, 14, 12],
        wrap_cols={1, 2, 3, 4},
        center_cols={5, 6, 10},
        empty_msg="当前未返回关联网店明细。",
    )
    ws3.freeze_panes = "A5"

    # Sheet 4: 累计销量与独立站核验（仅在 extended_enabled=True 时生成，关闭 --basic-only 彻底隐藏整个 Sheet）
    if ext_on:
        ws4 = wb.create_sheet("累计销量与独立站")
        r4 = _banner(ws4, 5, f"{model['subject_name']} · 累计销量跨度与跨境独立站详情", "扩展接口记录（仅呈现本次返回结果）")
        ws4.cell(r4, 1, "累计销量扩展统计（默认 12 个月窗口）").font = _SEC_FONT
        r4 = _table(
            ws4,
            r4 + 1,
            ["统计周期/维度", "累计销售额样本", "累计销量样本", "关联店铺数", "口径备注"],
            [[c["period_or_platform"], c["sale_amount"], c["sale_qty"], c["shop_count"], c["note"]] for c in model["cumulative_sales"]],
            [22, 18, 18, 14, 42],
            wrap_cols={5},
            empty_msg="当前主体本次未返回累计销量记录。",
        )
        ws4.cell(r4, 1, "跨境/独立站网店明细").font = _SEC_FONT
        _table(
            ws4,
            r4 + 1,
            ["站点名称", "站点 URL / 域名", "平台/建站形态", "目标市场", "主体关联提示"],
            [[s["site_name"], s["url"], s["platform_tech"], s["country"], s["owner"]] for s in model["indep_sites"]],
            [26, 36, 18, 14, 28],
            wrap_cols={2, 5},
            empty_msg="当前主体本次未识别独立站记录。",
        )
        ws4.freeze_panes = "A5"

    # Sheet 5: 网店归属剥离与跨源核验（L4 仅在 deep_probe_enabled=True 时呈现）
    findings = [f for f in (forensics.get("findings") or []) if isinstance(f, Mapping)]
    cross_rows = [c for c in (forensics.get("cross_verifications") or []) if isinstance(c, Mapping)] if deep_on else []
    if findings or cross_rows:
        ws5 = wb.create_sheet("归属剥离与多维核验" if deep_on else "网店归属深度研判")
        r5 = _banner(ws5, 5, f"{model['subject_name']} · 自营/异名主体剥离与渠道穿透", "区分直属主体自营与异名关联店铺" + ("，并联动工商子公司与商标核验" if deep_on else ""))
        ws5.cell(r5, 1, "核心渠道与权属研判信号").font = _SEC_FONT
        r5 = _table(
            ws5, r5 + 1,
            ["层级", "研判主题", "关注级别", "客观事实依据", "排查与运营建议"],
            [[f.get("layer"), f.get("title"), f.get("risk_level"), f.get("evidence"), f.get("action")] for f in findings],
            [16, 26, 12, 46, 44],
            wrap_cols={2, 4, 5}, center_cols={1, 3},
        )
        if deep_on and cross_rows:
            ws5.cell(r5, 1, "子公司权属穿透与商标品牌对齐").font = _SEC_FONT
            _table(
                ws5, r5 + 1,
                ["核验维度", "数据来源", "核查结果", "关注级别"],
                [[c.get("核验维度"), c.get("来源MCP"), c.get("核查结果"), c.get("关注级别")] for c in cross_rows],
                [28, 28, 52, 14],
                wrap_cols={1, 3}, center_cols={4},
            )
        ws5.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
