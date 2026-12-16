"""explain-v1 解释层测试：分子/分母审计、None 原因、方向、状态、渲染。

期望值全部手算自下方夹具；bootstrap CI 只断言宽度/状态，不断言端点。
运行：python -m unittest discover -s tests -v（pytest 亦可）。
"""

import unittest
from unittest import mock

from metrics import summarize
from metrics.explain import explain_by_engine, explain_summary, render_markdown

BOOT = 200  # 测试用小 boot；生产默认 10000 不在此重复验证


def _row(**kw):
    base = {"run_id": "r", "engine": "chatgpt", "prompt_id": "Q01",
            "brand_mentioned": 0, "brand_cited": 0, "position": None,
            "recommended": 0, "shortlisted": 0, "cited_words": 0,
            "total_citations": 4, "all_brand_mentions": 3}
    base.update(kw)
    return base


# 4 条 run：提及 2、被引 2（其中 1 条幽灵）、位置 1 与 4、推荐/短名单各 1。
ROWS = [
    _row(run_id="1", brand_mentioned=1, brand_cited=1, position=1,
         recommended=1, shortlisted=1, cited_words=40),
    _row(run_id="2", brand_mentioned=1, brand_cited=0, position=4),
    _row(run_id="3", brand_mentioned=0, brand_cited=1),   # 幽灵引用
    _row(run_id="4", brand_mentioned=0, brand_cited=0),
]

EXPECTED_IDS = [
    "b1_mention_rate", "b1_share_of_voice", "b2_citation_share",
    "b2_ghost_citation_rate", "b4_pawc", "b4_mean_position",
    "b4_top3_rate", "b4_recommendation_rate", "b4_shortlist_rate",
]

REQUIRED_FIELDS = {
    "id", "layer", "label_zh", "label_en", "unit", "direction",
    "formula_zh", "denominator_scope", "value", "numerator",
    "denominator", "n", "ci95", "ci_width", "status", "flags",
    "interpretation_zh", "caveats", "sensitivity",
}


def _by_id(report):
    return {m["id"]: m for m in report["explanation"]["metrics"]}


class TestNumeratorDenominator(unittest.TestCase):
    """G1/G2/G3：每个数字可复算，分母口径显式声明。"""

    @classmethod
    def setUpClass(cls):
        cls.m = _by_id(explain_summary(ROWS, n_boot=BOOT))

    def test_all_nine_metrics_in_order(self):
        report = explain_summary(ROWS, n_boot=BOOT)
        ids = [m["id"] for m in report["explanation"]["metrics"]]
        self.assertEqual(ids, EXPECTED_IDS)
        self.assertEqual(report["explanation"]["schema"], "explain-v1")

    def test_required_fields_complete(self):
        for metric in self.m.values():
            self.assertTrue(REQUIRED_FIELDS <= set(metric), metric["id"])
            self.assertTrue(metric["formula_zh"])
            self.assertTrue(metric["label_zh"] and metric["label_en"])
            self.assertTrue(metric["caveats"])  # 误读警告不得为空
            self.assertIn(metric["direction"],
                          ("higher_is_better", "lower_is_better"))

    def test_fractions_hand_computed(self):
        expect = {  # id: (numerator, denominator)
            "b1_mention_rate": (2, 4),
            "b1_share_of_voice": (2, 12),      # 分母=全部品牌提及 3*4
            "b2_citation_share": (2, 16),      # 分母=全部引用 4*4
            "b2_ghost_citation_rate": (1, 2),  # 分母仅被引 run
            "b4_mean_position": (5, 2),        # (1+4)/2，仅被提及 run
            "b4_top3_rate": (1, 2),            # 仅被提及 run
            "b4_recommendation_rate": (1, 4),
            "b4_shortlist_rate": (1, 4),
        }
        for metric_id, (num, den) in expect.items():
            self.assertEqual(
                (self.m[metric_id]["numerator"],
                 self.m[metric_id]["denominator"]), (num, den), metric_id)
            self.assertAlmostEqual(
                self.m[metric_id]["value"], num / den, places=4)

    def test_sov_citation_n_is_runs_not_denominator(self):
        # G2：n 是 run 数（4），不是分母（12 / 16），两者必须分开呈现。
        self.assertEqual(self.m["b1_share_of_voice"]["n"], 4)
        self.assertEqual(self.m["b1_share_of_voice"]["denominator"], 12)
        self.assertEqual(self.m["b2_citation_share"]["n"], 4)
        self.assertEqual(self.m["b2_citation_share"]["denominator"], 16)

    def test_conditional_denominator_scopes_declared(self):
        scopes = {i: self.m[i]["denominator_scope"] for i in EXPECTED_IDS}
        self.assertEqual(scopes["b1_mention_rate"], "all_runs")
        self.assertEqual(scopes["b1_share_of_voice"], "all_brand_mentions")
        self.assertEqual(scopes["b2_citation_share"], "all_citations")
        self.assertEqual(scopes["b2_ghost_citation_rate"], "cited_runs_only")
        self.assertEqual(scopes["b4_pawc"],
                         "cited_and_mentioned_runs_only")
        self.assertEqual(scopes["b4_mean_position"], "mentioned_runs_only")
        self.assertEqual(scopes["b4_top3_rate"], "mentioned_runs_only")
        self.assertEqual(scopes["b4_recommendation_rate"], "all_runs")
        self.assertEqual(scopes["b4_shortlist_rate"], "all_runs")

    def test_direction_lower_is_better(self):
        # G5：幽灵率与平均位置越低越好，其余越高越好。
        for metric_id in ("b2_ghost_citation_rate", "b4_mean_position"):
            self.assertEqual(self.m[metric_id]["direction"],
                             "lower_is_better", metric_id)
        for metric_id in EXPECTED_IDS:
            if metric_id not in ("b2_ghost_citation_rate",
                                 "b4_mean_position"):
                self.assertEqual(self.m[metric_id]["direction"],
                                 "higher_is_better", metric_id)


class TestNoneVersusZero(unittest.TestCase):
    """G4：无定义（None+原因）与真实为零（0.0）必须分开。"""

    def test_never_mentioned_never_cited(self):
        rows = [_row(run_id=str(i)) for i in range(5)]
        m = _by_id(explain_summary(rows, n_boot=BOOT))
        # 真实为零：分母 > 0，value 是 0.0，不是 None。
        self.assertEqual(m["b1_mention_rate"]["value"], 0.0)
        self.assertEqual(m["b1_share_of_voice"]["value"], 0.0)   # 0/15
        self.assertEqual(m["b2_citation_share"]["value"], 0.0)   # 0/20
        self.assertEqual(m["b4_recommendation_rate"]["value"], 0.0)
        # 无定义：条件分母为 0，status 给原因，解读句指明先解决什么。
        for metric_id in ("b2_ghost_citation_rate", "b4_pawc",
                          "b4_mean_position", "b4_top3_rate"):
            self.assertIsNone(m[metric_id]["value"], metric_id)
            self.assertEqual(m[metric_id]["status"], "zero_denominator")
            self.assertIsNone(m[metric_id]["sensitivity"])
        self.assertIn("先解决提及率",
                      m["b4_mean_position"]["interpretation_zh"])
        self.assertIn("先解决引用份额",
                      m["b2_ghost_citation_rate"]["interpretation_zh"])

    def test_zero_total_citations_and_mentions(self):
        rows = [_row(run_id=str(i), total_citations=0,
                     all_brand_mentions=0) for i in range(3)]
        m = _by_id(explain_summary(rows, n_boot=BOOT))
        self.assertEqual(m["b1_share_of_voice"]["status"],
                         "zero_denominator")
        self.assertEqual(m["b2_citation_share"]["status"],
                         "zero_denominator")
        self.assertIsNone(m["b1_share_of_voice"]["value"])
        self.assertEqual(m["b1_mention_rate"]["value"], 0.0)  # 0/3 仍有定义

    def test_empty_rows_no_runs(self):
        report = explain_summary([], n_boot=BOOT)
        m = _by_id(report)
        for metric_id in EXPECTED_IDS:
            self.assertEqual(m[metric_id]["status"], "no_runs", metric_id)
            self.assertIsNone(m[metric_id]["value"], metric_id)
        self.assertEqual(report["explanation"]["n_runs"], 0)
        self.assertEqual(report["explanation"]["by_prompt"], {})
        self.assertEqual(report["explanation"]["warnings"], [])


class TestStatusAndThresholds(unittest.TestCase):
    """G6：小样本/宽 CI 降级；阈值是启发式且可配置。"""

    def test_low_sample_and_wide_ci_both_flagged(self):
        # 2/4 的 bootstrap CI 宽度必然 > 0.20，且 n=4 < 30。
        report = explain_summary(ROWS, n_boot=BOOT)
        mention = _by_id(report)["b1_mention_rate"]
        self.assertEqual(set(mention["flags"]),
                         {"low_sample", "wide_ci"})
        self.assertEqual(mention["status"], "wide_ci")  # 取更严重者
        self.assertGreater(mention["ci_width"], 0.20)
        self.assertIn("仅供参考", mention["interpretation_zh"])
        self.assertTrue(any("启发式阈值" in w
                            for w in report["explanation"]["warnings"]))

    def test_thresholds_configurable_and_heuristic(self):
        report = explain_summary(ROWS, n_boot=BOOT,
                                 min_n=1, max_ci_width=1.0)
        mention = _by_id(report)["b1_mention_rate"]
        self.assertEqual(mention["status"], "ok")
        self.assertEqual(mention["flags"], [])
        self.assertEqual(report["explanation"]["thresholds"],
                         {"min_n": 1, "max_ci_width": 1.0,
                          "heuristic": True})

    def test_wide_ci_only_applies_to_rates(self):
        # 平均位置/PAWC 不套用比率类宽 CI 线（只可能 low_sample）。
        m = _by_id(explain_summary(ROWS, n_boot=BOOT))
        self.assertNotIn("wide_ci", m["b4_mean_position"]["flags"])
        self.assertNotIn("wide_ci", m["b4_pawc"]["flags"])

    def test_no_verdict_words(self):
        # 启发式阈值不冒充标准：全文不得出现合格/不合格/达标裁决。
        md = render_markdown(
            explain_summary(ROWS, n_boot=BOOT)["explanation"])
        for word in ("合格", "不合格", "达标"):
            self.assertNotIn(word, md)


class TestSensitivity(unittest.TestCase):
    """G7：单条 run 翻转的精确情景 delta，假设写进 note。"""

    @classmethod
    def setUpClass(cls):
        cls.m = _by_id(explain_summary(ROWS, n_boot=BOOT))

    def test_rate_deltas(self):
        delta = lambda i: self.m[i]["sensitivity"]["one_run_flip_delta"]
        self.assertEqual(delta("b1_mention_rate"), 0.25)          # +1/4
        self.assertEqual(delta("b4_recommendation_rate"), 0.25)   # +1/4
        self.assertEqual(delta("b4_shortlist_rate"), 0.25)        # +1/4
        self.assertEqual(delta("b4_top3_rate"), 0.5)              # +1/2
        self.assertEqual(delta("b2_ghost_citation_rate"), -0.5)   # -1/2
        self.assertEqual(delta("b4_mean_position"), -0.5)         # -1/2

    def test_share_deltas_assume_denominator_plus_one(self):
        # SoV: 3/13 - 2/12 = 0.0641；引用份额: 3/17 - 2/16 = 0.0515。
        sov = self.m["b1_share_of_voice"]["sensitivity"]
        cit = self.m["b2_citation_share"]["sensitivity"]
        self.assertEqual(sov["one_run_flip_delta"], 0.0641)
        self.assertEqual(cit["one_run_flip_delta"], 0.0515)
        self.assertIn("分母同步 +1", sov["note_zh"])
        self.assertIn("分母同步 +1", cit["note_zh"])

    def test_full_rate_flips_downward(self):
        rows = [_row(run_id=str(i), brand_mentioned=1, position=1)
                for i in range(4)]
        m = _by_id(explain_summary(rows, n_boot=BOOT))
        self.assertEqual(m["b1_mention_rate"]["value"], 1.0)
        self.assertEqual(
            m["b1_mention_rate"]["sensitivity"]["one_run_flip_delta"],
            -0.25)

    def test_ghost_zero_sensitivity_zero(self):
        rows = [_row(run_id=str(i), brand_mentioned=1, brand_cited=1,
                     position=1, cited_words=10) for i in range(4)]
        m = _by_id(explain_summary(rows, n_boot=BOOT))
        self.assertEqual(m["b2_ghost_citation_rate"]["value"], 0.0)
        self.assertEqual(
            m["b2_ghost_citation_rate"]["sensitivity"]
            ["one_run_flip_delta"], 0.0)


class TestPawcDecomposition(unittest.TestCase):
    """G8：PAWC 拆「词数 vs 位置折扣」，不给单 delta。"""

    def test_components_single_row(self):
        m = _by_id(explain_summary(ROWS, n_boot=BOOT))
        pawc = m["b4_pawc"]
        self.assertIsNone(pawc["numerator"])       # 均值型，无分子
        self.assertEqual(pawc["denominator"], 1)   # 仅 r1 被引且被提及
        self.assertEqual(pawc["value"], 40.0)      # 40 * 0.5**0
        self.assertEqual(pawc["components"]["mean_cited_words"], 40.0)
        self.assertEqual(pawc["components"]["mean_position_discount"], 1.0)
        self.assertIsNone(pawc["sensitivity"])

    def test_components_position_discount(self):
        rows = [
            _row(run_id="a", brand_mentioned=1, brand_cited=1,
                 position=1, cited_words=40),   # 贡献 40
            _row(run_id="b", brand_mentioned=1, brand_cited=1,
                 position=3, cited_words=40),   # 贡献 40*0.25=10
        ]
        pawc = _by_id(explain_summary(rows, n_boot=BOOT))["b4_pawc"]
        self.assertEqual(pawc["value"], 25.0)   # (40+10)/2
        self.assertEqual(pawc["components"]["mean_cited_words"], 40.0)
        self.assertEqual(pawc["components"]["mean_position_discount"],
                         0.625)                 # (1+0.25)/2


class TestByPromptAndByEngine(unittest.TestCase):
    """G9 + 逐引擎纪律：拆解存在，跨引擎不混合。"""

    def test_by_prompt_breakdown(self):
        rows = ROWS + [
            _row(run_id="5", prompt_id="Q02", brand_mentioned=1,
                 position=2, recommended=1),
            _row(run_id="6", prompt_id="Q02"),
        ]
        by_prompt = explain_summary(rows, n_boot=BOOT)[
            "explanation"]["by_prompt"]
        self.assertEqual(by_prompt["Q01"],
                         {"n_runs": 4, "mention_rate": 0.5,
                          "recommendation_rate": 0.25})
        self.assertEqual(by_prompt["Q02"],
                         {"n_runs": 2, "mention_rate": 0.5,
                          "recommendation_rate": 0.5})

    def test_engine_filter_scopes_counts(self):
        rows = ROWS + [_row(run_id="g1", engine="gemini",
                            brand_mentioned=1, brand_cited=1,
                            position=2, cited_words=10)]
        report = explain_summary(rows, engine="chatgpt", n_boot=BOOT)
        self.assertEqual(report["explanation"]["n_runs"], 4)
        self.assertEqual(_by_id(report)["b1_mention_rate"]["value"], 0.5)

    def test_explain_by_engine_never_mixes(self):
        rows = ROWS + [_row(run_id="g1", engine="gemini",
                            brand_mentioned=1, brand_cited=1,
                            position=2, cited_words=10)]
        reports = explain_by_engine(rows, n_boot=BOOT)
        self.assertEqual(sorted(reports), ["chatgpt", "gemini"])
        self.assertEqual(
            _by_id(reports["chatgpt"])["b1_mention_rate"]["value"], 0.5)
        self.assertEqual(
            _by_id(reports["gemini"])["b1_mention_rate"]["value"], 1.0)
        self.assertEqual(reports["gemini"]["explanation"]["n_runs"], 1)


class TestCompatibilityAndAudit(unittest.TestCase):
    """向后兼容、不合成总分、口径漂移报警、可复现元数据。"""

    def test_original_fields_unchanged(self):
        base = summarize(ROWS, n_boot=BOOT)
        explained = explain_summary(ROWS, n_boot=BOOT)
        self.assertNotIn("explanation", base)
        self.assertEqual(set(explained) - set(base), {"explanation"})
        for key, value in base.items():
            self.assertEqual(explained[key], value, key)

    def test_no_composite_score(self):
        explanation = explain_summary(ROWS, n_boot=BOOT)["explanation"]
        for banned in ("total", "total_score", "overall", "score",
                       "grade", "stars"):
            self.assertNotIn(banned, explanation)
            for metric in explanation["metrics"]:
                self.assertNotIn(banned, metric)

    def test_reproducibility_metadata_passthrough(self):
        report = explain_summary(ROWS, n_boot=123, seed=7)
        repro = report["explanation"]["reproducibility"]
        self.assertEqual(repro["boot"], 123)
        self.assertEqual(repro["seed"], 7)
        self.assertIn("bootstrap", repro["ci_method"])
        # 默认种子与 metrics.py 对齐（16 号：20261124）。
        default = explain_summary(ROWS, n_boot=BOOT)
        self.assertEqual(
            default["explanation"]["reproducibility"]["seed"], 20261124)

    def test_audit_warning_on_drift(self):
        # 伪造 summarize 返回与原始 rows 不一致的提及率，应报警。
        fake = {metric_id: {"value": None, "n": 0,
                            "ci95": [None, None]}
                for metric_id in EXPECTED_IDS}
        fake["b1_mention_rate"] = {"value": 0.9, "n": 4,
                                   "ci95": [0.8, 1.0]}  # 真值 2/4=0.5
        with mock.patch("metrics.explain.summarize", return_value=fake):
            report = explain_summary(ROWS, n_boot=BOOT)
        self.assertTrue(any("口径可能已漂移" in w
                            for w in report["explanation"]["warnings"]))

    def test_no_audit_warning_when_consistent(self):
        report = explain_summary(ROWS, n_boot=BOOT)
        self.assertFalse(any("漂移" in w
                             for w in report["explanation"]["warnings"]))


class TestRenderMarkdown(unittest.TestCase):
    """渲染：分母、方向、CI、警告、拆解、复现信息齐全。"""

    @classmethod
    def setUpClass(cls):
        cls.md = render_markdown(
            explain_summary(ROWS, n_boot=BOOT)["explanation"])

    def test_table_and_denominators(self):
        self.assertIn("幽灵引用率", self.md)
        self.assertIn("1/2", self.md)    # 幽灵率分子/分母
        self.assertIn("2/12", self.md)   # SoV 分母不是 n
        self.assertIn("↓好", self.md)    # 幽灵率/平均位置方向
        self.assertIn("↑好", self.md)

    def test_caveats_sensitivity_components_present(self):
        self.assertIn("注意：", self.md)
        self.assertIn("敏感度：", self.md)
        self.assertIn("平均被引词数 40.0", self.md)  # PAWC 拆解
        self.assertIn("### 警告", self.md)            # 小样本必有警告段

    def test_reproducibility_footer(self):
        self.assertIn("seed=20261124", self.md)
        self.assertIn("boot=200", self.md)
        self.assertIn("CI 是否重叠", self.md)  # 两期比较纪律


if __name__ == "__main__":
    unittest.main()
