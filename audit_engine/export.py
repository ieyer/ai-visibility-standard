"""Render an audit result as JSON, CSV or Markdown (stdlib only)."""

from __future__ import annotations

import csv
import io
import json

FORMATS = ("json", "csv", "markdown")
_CSV_FIELDS = (
    "domain", "fetched_at", "total_score", "category", "category_score",
    "check_id", "label_zh", "label_en", "status", "detail", "detail_en",
    "is_top_issue", "top_issue_rank",
)
_STATUS_ICON = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "info": "INFO"}


def normalize_format(fmt: str) -> str:
    value = (fmt or "").strip().lower()
    if value == "md":
        value = "markdown"
    if value not in FORMATS:
        raise ValueError(f"unsupported format: {fmt!r} (choose from {', '.join(FORMATS)})")
    return value


def _check_lang(lang: str) -> str:
    if lang not in ("zh", "en"):
        raise ValueError(f"unsupported lang: {lang!r} (choose zh or en)")
    return lang


def _csv_safe(value):
    """Neutralise spreadsheet formula injection in site-derived text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _md_escape(value) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r\n", "<br>")
        .replace("\n", "<br>")
        .replace("\r", "<br>")
    )


def render_audit(result: dict, format: str = "json", lang: str = "zh") -> str:
    fmt = normalize_format(format)
    _check_lang(lang)
    if fmt == "json":
        return json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if fmt == "csv":
        return _audit_csv(result)
    return _audit_markdown(result, lang)


def _audit_csv(result: dict) -> str:
    top_rank = {
        (issue.get("category"), issue.get("id")): rank
        for rank, issue in enumerate(result.get("top_issues") or [], start=1)
    }
    base = {
        "domain": result.get("domain", ""),
        "fetched_at": result.get("fetched_at", ""),
        "total_score": "" if result.get("total_score") is None else result["total_score"],
    }
    rows = []
    for category, cat in (result.get("categories") or {}).items():
        for check in cat.get("checks") or []:
            rank = top_rank.get((category, check.get("id")))
            rows.append({
                **base,
                "category": category,
                "category_score": cat.get("score", ""),
                "check_id": check.get("id", ""),
                "label_zh": check.get("label_zh", ""),
                "label_en": check.get("label_en", ""),
                "status": check.get("status", ""),
                "detail": check.get("detail", ""),
                "detail_en": check.get("detail_en", ""),
                "is_top_issue": 1 if rank else 0,
                "top_issue_rank": rank or "",
            })
    if not rows:  # unreachable site: keep the header, emit one error row
        rows.append({
            **base, "category": "", "category_score": "", "check_id": "",
            "label_zh": "", "label_en": "", "status": "error",
            "detail": result.get("error", ""),
            "detail_en": result.get("error_en", ""),
            "is_top_issue": 0, "top_issue_rank": "",
        })
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=_CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _csv_safe(value) for key, value in row.items()})
    return buffer.getvalue()


def _audit_markdown(result: dict, lang: str) -> str:
    en = lang == "en"
    domain = result.get("domain", "")
    lines = [f"# AI Visibility Audit — {_md_escape(domain)}", ""]
    lines.append(f"- {'Fetched at' if en else '抓取时间'}: {result.get('fetched_at', '')}")
    if result.get("total_score") is None:
        error = result.get("error_en") if en else result.get("error")
        lines += [f"- {'Result' if en else '结果'}: {_md_escape(error or '')}", ""]
        return "\n".join(lines)
    lines += [f"- {'Total score' if en else '总分'}: **{result['total_score']} / 100**", ""]

    categories = result.get("categories") or {}
    lines += [f"## {'Summary' if en else '类目汇总'}", "",
              f"| {'Category' if en else '类目'} | {'Score' if en else '分数'} | PASS | WARN | FAIL | INFO |",
              "|---|---:|---:|---:|---:|---:|"]
    for cat in categories.values():
        counts = {status: 0 for status in _STATUS_ICON}
        for check in cat.get("checks") or []:
            if check.get("status") in counts:
                counts[check["status"]] += 1
        label = cat.get("label_en") if en else cat.get("label_zh")
        lines.append(
            f"| {_md_escape(label)} | {cat.get('score', '')} | {counts['pass']} "
            f"| {counts['warn']} | {counts['fail']} | {counts['info']} |"
        )
    lines.append("")

    top_issues = result.get("top_issues") or []
    if top_issues:
        lines += [f"## {'Top issues' if en else '主要问题'}", ""]
        for rank, issue in enumerate(top_issues, start=1):
            label = issue.get("label_en") if en else issue.get("label_zh")
            detail = (issue.get("detail_en") or issue.get("detail")) if en else issue.get("detail")
            lines.append(
                f"{rank}. [{_STATUS_ICON.get(issue.get('status'), issue.get('status', ''))}] "
                f"**{_md_escape(label)}** — {_md_escape(detail)}"
            )
        lines.append("")

    for cat in categories.values():
        label = cat.get("label_en") if en else cat.get("label_zh")
        lines += [f"## {_md_escape(label)} ({cat.get('score', '')} / 100)", "",
                  f"| {'Check' if en else '检查项'} | {'Status' if en else '状态'} | {'Detail' if en else '详情'} |",
                  "|---|---|---|"]
        for check in cat.get("checks") or []:
            check_label = check.get("label_en") if en else check.get("label_zh")
            detail = (check.get("detail_en") or check.get("detail")) if en else check.get("detail")
            status = _STATUS_ICON.get(check.get("status"), check.get("status", ""))
            lines.append(f"| {_md_escape(check_label)} | {status} | {_md_escape(detail)} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


__all__ = ["FORMATS", "normalize_format", "render_audit"]
