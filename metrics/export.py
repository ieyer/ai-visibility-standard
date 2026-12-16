"""Render a metrics summary (single or by-engine) as JSON, CSV or Markdown."""

from __future__ import annotations

import csv
import io
import json

FORMATS = ("json", "csv", "markdown")
# (key, label_zh, label_en) — order is the CSV/Markdown row order.
METRIC_LABELS = (
    ("b1_mention_rate", "提及率", "Mention rate"),
    ("b1_share_of_voice", "声量份额 SoV", "Share of voice"),
    ("b2_citation_share", "引用份额", "Citation share"),
    ("b2_ghost_citation_rate", "幽灵引用率", "Ghost citation rate"),
    ("b4_pawc", "PAWC 位置加权词数", "PAWC"),
    ("b4_mean_position", "平均位置", "Mean position"),
    ("b4_top3_rate", "Top-3 率", "Top-3 rate"),
    ("b4_recommendation_rate", "推荐率", "Recommendation rate"),
    ("b4_shortlist_rate", "短名单率", "Shortlist rate"),
)
_CSV_FIELDS = (
    "engine", "n_runs", "n_prompts", "metric", "metric_label_zh",
    "metric_label_en", "value", "n", "ci95_low", "ci95_high", "note",
)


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


def _summaries(report: dict) -> list[dict]:
    """Accept summarize() output or summarize_by_engine() output."""
    if "n_runs" in report:
        return [report]
    return [report[engine] for engine in sorted(report)]


def render_metrics(report: dict, format: str = "json", lang: str = "zh") -> str:
    fmt = normalize_format(format)
    _check_lang(lang)
    if fmt == "json":
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if fmt == "csv":
        return _metrics_csv(report)
    return _metrics_markdown(report, lang)


def _metrics_csv(report: dict) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=_CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for summary in _summaries(report):
        base = {
            "engine": summary.get("engine", ""),
            "n_runs": summary.get("n_runs", ""),
            "n_prompts": summary.get("n_prompts", ""),
        }
        for key, label_zh, label_en in METRIC_LABELS:
            metric = summary.get(key) or {}
            ci = metric.get("ci95") or [None, None]
            writer.writerow({k: _csv_safe(v) for k, v in {
                **base, "metric": key, "metric_label_zh": label_zh,
                "metric_label_en": label_en,
                "value": "" if metric.get("value") is None else metric["value"],
                "n": metric.get("n", ""),
                "ci95_low": "" if ci[0] is None else ci[0],
                "ci95_high": "" if ci[1] is None else ci[1],
                "note": "",
            }.items()})
        writer.writerow({k: _csv_safe(v) for k, v in {
            **base, "metric": "b3_citation_influence",
            "metric_label_zh": "引用影响（吸收度）",
            "metric_label_en": "Citation influence",
            "value": "", "n": "", "ci95_low": "", "ci95_high": "",
            "note": summary.get("b3_note", ""),
        }.items()})
    return buffer.getvalue()


def _fmt_number(value) -> str:
    return "—" if value is None else f"{value:.4f}"


def _metrics_markdown(report: dict, lang: str) -> str:
    en = lang == "en"
    lines = [f"# {'AI Visibility Metrics' if en else 'AI 可见性指标'}", ""]
    summaries = _summaries(report)
    if not summaries:
        lines += ["No data." if en else "无数据。", ""]
        return "\n".join(lines)
    for summary in summaries:
        lines += [
            f"## {_md_escape(summary.get('engine', ''))}",
            "",
            f"- n_runs: {summary.get('n_runs', '')}",
            f"- n_prompts: {summary.get('n_prompts', '')}",
            "",
            f"| {'Metric' if en else '指标'} | {'Value' if en else '值'} | n | 95% CI |",
            "|---|---:|---:|---|",
        ]
        for key, label_zh, label_en in METRIC_LABELS:
            metric = summary.get(key) or {}
            ci = metric.get("ci95") or [None, None]
            ci_text = (
                "—" if ci[0] is None or ci[1] is None
                else f"[{ci[0]:.4f}, {ci[1]:.4f}]"
            )
            label = label_en if en else label_zh
            lines.append(
                f"| {_md_escape(label)} (`{key}`) | {_fmt_number(metric.get('value'))} "
                f"| {metric.get('n', '')} | {ci_text} |"
            )
        if summary.get("b3_note"):
            lines += ["", f"> {_md_escape(summary['b3_note'])}"]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


__all__ = ["FORMATS", "METRIC_LABELS", "normalize_format", "render_metrics"]
