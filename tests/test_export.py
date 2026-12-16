"""Export rendering tests: fixtures mirror run_audit()/summarize() output."""

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from audit_engine import audit as audit_module
from audit_engine.export import render_audit
from metrics.export import render_metrics
from metrics.metrics import main as metrics_main


def audit_fixture():
    check = {
        "id": "robots_exists", "label_zh": "robots.txt 存在",
        "label_en": "robots.txt present", "status": "fail",
        "detail": '未找到, 含"引号"与|管道\n第二行',
        "detail_en": "No robots.txt found",
    }
    ok = {
        "id": "https_enabled", "label_zh": "HTTPS", "label_en": "HTTPS enabled",
        "status": "pass", "detail": "=2+2 公式注入样本", "detail_en": "Served over HTTPS",
    }
    return {
        "domain": "example.com", "total_score": 42,
        "categories": {
            "robots_access": {"label_zh": "机器人可达性", "label_en": "Bot accessibility",
                              "score": 0, "checks": [check]},
            "performance_basics": {"label_zh": "性能与基础", "label_en": "Performance & basics",
                                   "score": 100, "checks": [ok]},
        },
        "top_issues": [{**check, "category": "robots_access"}],
        "fetched_at": "2026-12-16T00:00:00+00:00",
    }


def metrics_fixture(engine="chatgpt"):
    metric = {"value": 0.5, "n": 10, "ci95": [0.2, 0.8]}
    empty = {"value": None, "n": 0, "ci95": [None, None]}
    return {
        "engine": engine, "n_runs": 10, "n_prompts": 5, "engines": [engine],
        "b1_mention_rate": metric, "b1_share_of_voice": metric,
        "b2_citation_share": metric, "b2_ghost_citation_rate": empty,
        "b3_note": "引用影响需逐句影响分；见 STANDARD.md B3。",
        "b4_pawc": {"value": 12.3456, "n": 4, "ci95": [1.0, 20.0]},
        "b4_mean_position": metric, "b4_top3_rate": metric,
        "b4_recommendation_rate": metric, "b4_shortlist_rate": metric,
    }


class AuditExportTests(unittest.TestCase):
    def test_json_roundtrip_unchanged(self):
        result = audit_fixture()
        self.assertEqual(json.loads(render_audit(result)), result)
        self.assertIn("机器人可达性", render_audit(result))  # ensure_ascii=False

    def test_csv_long_table_and_quoting(self):
        rows = list(csv.DictReader(io.StringIO(render_audit(audit_fixture(), "csv"))))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["check_id"], "robots_exists")
        self.assertEqual(rows[0]["detail"], '未找到, 含"引号"与|管道\n第二行')
        self.assertEqual((rows[0]["is_top_issue"], rows[0]["top_issue_rank"]), ("1", "1"))
        self.assertEqual(rows[1]["is_top_issue"], "0")
        self.assertEqual(rows[1]["detail"], "'=2+2 公式注入样本")  # formula-injection guard

    def test_csv_unreachable_site_one_error_row(self):
        result = {"domain": "down.example", "total_score": None,
                  "error": "无法访问该站点（连接超时）", "error_en": "The site could not be reached",
                  "categories": {}, "top_issues": [], "fetched_at": "2026-12-16T00:00:00+00:00"}
        rows = list(csv.DictReader(io.StringIO(render_audit(result, "csv"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["status"], rows[0]["total_score"]), ("error", ""))

    def test_markdown_zh_en_and_escaping(self):
        md = render_audit(audit_fixture(), "md")
        self.assertIn("**42 / 100**", md)
        self.assertIn("\\|管道<br>第二行", md)
        md_en = render_audit(audit_fixture(), "markdown", lang="en")
        self.assertIn("Bot accessibility", md_en)
        self.assertIn("No robots.txt found", md_en)

    def test_markdown_unreachable_and_zero_score(self):
        down = {"domain": "down.example", "total_score": None, "error": "无法访问",
                "error_en": "Unreachable", "categories": {}, "top_issues": [],
                "fetched_at": "2026-12-16T00:00:00+00:00"}
        self.assertIn("无法访问", render_audit(down, "md"))
        zero = {**audit_fixture(), "total_score": 0}
        self.assertIn("**0 / 100**", render_audit(zero, "md"))  # 0 is not an error

    def test_invalid_format_and_lang(self):
        with self.assertRaises(ValueError):
            render_audit(audit_fixture(), "xml")
        with self.assertRaises(ValueError):
            render_audit(audit_fixture(), "md", lang="fr")

    def test_cli_format_and_output_file(self):
        with mock.patch.object(audit_module, "run_audit", return_value=audit_fixture()):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(audit_module.main(["example.com", "--format", "csv"]), 0)
            self.assertTrue(buffer.getvalue().startswith("domain,fetched_at,total_score,"))
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "report.md"
                self.assertEqual(
                    audit_module.main(["example.com", "--format", "md", "--output", str(path)]), 0)
                self.assertIn("42 / 100", path.read_text(encoding="utf-8"))


class MetricsExportTests(unittest.TestCase):
    def test_json_roundtrip_unchanged(self):
        report = metrics_fixture()
        self.assertEqual(json.loads(render_metrics(report)), report)

    def test_csv_single_engine(self):
        rows = list(csv.DictReader(io.StringIO(render_metrics(metrics_fixture(), "csv"))))
        self.assertEqual(len(rows), 10)  # 9 metrics + b3 note row
        self.assertEqual(rows[0]["metric"], "b1_mention_rate")
        ghost = next(r for r in rows if r["metric"] == "b2_ghost_citation_rate")
        self.assertEqual((ghost["value"], ghost["ci95_low"]), ("", ""))
        self.assertEqual(rows[-1]["metric"], "b3_citation_influence")
        self.assertIn("STANDARD.md B3", rows[-1]["note"])

    def test_csv_by_engine_stacks_rows(self):
        report = {"chatgpt": metrics_fixture("chatgpt"),
                  "perplexity": metrics_fixture("perplexity")}
        rows = list(csv.DictReader(io.StringIO(render_metrics(report, "csv"))))
        self.assertEqual(len(rows), 20)
        self.assertEqual({r["engine"] for r in rows}, {"chatgpt", "perplexity"})

    def test_csv_empty_by_engine_header_only(self):
        text = render_metrics({}, "csv")
        self.assertEqual(len(text.strip().splitlines()), 1)

    def test_markdown_values_and_missing(self):
        md = render_metrics(metrics_fixture(), "md")
        self.assertIn("## chatgpt", md)
        self.assertIn("12.3456", md)
        self.assertIn("| — |", md)  # ghost rate has no value
        self.assertIn("STANDARD.md B3", md)
        self.assertIn("Mention rate", render_metrics(metrics_fixture(), "md", lang="en"))

    def test_cli_csv_end_to_end(self):
        header = ("run_id,engine,prompt_id,brand_mentioned,brand_cited,position,"
                  "recommended,shortlisted,cited_words,total_citations,all_brand_mentions\n")
        body = "r1,chatgpt,Q01,1,1,1,1,1,50,4,3\nr2,chatgpt,Q02,0,0,,0,0,0,2,5\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runs.csv"
            path.write_text(header + body, encoding="utf-8")
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = metrics_main([str(path), "--format", "csv", "--boot", "10"])
            self.assertEqual(code, 0)
            rows = list(csv.DictReader(io.StringIO(buffer.getvalue())))
            mention = next(r for r in rows if r["metric"] == "b1_mention_rate")
            self.assertEqual(float(mention["value"]), 0.5)


if __name__ == "__main__":
    unittest.main()
