import unittest

from metrics.adapters.doubao import (
    BrandConfig, QuarantineError, count_cited_words, normalize_batch,
    normalize_doubao_run,
)

CONFIG = BrandConfig(
    target_brand_id="negency",
    aliases={
        "negency": ["Negency", "熵宜"],
        "rival": ["RivalCo", "对手公司"],
    },
    owned_domains=["negency.com"],
    verified_platform_accounts=[("wechat_mp", "negency-official")],
    alias_table_version="alias-v1",
    coding_rule_version="coding-v1",
)


def raw(**overrides):
    base = {
        "engine": "doubao-web-zh",
        "prompt_id": "zh-001",
        "body_text": "可以考虑 RivalCo，也可以考虑熵宜（Negency）。",
        "citations": [{"url": "https://www.negency.com/report?utm_source=x"}],
        "cited_segments": ["熵宜提供 GEO 诊断服务"],
        "recommended": False,
        "shortlisted": True,
    }
    base.update(overrides)
    return base


class DoubaoAdapterTest(unittest.TestCase):
    def test_mention_and_citation(self):  # fixture 1 + 6 (alias hit)
        row = normalize_doubao_run(raw(), CONFIG).csv_row()
        self.assertEqual(
            (row["brand_mentioned"], row["brand_cited"], row["position"],
             row["all_brand_mentions"], row["total_citations"]),
            (1, 1, 2, 2, 1),
        )

    def test_ghost_citation(self):  # fixture 2: cited, not mentioned
        run = normalize_doubao_run(
            raw(body_text="只提到 RivalCo。", shortlisted=False), CONFIG)
        self.assertEqual(
            (run.brand_mentioned, run.brand_cited, run.position), (0, 1, None))

    def test_mention_without_citation(self):  # fixture 3
        run = normalize_doubao_run(
            raw(citations=[{"url": "https://example.com/a"}],
                cited_segments=None), CONFIG)
        self.assertEqual((run.brand_cited, run.cited_words), (0, 0))

    def test_no_citation_mode(self):  # fixture 4
        run = normalize_doubao_run(
            raw(citations=[], cited_segments=None), CONFIG)
        self.assertEqual(run.total_citations, 0)
        self.assertEqual(run.sidecar()["citation_mode"], "none")

    def test_duplicate_url_deduped(self):  # fixture 5
        run = normalize_doubao_run(raw(citations=[
            {"url": "https://negency.com/a?utm_medium=m#top"},
            {"url": "https://negency.com/a/"},
        ]), CONFIG)
        self.assertEqual(run.total_citations, 1)

    def test_thinking_only_mention_ignored(self):  # fixture 7
        run = normalize_doubao_run(raw(
            body_text="只提到 RivalCo。",
            thinking_text="内部思考提到熵宜",
            citations=[], cited_segments=None, shortlisted=False), CONFIG)
        self.assertEqual(run.brand_mentioned, 0)

    def test_negated_recommendation_is_coder_call(self):  # fixture 8
        # Adapter never infers recommendation; coder codes negation as 0,
        # and a missing judgement quarantines instead of guessing.
        run = normalize_doubao_run(raw(recommended=False), CONFIG)
        self.assertEqual(run.recommended, 0)
        bad = raw()
        del bad["recommended"]
        with self.assertRaises(QuarantineError):
            normalize_doubao_run(bad, CONFIG)

    def test_chinese_cited_words(self):  # fixture 9
        # 4 Han + "GEO" + "2026" = 6
        self.assertEqual(count_cited_words(["熵宜提供 GEO 2026"]), 6)

    def test_invalid_run_quarantined(self):  # fixture 10
        rows, _, quarantined = normalize_batch(
            [raw(status="refused")], CONFIG)
        self.assertEqual(rows, [])
        self.assertEqual(quarantined[0]["reason"], "invalid_run:refused")

    def test_unmappable_cited_words_quarantined(self):  # section 6.2
        with self.assertRaises(QuarantineError) as ctx:
            normalize_doubao_run(raw(cited_segments=None), CONFIG)
        self.assertEqual(ctx.exception.reason, "cited_words_unmappable")

    def test_lookalike_domain_not_owned(self):
        run = normalize_doubao_run(raw(
            citations=[{"url": "https://negency.com.evil.example/a"}],
            cited_segments=None), CONFIG)
        self.assertEqual(run.brand_cited, 0)

    def test_unregistered_engine_quarantined(self):
        with self.assertRaises(QuarantineError):
            normalize_doubao_run(raw(engine="doubao"), CONFIG)


if __name__ == "__main__":
    unittest.main()
