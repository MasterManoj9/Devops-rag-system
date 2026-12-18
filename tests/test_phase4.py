from contextlib import chdir
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import faiss
import numpy as np

from src import main
from src.monitoring import metrics
from src.parsing.treesitter_parser import extract_multilang_chunks as parse
from src.rag.setup_rag import search_index
from src.rag.incremental_index import sync_incremental_index
from src.review.reviewer import generate_pr_review


class Phase4(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "index"

    def sync(self):
        return sync_incremental_index(self.root, parse, index_dir=self.out)

    def test_languages(self):
        for suffix, source, names in [
            ("py", "async def f(): pass\nbad = ", ["f"]),
            ("js", "class A { f(){} }", ["A", "f"]),
            ("ts", "function f(a: string) { return a }", ["f"]),
            ("tsx", "const View = () => <div/>", ["View"]),
        ]:
            path = self.root / ("module." + suffix)
            path.write_text("\n" + source, encoding="utf-8")
            chunks = parse(path, self.root)
            self.assertEqual([c["symbol"] for c in chunks], names)
            self.assertEqual(chunks[0]["start_line"], 2)

    @patch("src.rag.setup_rag.embedding_model")
    def test_incremental(self, model):
        a, b = self.root / "a.py", self.root / "b.ts"
        a.write_text("def a(): return b()")
        b.write_text("function b() { return 1 }")
        encode = model.return_value.encode
        encode.side_effect = [np.eye(2), [[0.5, 0.5]]]
        self.assertEqual(self.sync(), (2, 2))
        self.assertEqual(self.sync(), (0, 2))
        self.assertEqual(encode.call_count, 1)
        a.write_text("def a(): return c()")
        self.assertEqual(self.sync(), (1, 2))
        self.assertEqual(len(encode.call_args.args[0]), 1)
        idx = faiss.read_index(str(self.out / "codebase.faiss"))
        np.testing.assert_equal(idx.reconstruct(0), [0, 1])
        self.assertEqual(list(json.loads((self.out / "call_graph.json").read_text())), ["c"])
        b.unlink()
        self.assertEqual(self.sync(), (0, 1))
        a.unlink()
        self.assertEqual(self.sync(), (0, 0))
        self.assertEqual(encode.call_count, 2)
        self.assertEqual(json.loads((self.out / "call_graph.json").read_text()), {})

    @patch("src.review.reviewer.requests.post")
    def test_backends(self, post):
        answer = {"content": '{"comments":[]}'}
        with patch.dict(os.environ, {}, clear=True):
            post.return_value.json.return_value = {"message": answer}
            self.assertEqual(generate_pr_review([])["comments"], [])
            self.assertEqual(post.call_args.kwargs["json"]["model"], "qwen3:8b")
            os.environ.update(LLM_PROVIDER="openai_compat", LLM_MODEL="cloud",
                              LLM_BASE_URL="https://example.org/v1/", LLM_API_KEY="test")
            post.return_value.json.return_value = {"choices": [{"message": answer}]}
            generate_pr_review([])
            self.assertEqual(post.call_args.args[0], "https://example.org/v1/chat/completions")
            self.assertEqual(post.call_args.kwargs["json"]["model"], "cloud")
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer test")

    def test_feedback(self):
        log = self.out / "runs.jsonl"
        with patch.object(metrics, "LOG_PATH", log):
            for count in (1, None):
                metrics.log_review_run("a/b", 1, "test", 1.25, 2, 4, count, 0)
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual([r["approval_rate"] for r in rows], [0.25, None])

    @patch("src.rag.setup_rag.embedding_model")
    def test_warm_retrieval(self, model):
        (self.root / "example.js").write_text("function add() {}")
        model.return_value.encode.return_value = np.array([[1., 0.]])
        self.sync()
        expected = search_index("add", index_dir=self.out)
        model.reset_mock()
        self.sync()
        self.assertEqual(search_index("add", index_dir=self.out), expected)
        model.assert_not_called()

    @patch("src.rag.setup_rag.embedding_model")
    def test_recover_missing_index(self, model):
        (self.root / "example.js").write_text("function add() {}")
        model.return_value.encode.return_value = np.array([[1., 0.]])
        self.sync()
        (self.out / "codebase.faiss").unlink()
        self.assertEqual(self.sync(), (1, 1))

    def test_interactive_gate_and_metrics(self):
        source = self.root / "repo"
        source.mkdir()
        review = {"summary": "test", "comments": [{"issue": "a"}, {"issue": "b"}]}
        with (
            chdir(self.root),
            patch("sys.argv", ["review", "--repo", "x/y", "--pr", "5"]),
            patch.object(main, "sync_repo", return_value=source),
            patch.object(main, "get_pr_files", return_value=[]),
            patch.object(main, "generate_pr_review", return_value=review),
            patch("builtins.input", side_effect=["a", "s"]),
            patch("requests.post") as post,
        ):
            main.main()
            post.assert_not_called()
            row = json.loads(metrics.LOG_PATH.read_text())
            self.assertEqual(row["approved_comments"], 1)
            self.assertEqual(row["approval_rate"], 0.5)
            self.assertEqual(row["status"], "reviewed")

    @patch("src.review.reviewer.requests.post")
    def test_local_compat_schema(self, post):
        with patch.dict(os.environ, {"LLM_PROVIDER": "openai_compat",
                                    "LLM_BASE_URL": "http://localhost:11434/v1"}):
            post.return_value.json.return_value = {"choices": [{"message": {"content": "{}"}}]}
            with self.assertRaises(ValueError):
                generate_pr_review([])
            fmt = post.call_args.kwargs["json"]["response_format"]
            self.assertIn("comments", fmt["json_schema"]["schema"]["required"])
