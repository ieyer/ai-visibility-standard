"""评分可解释层（explain-v1）—— 给 summarize() 的每个数字补齐审计信息。

不合成总分。每个指标输出：分子/分母/公式/分母口径/方向/CI 宽度/
状态（含 None 原因）/人话解读/误读警告/单条 run 敏感度。
纯标准库，零依赖。用法::

    from metrics import load_runs, summarize
    from metrics.explain import explain_summary, render_markdown

    rows = load_runs("examples/synthetic_runs.csv")
    report = explain_summary(rows, engine="chatgpt")
    print(render_markdown(report["explanation"]))
"""

from __future__ import annotations

from .metrics import DEFAULT_BOOT, DEFAULT_SEED, summarize

SCHEMA = "explain-v1"
DEFAULT_MIN_N = 30          # 启发式小样本警告线，不是标准条文
DEFAULT_MAX_CI_WIDTH = 0.20  # 启发式宽 CI 警告线（仅比率类）

# 指标注册表：id -> 静态解释元数据。公式与 metrics.py 实现逐一对应。
SPECS: dict[str, dict] = {
    "b1_mention_rate": {
        "layer": "B1", "label_zh": "提及率", "label_en": "Mention rate",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "提到品牌的 run 数 ÷ 全部 run 数",
        "denominator_scope": "all_runs",
        "zero_reason_zh": "无采样 run，提及率无定义（不是 0）。",
        "caveats": ["提及不等于推荐，也不等于被引用；提及语境的正负不在本口径内。"],
    },
    "b1_share_of_voice": {
        "layer": "B1", "label_zh": "声量份额 SoV", "label_en": "Share of voice",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "品牌提及数 ÷ 全部品牌提及总数",
        "denominator_scope": "all_brand_mentions",
        "zero_reason_zh": "全部 run 未提及任何品牌，分母为 0，SoV 无定义。",
        "caveats": ["竞品提及减少也会推高 SoV（分母效应），须与提及率同看。",
                    "n 是 run 数，不是分母；分母见 denominator。"],
    },
    "b2_citation_share": {
        "layer": "B2", "label_zh": "引用份额", "label_en": "Citation share",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "引用品牌域名的次数 ÷ 全部引用总数",
        "denominator_scope": "all_citations",
        "zero_reason_zh": "全部 run 引用总数为 0，引用份额无定义。",
        "caveats": ["引用总数随引擎答案风格变化，逐引擎报告、不可跨引擎比。",
                    "n 是 run 数，不是分母；分母见 denominator。"],
    },
    "b2_ghost_citation_rate": {
        "layer": "B2", "label_zh": "幽灵引用率", "label_en": "Ghost citation rate",
        "unit": "rate", "direction": "lower_is_better",
        "formula_zh": "被引 run 中品牌名未出现在答案正文的条数 ÷ 被引 run 数",
        "denominator_scope": "cited_runs_only",
        "zero_reason_zh": "从未被引用（被引 run 为 0），幽灵引用率无定义；先解决引用份额。",
        "caveats": ["分母只是被引 run，不是全部 run；不可与提及率直接比较或平均。",
                    "被引越少该率越抖，须与引用份额同看。"],
    },
    "b4_pawc": {
        "layer": "B4", "label_zh": "PAWC 位置加权词数",
        "label_en": "Position-adjusted word count",
        "unit": "words", "direction": "higher_is_better",
        "formula_zh": "被引且有提及位置的 run 上，cited_words × 0.5^(position-1) 的均值",
        "denominator_scope": "cited_and_mentioned_runs_only",
        "zero_reason_zh": "无被引且被提及的 run，PAWC 无定义（幽灵引用由幽灵率单独度量）。",
        "caveats": ["无上界且偏爱长引用；先拆 cited_words 与位置折扣再下结论。",
                    "任一 run 位置提前 1 名，其 PAWC 贡献翻倍。"],
    },
    "b4_mean_position": {
        "layer": "B4", "label_zh": "平均位置", "label_en": "Mean position",
        "unit": "position", "direction": "lower_is_better",
        "formula_zh": "被提及 run 的首次提及位置均值（1 为最靠前）",
        "denominator_scope": "mentioned_runs_only",
        "zero_reason_zh": "从未被提及，平均位置无定义；先解决提及率。",
        "caveats": ["条件于被提及：提及率上升、新进 run 靠后时平均位置可能变差而实际在变好，须与提及率同看。"],
    },
    "b4_top3_rate": {
        "layer": "B4", "label_zh": "Top-3 率", "label_en": "Top-3 rate",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "被提及 run 中首次提及位置 ≤ 3 的条数 ÷ 被提及 run 数",
        "denominator_scope": "mentioned_runs_only",
        "zero_reason_zh": "从未被提及，Top-3 率无定义。",
        "caveats": ["分母是被提及 run，与推荐率/短名单率（分母为全部 run）不可直接比。"],
    },
    "b4_recommendation_rate": {
        "layer": "B4", "label_zh": "推荐率", "label_en": "Recommendation rate",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "答案主动推荐品牌的 run 数 ÷ 全部 run 数",
        "denominator_scope": "all_runs",
        "zero_reason_zh": "无采样 run，推荐率无定义（不是 0）。",
        "caveats": ["推荐是比提及更强的信号；提及高而推荐低指向口碑/评测问题。"],
    },
    "b4_shortlist_rate": {
        "layer": "B4", "label_zh": "短名单率", "label_en": "Shortlist rate",
        "unit": "rate", "direction": "higher_is_better",
        "formula_zh": "品牌进入答案对比短名单的 run 数 ÷ 全部 run 数",
        "denominator_scope": "all_runs",
        "zero_reason_zh": "无采样 run，短名单率无定义（不是 0）。",
        "caveats": ["进入短名单不等于被推荐，两者分开看。"],
    },
}


def _counts(rows: list[dict]) -> dict[str, dict]:
    """从原始 rows 独立复算每指标的分子/分母/构成（审计对照用）。"""
    n = len(rows)
    mentioned = [r for r in rows if r["position"] is not None]
    cited = [r for r in rows if r["brand_cited"] == 1]
    pawc_rows = [r for r in rows
                 if r["brand_cited"] == 1 and r["position"] is not None]
    pawc_parts = {}
    if pawc_rows:
        pawc_parts = {
            "mean_cited_words": round(
                sum(r["cited_words"] for r in pawc_rows) / len(pawc_rows), 4),
            "mean_position_discount": round(
                sum(0.5 ** (r["position"] - 1) for r in pawc_rows)
                / len(pawc_rows), 4),
        }
    return {
        "b1_mention_rate": {
            "numerator": sum(r["brand_mentioned"] for r in rows),
            "denominator": n},
        "b1_share_of_voice": {
            "numerator": sum(r["brand_mentioned"] for r in rows),
            "denominator": sum(r["all_brand_mentions"] for r in rows)},
        "b2_citation_share": {
            "numerator": sum(r["brand_cited"] for r in rows),
            "denominator": sum(r["total_citations"] for r in rows)},
        "b2_ghost_citation_rate": {
            "numerator": sum(1 for r in cited if r["brand_mentioned"] == 0),
            "denominator": len(cited)},
        "b4_pawc": {
            "numerator": None, "denominator": len(pawc_rows),
            "components": pawc_parts},
        "b4_mean_position": {
            "numerator": sum(r["position"] for r in mentioned),
            "denominator": len(mentioned)},
        "b4_top3_rate": {
            "numerator": sum(1 for r in mentioned if r["position"] <= 3),
            "denominator": len(mentioned)},
        "b4_recommendation_rate": {
            "numerator": sum(r["recommended"] for r in rows),
            "denominator": n},
        "b4_shortlist_rate": {
            "numerator": sum(r["shortlisted"] for r in rows),
            "denominator": n},
    }


def _sensitivity(metric_id: str, num, den) -> dict | None:
    """单条 run 翻转的精确情景 delta；假设写进 note，不藏。"""
    if not den:
        return None
    if metric_id in ("b1_mention_rate", "b4_recommendation_rate",
                     "b4_shortlist_rate", "b4_top3_rate"):
        delta = 1 / den if num < den else -1 / den
        return {"one_run_flip_delta": round(delta, 4),
                "note_zh": f"1 条 run 翻转，该率约变化 {delta * 100:+.1f} 个百分点。"}
    if metric_id == "b2_ghost_citation_rate":
        delta = -1 / den if num > 0 else 0.0
        return {"one_run_flip_delta": round(delta, 4),
                "note_zh": f"1 条幽灵引用转为正文提及，该率约下降 {abs(delta) * 100:.1f} 个百分点。"}
    if metric_id in ("b1_share_of_voice", "b2_citation_share"):
        delta = (num + 1) / (den + 1) - num / den
        return {"one_run_flip_delta": round(delta, 4),
                "note_zh": "假设新增 1 次品牌命中且分母同步 +1，"
                           f"该份额约变化 {delta * 100:+.1f} 个百分点。"}
    if metric_id == "b4_mean_position":
        delta = -1 / den
        return {"one_run_flip_delta": round(delta, 4),
                "note_zh": f"1 条被提及 run 位置提前 1 名，平均位置约改善 {abs(delta):.2f}。"}
    return None  # PAWC 用 components 拆解，不给单 delta


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def _interpret(spec: dict, value, num, den, ci, status: str) -> str:
    if status in ("no_runs", "zero_denominator"):
        return spec["zero_reason_zh"]
    direction = "越高越好" if spec["direction"] == "higher_is_better" else "越低越好"
    if spec["unit"] == "rate":
        head = f"{num}/{den} = {_pct(value)}"
        ci_txt = f"95% CI [{_pct(ci[0])}, {_pct(ci[1])}]"
    elif spec["unit"] == "position":
        head = f"平均第 {value:.2f} 位（基于 {den} 条被提及 run）"
        ci_txt = f"95% CI [{ci[0]}, {ci[1]}]"
    else:  # PAWC
        head = f"PAWC {value:.2f}（基于 {den} 条被引且被提及 run）"
        ci_txt = f"95% CI [{ci[0]}, {ci[1]}]"
    tail = ""
    if status == "wide_ci":
        tail = "区间较宽，点估计仅供参考，不宜做升降结论。"
    elif status == "low_sample":
        tail = "样本较小，仅供参考。"
    return f"{head}。{direction}。{ci_txt}。{tail}".strip()


def explain_summary(
    rows: list[dict],
    engine: str | None = None,
    n_boot: int = DEFAULT_BOOT,
    seed: int = DEFAULT_SEED,
    min_n: int = DEFAULT_MIN_N,
    max_ci_width: float = DEFAULT_MAX_CI_WIDTH,
) -> dict:
    """返回 summarize() 结果 + explanation 键（原字段不变）。

    逐引擎纪律：engine 给定时只解释该引擎；跨引擎请用
    explain_by_engine()，禁止把多引擎 rows 混在一起解释。
    """
    summary = summarize(rows, engine=engine, n_boot=n_boot, seed=seed)
    scoped = [r for r in rows if engine is None or r["engine"] == engine]
    counts = _counts(scoped)
    warnings: list[str] = []
    explained = []

    for metric_id, spec in SPECS.items():
        raw = summary[metric_id]
        value, n, ci = raw["value"], raw["n"], raw["ci95"]
        num = counts[metric_id]["numerator"]
        den = counts[metric_id]["denominator"]
        ci_width = (round(ci[1] - ci[0], 4)
                    if ci[0] is not None and ci[1] is not None else None)

        flags: list[str] = []
        if not scoped:
            status = "no_runs"
        elif value is None or den == 0:
            status = "zero_denominator"
        else:
            if n < min_n:
                flags.append("low_sample")
            if (spec["unit"] == "rate" and ci_width is not None
                    and ci_width > max_ci_width):
                flags.append("wide_ci")
            status = ("wide_ci" if "wide_ci" in flags
                      else "low_sample" if flags else "ok")
            for flag in flags:
                warnings.append(
                    f"{metric_id}: {flag}（启发式阈值 min_n={min_n}, "
                    f"max_ci_width={max_ci_width}），结论强度降级。")

        # 审计对照：复算值与 summarize 值不一致即报警（防口径漂移）
        if (value is not None and num is not None and den
                and abs(num / den - value) > 0.0001):
            warnings.append(
                f"{metric_id}: 复算 {num}/{den} 与报告值 {value} 不一致，"
                "口径可能已漂移，请核对 metrics.py。")

        entry = {
            "id": metric_id, **{k: spec[k] for k in
                                ("layer", "label_zh", "label_en", "unit",
                                 "direction", "formula_zh",
                                 "denominator_scope")},
            "value": value, "numerator": num, "denominator": den,
            "n": n, "ci95": ci, "ci_width": ci_width,
            "status": status, "flags": flags,
            "interpretation_zh": _interpret(spec, value, num, den, ci, status),
            "caveats": spec["caveats"],
            "sensitivity": _sensitivity(metric_id, num, den),
        }
        if counts[metric_id].get("components"):
            entry["components"] = counts[metric_id]["components"]
        explained.append(entry)

    by_prompt: dict[str, dict] = {}
    for prompt_id in sorted({r["prompt_id"] for r in scoped}):
        sub = [r for r in scoped if r["prompt_id"] == prompt_id]
        by_prompt[prompt_id] = {
            "n_runs": len(sub),
            "mention_rate": round(
                sum(r["brand_mentioned"] for r in sub) / len(sub), 4),
            "recommendation_rate": round(
                sum(r["recommended"] for r in sub) / len(sub), 4),
        }

    summary["explanation"] = {
        "schema": SCHEMA,
        "engine": engine or "all",
        "n_runs": len(scoped),
        "n_prompts": len(by_prompt),
        "reproducibility": {
            "ci_method": "percentile bootstrap (95%)",
            "boot": n_boot, "seed": seed,
            "note_zh": "比率类对 0/1 标志重采样；SoV/引用份额对 run 重采样重算比值。",
        },
        "thresholds": {"min_n": min_n, "max_ci_width": max_ci_width,
                       "heuristic": True},
        "metrics": explained,
        "by_prompt": by_prompt,
        "warnings": warnings,
    }
    return summary


def explain_by_engine(rows: list[dict], **kwargs) -> dict[str, dict]:
    """逐引擎解释（标准纪律：禁止跨引擎混合）。"""
    return {engine: explain_summary(rows, engine=engine, **kwargs)
            for engine in sorted({r["engine"] for r in rows})}


def render_markdown(explanation: dict) -> str:
    """把 explanation 渲染成报告可直接引用的 Markdown（分母先行）。"""
    lines = [
        f"## 评分解释（{explanation['engine']}，"
        f"{explanation['n_runs']} 条 run / {explanation['n_prompts']} 题）",
        "",
        "| 指标 | 值 | 分子/分母 | 95% CI | 方向 | 状态 |",
        "|---|---|---|---|---|---|",
    ]
    for m in explanation["metrics"]:
        value = _pct(m["value"]) if m["unit"] == "rate" else (
            "—" if m["value"] is None else str(m["value"]))
        frac = ("—" if m["numerator"] is None
                else f"{m['numerator']}/{m['denominator']}")
        ci = (f"[{_pct(m['ci95'][0])}, {_pct(m['ci95'][1])}]"
              if m["unit"] == "rate" else f"[{m['ci95'][0]}, {m['ci95'][1]}]")
        direction = "↑好" if m["direction"] == "higher_is_better" else "↓好"
        lines.append(f"| {m['label_zh']} | {value} | {frac} | {ci} "
                     f"| {direction} | {m['status']} |")
    lines += ["", "### 逐项解读", ""]
    for m in explanation["metrics"]:
        lines.append(f"- **{m['label_zh']}**（{m['formula_zh']}）："
                     f"{m['interpretation_zh']}")
        for caveat in m["caveats"]:
            lines.append(f"  - 注意：{caveat}")
        if m["sensitivity"]:
            lines.append(f"  - 敏感度：{m['sensitivity']['note_zh']}")
        if m.get("components"):
            c = m["components"]
            lines.append(f"  - 拆解：平均被引词数 {c['mean_cited_words']}，"
                         f"平均位置折扣因子 {c['mean_position_discount']}。")
    if explanation["warnings"]:
        lines += ["", "### 警告", ""]
        lines += [f"- {w}" for w in explanation["warnings"]]
    repro = explanation["reproducibility"]
    lines += ["", f"> CI：{repro['ci_method']}，boot={repro['boot']}，"
                  f"seed={repro['seed']}。{repro['note_zh']}"
                  "两期比较先看 CI 是否重叠，重叠不宣称升降。"]
    return "\n".join(lines)
