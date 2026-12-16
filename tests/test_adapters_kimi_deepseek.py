"""Synthetic fixtures for the Kimi/DeepSeek normalization adapters.

All brands, answers and URLs are invented. Expected values are
hand-computed from the coding rules; no network, no real API.
"""

import csv
import tempfile
import unittest
from pathlib import Path

from metrics.adapters import BrandConfig, Citation, RawRun, normalize_batch
from metrics.adapters.deepseek import extract_raw as deepseek_extract
from metrics.adapters.kimi import extract_raw as kimi_extract
from metrics.adapters.normalize import (
    CSV_COLUMNS,
    NormalizedRun,
    QuarantinedRun,
    count_cited_units,
    normalize_run,
    write_csv,
)

CONFIG = BrandConfig(
    canonical="示例品牌",
    aliases=("ExampleBrand",),
    owned_domains=("example.com",),
    competitors={"竞品甲": (), "竞品乙": ()},
    alias_table_version="aliases-test-v1",
)


def make_raw(**overrides):
    fields = {
        "engine": "kimi-api-zh",
        "prompt_id": "Q01",
        "body": "示例品牌不错。",
        "model_version": "test-model-1",
        "search_mode": "on",
    }
    fields.update(overrides)
    return RawRun(**fields)


class NormalizeRunTest(unittest.TestCase):
    def test_01_mention_and_citation(self):
        outcome = normalize_run(
            make_raw(
                body="竞品甲也不错，但我推荐示例品牌，性能稳定。",
                citations=[
                    Citation(
                        url="https://www.example.com/review",
                        attributed_text="示例品牌性能稳定",
                    ),
                    Citation(url="https://zhuanlan.zhihu.com/p/1"),
                ],
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        row = outcome.row
        self.assertEqual(row["brand_mentioned"], 1)
        self.assertEqual(row["position"], 2)  # 竞品甲 first, 示例品牌 second
        self.assertEqual(row["all_brand_mentions"], 2)
        self.assertEqual(row["recommended"], 1)
        self.assertEqual(row["brand_cited"], 1)
        self.assertEqual(row["total_citations"], 2)
        self.assertEqual(row["cited_words"], 8)  # 示例品牌性能稳定 = 8 Han chars
        self.assertIn("zhihu", outcome.sidecar["citation_platforms"])

    def test_02_ghost_citation(self):
        outcome = normalize_run(
            make_raw(
                body="这款产品性能稳定，值得考虑。",
                citations=[Citation(url="https://example.com/a")],
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["brand_mentioned"], 0)
        self.assertIsNone(outcome.row["position"])
        self.assertEqual(outcome.row["brand_cited"], 1)

    def test_03_mention_without_citation(self):
        outcome = normalize_run(make_raw(body="示例品牌和竞品乙都可以。"), CONFIG)
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["brand_mentioned"], 1)
        self.assertEqual(outcome.row["position"], 1)
        self.assertEqual(outcome.row["brand_cited"], 0)
        self.assertEqual(outcome.row["cited_words"], 0)
        self.assertEqual(outcome.row["total_citations"], 0)

    def test_04_no_citation_mode_b2_not_applicable(self):
        outcome = normalize_run(
            make_raw(engine="deepseek-api-zh", search_mode="off"),
            CONFIG,
            citation_mode="none",
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertFalse(outcome.sidecar["b2_applicable"])
        self.assertEqual(
            outcome.sidecar["b2_status"], "not_applicable_no_citation_mode"
        )

    def test_05_same_url_multiple_footnotes_deduped(self):
        outcome = normalize_run(
            make_raw(
                citations=[
                    Citation(url="https://example.com/a?utm_source=x#s1"),
                    Citation(url="https://EXAMPLE.com/a/"),
                    Citation(url="https://example.com/a?utm_medium=y"),
                ]
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["total_citations"], 1)
        self.assertEqual(outcome.row["brand_cited"], 1)

    def test_06_alias_mention(self):
        outcome = normalize_run(
            make_raw(body="ExampleBrand is a solid pick, 竞品甲也行。"), CONFIG
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["brand_mentioned"], 1)
        self.assertEqual(outcome.row["position"], 1)
        self.assertEqual(outcome.row["all_brand_mentions"], 2)

    def test_07_reasoning_only_mention_not_counted(self):
        outcome = normalize_run(
            make_raw(
                engine="deepseek-web-zh-thinking",
                body="这款产品不错。",
                reasoning="先想想示例品牌和竞品甲谁更好。",
                thinking_mode="on",
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["brand_mentioned"], 0)
        self.assertEqual(outcome.row["all_brand_mentions"], 0)

    def test_08_negated_and_conditional_recommendation(self):
        negated = normalize_run(make_raw(body="不推荐示例品牌，售后太差。"), CONFIG)
        conditional = normalize_run(
            make_raw(body="预算充足可选示例品牌。"), CONFIG
        )
        for outcome in (negated, conditional):
            self.assertIsInstance(outcome, NormalizedRun)
            self.assertEqual(outcome.row["brand_mentioned"], 1)
            self.assertEqual(outcome.row["recommended"], 0)

    def test_09_chinese_cited_words_unit(self):
        # 5 Han chars (示例品牌款) + 2 Latin/digit tokens (Pro, 2026).
        self.assertEqual(count_cited_units("示例品牌 Pro 2026 款"), 7)

    def test_09b_cited_without_span_pawc_not_computable(self):
        outcome = normalize_run(
            make_raw(citations=[Citation(url="https://example.com/a")]), CONFIG
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["cited_words"], 0)  # never estimated
        self.assertFalse(outcome.sidecar["pawc_computable"])

    def test_10_invalid_runs_quarantined(self):
        result = normalize_batch(
            [
                make_raw(body=""),
                make_raw(status="truncated", body="示例品牌"),
                make_raw(status="refused", body="抱歉，我无法回答。"),
                make_raw(body="示例品牌不错。"),
            ],
            CONFIG,
        )
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(len(result.quarantined), 3)

    def test_11_model_version_change_requires_new_face(self):
        outcome = normalize_run(
            make_raw(model_version="test-model-2"),
            CONFIG,
            expected_model_version="test-model-1",
        )
        self.assertIsInstance(outcome, QuarantinedRun)
        self.assertIn(
            "model_version_changed_new_face_required", outcome.reasons
        )

    def test_unregistered_face_quarantined(self):
        outcome = normalize_run(make_raw(engine="kimi"), CONFIG)
        self.assertIsInstance(outcome, QuarantinedRun)
        self.assertIn("unregistered_engine_face", outcome.reasons)

    def test_recommended_without_mention_quarantined(self):
        outcome = normalize_run(
            make_raw(
                body="这款产品不错。",
                coding={"recommended": 1, "coder": "alice"},
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, QuarantinedRun)
        self.assertIn("recommended_without_mention", outcome.reasons)

    def test_human_coding_overrides_heuristic(self):
        outcome = normalize_run(
            make_raw(
                body="示例品牌进入候选名单，与竞品甲对比。",
                coding={"recommended": 0, "shortlisted": 1, "coder": "alice"},
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["shortlisted"], 1)
        self.assertEqual(outcome.sidecar["coder"], "alice")

    def test_reference_tail_is_not_a_mention(self):
        outcome = normalize_run(
            make_raw(
                body="这款产品不错。\n\n参考资料：\n示例品牌官网 https://example.com",
                citations=[Citation(url="https://example.com")],
            ),
            CONFIG,
        )
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["brand_mentioned"], 0)  # ghost citation
        self.assertEqual(outcome.row["brand_cited"], 1)
        self.assertTrue(outcome.sidecar["reference_tail_stripped"])


class ExtractTest(unittest.TestCase):
    def test_kimi_archived_payload(self):
        raw = kimi_extract(
            {
                "model": "kimi-test",
                "choices": [
                    {
                        "message": {
                            "content": "推荐示例品牌。",
                            "citations": [
                                {
                                    "url": "https://example.com/a",
                                    "attributed_text": "示例品牌",
                                }
                            ],
                        }
                    }
                ],
            },
            surface="api",
            prompt_id="Q01",
            search_mode="on",
        )
        self.assertEqual(raw.engine, "kimi-api-zh")
        self.assertEqual(raw.model_version, "kimi-test")
        outcome = normalize_run(raw, CONFIG)
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["recommended"], 1)
        self.assertEqual(outcome.row["cited_words"], 4)

    def test_deepseek_reasoning_separated(self):
        raw = deepseek_extract(
            {
                "model": "deepseek-test",
                "choices": [
                    {
                        "message": {
                            "content": "示例品牌不错。",
                            "reasoning_content": "竞品甲和竞品乙也考虑过。",
                        }
                    }
                ],
            },
            surface="web",
            prompt_id="Q01",
            mode_suffix="thinking",
        )
        self.assertEqual(raw.engine, "deepseek-web-zh-thinking")
        self.assertEqual(raw.thinking_mode, "on")
        outcome = normalize_run(raw, CONFIG)
        self.assertIsInstance(outcome, NormalizedRun)
        self.assertEqual(outcome.row["all_brand_mentions"], 1)
        self.assertEqual(outcome.row["position"], 1)


class CsvWriteTest(unittest.TestCase):
    def test_header_order_and_empty_position(self):
        result = normalize_batch(
            [
                make_raw(
                    body="这款产品不错。",
                    citations=[Citation(url="https://example.com/a")],
                )
            ],
            CONFIG,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runs.csv"
            write_csv(result.rows, path)
            with open(path, encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, list(CSV_COLUMNS))
                rows = list(reader)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position"], "")  # ghost: position empty
        self.assertEqual(rows[0]["brand_cited"], "1")


if __name__ == "__main__":
    unittest.main()
