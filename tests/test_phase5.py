import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.eval.evaluate_rag import evaluate
from src.integrations.github_publisher import publish_pr_review
from src.parsing.impact_scorer import score_pr_impact
from src.rag.hybrid_search import hybrid_search
from src.rag.pr_context import extract_changed_lines
from src.review.approval import human_approval_gate
from src.review.reviewer import generate_pr_review


class Phase5(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rows = [{"file_path": "f.py", "symbol": name, "start_line": i,
                      "code": "return ERR_413" if i == 2 else "pass"}
                     for i, name in enumerate(["a1", "a2", "some_function", "a4", "a5"])]
        (self.root / "metadata.json").write_text(json.dumps(self.rows))

    @patch("src.rag.hybrid_search.search_index")
    def test_rrf(self, dense):
        dense.return_value = self.rows[:3]
        results = hybrid_search("ERR_413", index_dir=self.root)
        self.assertEqual(results[0]["symbol"], "some_function")
        self.assertEqual(results[0]["rrf_score"], round(1/63 + 1/61, 5))
        self.assertEqual(len(results), 3)
        self.assertEqual(hybrid_search("unknown", index_dir=self.root)[0]["symbol"], "a1")
        dense.return_value = self.rows[:1]
        self.assertEqual(hybrid_search("some_function", k=1, index_dir=self.root)[0]["symbol"],
                         "some_function")
        (self.root / "metadata.json").write_text("[]")
        self.assertEqual(hybrid_search("some_function", index_dir=self.root), [])

    def test_changed_lines(self):
        patch_text = "@@ -7,3 +7,3 @@\n context\n-old\n+new\n more\n@@ -21 +20,0 @@\n-gone"
        self.assertEqual(extract_changed_lines(patch_text), {8, 21})

    def test_thresholds(self):
        for count, level in [(11, "LOW"), (12, "MEDIUM"), (30, "HIGH"), (80, "CRITICAL")]:
            impact = score_pr_impact([{"impact_analysis": [{"total_calls": count}]}])
            self.assertEqual(impact["risk_level"], level)
            self.assertEqual(impact["impact_score"], min(count, 50) / 2)
            self.assertEqual(impact["require_manual_approval"], count >= 30)

    def test_graph_deduplication(self):
        ctx = {"filename": "auth.py", "impact_analysis": [
            {"symbol": "login", "total_calls": 2, "dependent_files": ["a", "b"]}]}
        self.assertEqual(score_pr_impact([ctx, ctx])["impact_score"], 10)

    def test_senior_review(self):
        impact = score_pr_impact([{"filename": name} for name in ("api", "auth", "db")])
        review = {"impact": impact, "comments": []}
        path = self.root / "pr_7_approved.json"
        with patch.dict("os.environ", {"REVIEWER_TOKEN": ""}), patch("src.review.approval.getpass", return_value=""):
            self.assertIsNone(human_approval_gate(review, 7, self.root))
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            publish_pr_review("x/y", 7, self.root / "pr_7_draft.json", dry_run=False)
        with patch("builtins.input", return_value="Example Reviewer"):
            human_approval_gate(review, 7, self.root)
        audit = json.loads(path.read_text())
        self.assertEqual(audit["impact"], impact)
        self.assertEqual(audit["senior_reviewer"], "Example Reviewer")

    @patch.dict("os.environ", {"LLM_PROVIDER": "ollama"})
    @patch("src.review.reviewer.requests.post")
    def test_prompt(self, post):
        post.return_value.json.return_value = {"message": {"content": '{"comments":[]}'}}
        generate_pr_review([], impact={"risk_level": "HIGH"})
        self.assertIn('"risk_level": "HIGH"', post.call_args.kwargs["json"]["messages"][1]["content"])

    def test_metrics(self):
        rows = [{"symbol": "f", "file_path": p} for p in ("test.py", "src/flask/app.py")]
        cases = [("first", "f", "app.py"), ("second", "g", "app.py")]
        self.assertEqual(evaluate(lambda q, k: rows, cases=cases), {"hit_at_k": .5, "mrr": .25})
