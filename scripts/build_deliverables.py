#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into mode-specific final deliverables.

Mode-specific final deliverable matrix (`DELIVERABLE_MATRIX`) for `estore-skill`:
  - `compare`                : Word (.docx) + data.json (ZERO .html / .xlsx / .md / .pdf)
  - `crossborder`            : Word (.docx) + Excel (.xlsx) + data.json (ZERO .html / .md / .pdf)
  - `enterprise` / `default` : Word (.docx) + Excel (.xlsx) + data.json (ZERO .html / .md / .pdf)

Chart HTML/SVG is rendered strictly in memory solely to rasterize high-DPI 2x Retina PNG figures
into the Word deliverable (`docx_images >= 2`) so ZERO `.html` files ever land in `output_dir`.
Stale retired files are purged on compile, and `--pdf` is accepted as a harmless no-op CLI flag.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional

from common import json_dumps, print_json
from deliver_estore_board import render_estore_board_html
from deliver_estore_scenarios import (
    build_crossborder_workbook,
    build_estore_docx,
    render_compare_cockpit_html,
    render_crossborder_cockpit_html,
)
from deliver_estore_workbook import build_estore_workbook
from estore_channel_model import build_estore_channel_model
from estore_scenarios import get_scenario_meta, resolve_scenario_mode
from v2_visual_kit import sanitize_scope_copy
from verify_gate import verify_directory


DELIVERABLE_MATRIX: Dict[str, Dict[str, bool]] = {
    "compare": {"emit_html": False, "emit_docx": True, "emit_xlsx": False, "emit_md": False, "emit_pdf": False},
    "crossborder": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "enterprise": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "default": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
}


def get_deliverable_spec(mode: str) -> Dict[str, bool]:
    key = str(mode or "enterprise").strip().lower()
    return dict(DELIVERABLE_MATRIX.get(key, DELIVERABLE_MATRIX["enterprise"]))


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_REPORT_COPY_FIELDS = ("title", "banner", "abstract", "summary", "executive_summary", "executive_highlights", "insights", "synthesized_conclusions", "data_insights", "verdict", "metrics", "caliber",)
_REPORT_COPY_MODELS = ("estore_channel", "estore_forensics", "estore_compare", "estore_crossborder",)
_REPORT_MODEL_COPY_FIELDS = ("title", "headline", "heading", "layer", "summary_line", "brief", "hint", "subject", "label", "tag", "interpretation", "body", "subtitle", "banner_note", "dimension", "feature", "evidence", "action", "scope_note", "limit", "methodology", "basis", "summary", "description", "核验维度", "核查结果",)
_PREVIOUS_REPORT_WORDING = {
    "异名店铺主体与持股子公司/分支穿透对照": "异名店铺、参股企业及分支机构对照",
    "集团运营主体电商画像与归属穿透核验": "集团相关店铺及运营主体核查",
    "子公司权属穿透与商标品牌对齐": "子公司、商标及品牌核查",
    "生命周期与渠道归属研判信号": "店铺经营状态与运营主体",
    "核心渠道与生命周期研判信号": "经营状态和运营主体核查",
    "外部/未穿透主体": "外部或待核查主体",
    "穿透对外投资": "已核查对外投资企业",
    "研判主题": "核查事项",
    "共穿透": "共核查",
    "电商渠道对标与品牌护城河 · 专项决策报告": "电商渠道及商标类别比较报告",
    "全 45 类覆盖代表高强度品牌防御护城河": "覆盖率为已覆盖类别数除以45",
    "品牌商标防御护城河与集团子公司架构对照": "商标类别与子公司比较",
    "全维电商实力与品牌护城河横向对照": "电商渠道与商标比较",
    "海内外电商平台矩阵与渠道差异对照": "海内外电商平台和渠道对比",
    "闭店率、商标类别覆盖与子公司体量": "闭店率、商标类别覆盖和子公司数量",
    "全维电商实力对比与核心可视化": "电商渠道指标对比",
    "六维竞争力雷达（相对得分）": "电商渠道六项相对指标",
    "商标 45 类全类防御度": "商标类别覆盖率",
    "重合主战场与差异化突破口": "共同经营的平台与各企业独有渠道",
    "全景矩阵 · 四维可视化": "电商渠道指标",
    "商标护城河与子公司架构": "商标与子公司",
    "商标护城河与架构": "商标类别与子公司",
    "商标全类护城河": "商标类别覆盖",
    "在营存续健康": "店铺在营率",
    "线上主力战场": "店铺数最多的线上平台",
    "商标护城河": "商标类别覆盖",
    "商标防御": "商标类别覆盖",
    "商业底座": "经营主体",
    "实体底座": "经营主体",
    "集团底座": "子公司",
}


def _scrub_user_copy(obj: Any, *, key: str = "", editorial: bool = False, model_copy: bool = False) -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url", "scenario_mode",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x, key=key, editorial=editorial, model_copy=model_copy) for x in obj]
    if isinstance(obj, str):
        if editorial or (model_copy and key in _REPORT_MODEL_COPY_FIELDS):
            for previous, current in _PREVIOUS_REPORT_WORDING.items():
                obj = obj.replace(previous, current)
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x, key=key, editorial=editorial, model_copy=model_copy) for x in obj]
    if isinstance(obj, dict):
        return {
            k: _scrub_user_copy(
                v,
                key=str(k),
                editorial=editorial or (not key and k in _REPORT_COPY_FIELDS),
                model_copy=model_copy or (key == "core_analysis" and k in (*_REPORT_COPY_MODELS, "sections")),
            )
            for k, v in obj.items()
        }
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def _cleanup_stale_outputs(out_dir: pathlib.Path, keep_paths: set[pathlib.Path]) -> None:
    resolved_keep = {p.resolve() for p in keep_paths}
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    for ext in ("*.html", "*.md", "*.xlsx", "*.docx", "*.pdf", "*.pptx"):
        for f in out_dir.glob(ext):
            if f.is_file() and f.resolve() not in resolved_keep:
                f.unlink()


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # Harmless CLI/API compatibility no-op under V3 (standalone .pdf retired)
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="estore-skill", domain_label="国内外电商与店铺分析")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_outputs(out_dir, set())

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, _scrub_user_copy(ai_insights))

    from report_evidence import enrich_report
    enrich_report(bundle, "estore")

    scen_mode = resolve_scenario_mode(bundle)
    spec = get_deliverable_spec(scen_mode)
    meta = get_scenario_meta(scen_mode)
    bundle.setdefault("data_source", {})["scenario_mode"] = scen_mode
    core = bundle.setdefault("core_analysis", {})
    core["scenario_mode"] = scen_mode

    if scen_mode not in ("compare", "crossborder") and "estore_channel" not in core:
        core["estore_channel"] = build_estore_channel_model(
            bundle, dry_run=bool((bundle.get("data_source") or {}).get("dry_run"))
        )

    if bundle.get("data_insights_source") != "ai_override":
        from data_insights_engine import build_data_insights as _build_di
        bundle["data_insights"] = _build_di(bundle)

    subj = bundle.get("subject") or {}
    safe_name = _safe_filename(
        str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "企业分析")
    )

    docx_path = out_dir / f"{meta['docx_prefix']}_{safe_name}.docx"
    xlsx_path = out_dir / f"{meta['xlsx_prefix']}_{safe_name}.xlsx"
    data_path = out_dir / "data.json"

    deliverables: List[Dict[str, str]] = []
    keep: set[pathlib.Path] = set()

    # Render chart HTML strictly in memory to rasterize crisp high-DPI PNG charts into Word (ZERO .html written to out_dir)
    if scen_mode == "compare":
        in_memory_html = render_compare_cockpit_html(bundle)
        build_estore_docx(bundle, docx_path, cockpit_html=in_memory_html)
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        keep.add(docx_path)
    elif scen_mode == "crossborder":
        in_memory_html = render_crossborder_cockpit_html(bundle)
        if spec["emit_xlsx"]:
            build_crossborder_workbook(bundle, xlsx_path)
            deliverables.append({"kind": "xlsx", "title": f"{meta['xlsx_prefix']}（Excel）", "path": str(xlsx_path)})
            keep.add(xlsx_path)
        build_estore_docx(bundle, docx_path, cockpit_html=in_memory_html)
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        keep.add(docx_path)
    else:  # enterprise / default
        in_memory_html = render_estore_board_html(bundle)
        if spec["emit_xlsx"]:
            build_estore_workbook(bundle, xlsx_path)
            deliverables.append({"kind": "xlsx", "title": f"{meta['xlsx_prefix']}（Excel）", "path": str(xlsx_path)})
            keep.add(xlsx_path)
        build_estore_docx(bundle, docx_path, cockpit_html=in_memory_html)
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        keep.add(docx_path)

    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow
    _apply_docx_flow(docx_path, bundle)

    # Final purge safeguard: ensure ZERO retired files remain on disk
    _cleanup_stale_outputs(out_dir, keep)

    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from workbook_metric_sheet import add_workbook_metrics
    add_workbook_metrics(deliverables, bundle, sanitize_scope_copy=sanitize_scope_copy)

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "scenario_mode": scen_mode,
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into mode-specific final deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
