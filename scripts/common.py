#!/usr/bin/env python3
"""Shared helpers for the trademark-skill.

These helpers purposefully mirror the conventions of the reference
industry-chain-processing skill: standard-library only, JSON output with
ensure_ascii=False, secret redaction, and no third-party deps in this file.
"""
from __future__ import annotations

import copy
import functools
import json
import os
import pathlib
import sys
import urllib.parse
from contextvars import ContextVar
from typing import Any, Callable, Dict, Optional

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE_CONFIG = SKILL_DIR / "assets" / "config.example.json"

# Domain constants — change per skill when copying this template.
DOMAIN = "estore"
DOMAIN_UPPER = "ESTORE"
MCP_SERVER_DIR = "estore-mcp-server"
MCP_SERVER_NAME = "电商运营数据"
REPORT_BANNER = "网店大数据报告"
REPORT_TYPE = "estore_analysis"

SECRET_KEYWORDS = ("secret", "signature", "token", "api_key", "apikey", "password")


class ConfigError(RuntimeError):
    pass


class ApiError(RuntimeError):
    pass


class QualityGateError(RuntimeError):
    """Raised when quality gate check fails."""
    pass


def json_dumps(value: Any, *, pretty: bool = False) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
    )


def print_json(value: Any) -> None:
    print(json_dumps(value, pretty=True))


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def load_json_file(path: pathlib.Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"配置文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON：{path}: {exc}") from exc


def env(*names: str) -> Optional[str]:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def is_placeholder(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return True
    return (
        text.startswith("your_")
        or "your_" in text
        or "_for_" in text
        or "example.com" in text
        or "your token" in text
        or text in {"todo", "replace_me", "changeme", "xxx"}
    )


def redact_url(value: str) -> str:
    if not any(marker in value.lower() for marker in ("token=", "signature=", "secret_id=", "secret_key=")):
        return value
    try:
        parsed = urllib.parse.urlparse(value)
        query = []
        for key, item in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
            if key.lower() in {"token", "signature", "secret", "secret_id", "secret_key"}:
                query.append((key, "REDACTED"))
            else:
                query.append((key, item))
        return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query)))
    except Exception:
        return value


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(token in lowered for token in SECRET_KEYWORDS):
                out[key] = "***REDACTED***"
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return redact_url(value)
    return value


def resolve_config_path(config_path: Optional[str] = None, *, allow_example: bool = False) -> Optional[pathlib.Path]:
    candidates = [
        config_path,
        os.environ.get(f"{DOMAIN_UPPER}_CONFIG"),
        os.environ.get("HANDAAS_SKILLS_CONFIG"),
    ]
    for candidate in candidates:
        if candidate and pathlib.Path(candidate).expanduser().exists():
            return pathlib.Path(candidate).expanduser().resolve()
    if allow_example and EXAMPLE_CONFIG.exists():
        return EXAMPLE_CONFIG.resolve()
    return None


def load_config(config_path: Optional[str] = None, *, allow_example: bool = False) -> Dict[str, Any]:
    path = resolve_config_path(config_path, allow_example=allow_example)
    if path is None:
        return {}
    data = load_json_file(path)
    if not isinstance(data, dict):
        raise ConfigError("配置文件顶层必须是 JSON object")
    return data


_PAID_CALL_STATE: ContextVar[Optional[Dict[str, Any]]] = ContextVar("paid_call_state", default=None)


def paid_call_scope(function: Callable[..., Dict[str, Any]]) -> Callable[..., Dict[str, Any]]:
    """Reuse identical paid requests within one report, never across independent reports."""
    @functools.wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        if _PAID_CALL_STATE.get() is not None:
            return function(*args, **kwargs)
        state: Dict[str, Any] = {"responses": {}, "executed_requests": 0, "reused_requests": 0}
        token = _PAID_CALL_STATE.set(state)
        try:
            report = function(*args, **kwargs)
            report.setdefault("data_source", {})["call_usage"] = {
                "executed_requests": state["executed_requests"],
                "reused_requests": state["reused_requests"],
                "scope": "current_report_only",
            }
            pending_tools = sorted({
                tool for (tool, _), response in state["responses"].items()
                if isinstance(response, dict) and response.get("code") == "BILLING_UNKNOWN"
            })
            if pending_tools:
                report["data_source"]["billing_status"] = "unconfirmed"
                report["data_source"]["billing_unconfirmed_tools"] = pending_tools
            return report
        finally:
            _PAID_CALL_STATE.reset(token)
    return wrapped


def record_tool_attempt() -> None:
    """Include a tool dispatched through a separate asynchronous probe."""
    state = _PAID_CALL_STATE.get()
    if state is not None:
        state["executed_requests"] += 1


def billing_unconfirmed(value: Any, _depth: int = 0) -> Optional[Dict[str, str]]:
    """Keep only the known billing status from supported result envelopes."""
    if _depth > 6 or not isinstance(value, dict):
        return None
    if value.get("code") == "BILLING_UNKNOWN":
        return {
            "code": "BILLING_UNKNOWN",
            "_error": "本次查询计费状态待确认，未重发。",
            "billing_status": "unconfirmed",
        }
    for key in ("structuredContent", "structured_content", "result", "data", "_raw"):
        pending = billing_unconfirmed(value.get(key), _depth + 1)
        if pending:
            return pending
    content = value.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            raw = item.get("text")
            if isinstance(raw, str) and "BILLING_UNKNOWN" in raw and raw.lstrip().startswith("{"):
                try:
                    decoded = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                pending = billing_unconfirmed(decoded, _depth + 1)
                if pending:
                    return pending
    return None


def call_tool_once(call: Callable[[str, Dict[str, Any]], Any], tool: str, arguments: Dict[str, Any]) -> Any:
    """Do not repay for the same tool and parameters; isolate reused mutable results."""
    state = _PAID_CALL_STATE.get()
    if state is None:
        result = call(tool, arguments)
        return billing_unconfirmed(result) or result
    key = (tool, json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    if key in state["responses"]:
        state["reused_requests"] += 1
        return copy.deepcopy(state["responses"][key])
    state["executed_requests"] += 1
    try:
        result = call(tool, arguments)
    except Exception:
        state["responses"][key] = {"_error": "调用失败"}
        raise
    result = billing_unconfirmed(result) or result
    state["responses"][key] = copy.deepcopy(result)
    return result
