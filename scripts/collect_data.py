#!/usr/bin/env python3
"""V2 Step 1 — Collect, clean & model domain data into clean data.json.

Unified V2 CLI entrypoint for `estore-skill` (works from any host workspace CWD).
Supports three scenarios on the single-MCP closed loop:
  1. Default (`--enterprise <name>`)                — Single-enterprise & group subsidiary matrix + lifecycle audit
  2. Competitor compare (`--compare "A,B[,C]"`)     — Multi-enterprise domestic/overseas benchmarking & trademark moat
  3. Cross-border audit (`--enterprise <name> --mode crossborder`) — Global cross-border channel & 45-class brand protection audit

Optionally invokes `build_deliverables.py` when `--build` is passed.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from typing import List


def _split_enterprises(raw: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,，;；]+", str(raw or "")) if x.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 1: Collect, clean & model e-store data into data.json (supports enterprise, compare, and crossborder modes).",
        add_help=True,
    )
    parser.add_argument("--enterprise", help="企业全称或关键词（单企模式或 crossborder 模式必填）")
    parser.add_argument("--compare", help="多企业横向对标清单（英文或中文逗号分隔，如：企业A,企业B）")
    parser.add_argument("--mode", choices=["enterprise", "compare", "crossborder"], default="enterprise", help="分析场景模式")
    parser.add_argument("--keyword-type", default="name", help="主体类型：name/nameId/regNumber/socialCreditCode")
    parser.add_argument("--dry-run", action="store_true", help="离线样例快速验证（不调用外部接口）")
    parser.add_argument("--output", help="Output data.json path")
    parser.add_argument("--output-dir", help="Output directory (writes data.json inside)")
    parser.add_argument("--build", action="store_true", help="Compile the V3 deliverables for this mode immediately after collection")
    parser.add_argument("--pdf", action="store_true", help="Compatibility flag. V3 deliverables exclude standalone PDF.")
    args, passthrough = parser.parse_known_args()

    script_dir = pathlib.Path(__file__).resolve().parent
    sys.path.insert(0, str(script_dir))

    out_path = None
    if args.output:
        out_path = pathlib.Path(args.output).expanduser().resolve()
    elif args.output_dir:
        out_path = pathlib.Path(args.output_dir).expanduser().resolve() / "data.json"

    mode = "compare" if args.compare else args.mode

    if mode in ("compare", "crossborder"):
        from estore_scenarios import build_estore_compare_payload, build_estore_crossborder_payload
        import mcp_client

        try:
            if mode == "compare":
                raw_list = args.compare or args.enterprise or ""
                ents = _split_enterprises(raw_list)
                if len(ents) < 2:
                    parser.error("--compare 模式至少需要提供 2 家企业（逗号分隔）")
                data = build_estore_compare_payload(ents, keyword_type=args.keyword_type, dry_run=args.dry_run)
            else:
                ent = (args.enterprise or "").strip()
                if not ent:
                    parser.error("--mode crossborder 需要提供 --enterprise")
                data = build_estore_crossborder_payload(ent, keyword_type=args.keyword_type, dry_run=args.dry_run)
        finally:
            try:
                mcp_client.close_sessions()
            except Exception:
                pass

        from report_evidence import enrich_report
        enrich_report(data, "estore")
        if out_path is None:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        if not args.enterprise:
            parser.error("标准单企业模式需要提供 --enterprise（或使用 --compare 进行多企对标）")
        collector = script_dir / "compose_report.py"
        cmd: List[str] = [
            sys.executable,
            str(collector),
            "--enterprise",
            args.enterprise,
            "--keyword-type",
            args.keyword_type,
            *passthrough,
        ]
        if args.dry_run:
            cmd.append("--dry-run")
        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            cmd.extend(["--output", str(out_path)])
        if "--no-deliverables" not in passthrough:
            cmd.append("--no-deliverables")

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or proc.stdout)
            sys.exit(proc.returncode)

        if out_path is None:
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                data = None
            if not isinstance(data, dict) or not isinstance(data.get("data_source"), dict):
                sys.stdout.write(proc.stdout)
                return
        else:
            data = json.loads(out_path.read_text(encoding="utf-8"))
        data["schema_version"] = "v2"
        if isinstance(data.get("data_source"), dict):
            data["data_source"].pop("semantic_review", None)
            data["data_source"].setdefault("scenario_mode", "enterprise")
        from report_evidence import enrich_report
        enrich_report(data, "estore")
        if out_path is None:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sys.path.insert(0, str(script_dir)) if str(script_dir) not in sys.path else None

    from no_data_guard import abort_if_no_data as _abort_if_no_data

    _abort_if_no_data(data, domain_slug="estore-skill", domain_label="国内外电商与店铺分析", is_dry_run=(bool(getattr(args, 'dry_run', False)) or '--dry-run' in passthrough), cleanup_paths=[out_path] if out_path is not None else ())

    result = {
        "ok": True,
        "scenario_mode": mode,
        "data_json": str(out_path),
        "subject": (data.get("subject") or {}).get("enterprise") or (data.get("subject") or {}).get("matchKeyword"),
        "quality_report": (data.get("data_source") or {}).get("quality_report"),
    }
    if args.build:
        from build_deliverables import compile_deliverables

        built = compile_deliverables(data, out_path.parent, emit_pdf=args.pdf)
        result["deliverables"] = built["deliverables"]
        result["verify_gate"] = built["verify_gate"]
        if not built["ok"]:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
