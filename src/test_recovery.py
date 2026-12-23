"""Regression tests with synthetic responses and an isolated data directory."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import extract as e
from fixture import Page

BASE = "https://api.github.com/repos/demo/test"
NEXT = "https://api.github.com/repositories/42/issues?after=opaque%3D&page=1002"


def issue(number, date):
    return dict(number=number, title="test", state="open", created_at=date, updated_at=date)


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = patch.multiple(e, DATA=root, SECRET=root)
        paths.start()
        self.addCleanup(paths.stop)
        (root / "github.txt").write_text("demo")
        e.checkpoint(root / "plan.json", [dict(name="demo/test", since=None)])
        self.folder = root / "demo@test"
        self.folder.mkdir()
        self.marker = self.folder / "state.json"
        self.state = dict(id=42, pages={"commits": 0}, since=None,
                          cutoff="2026-01-04T00:00:00Z", resume={"issues": 1})
        e.checkpoint(self.marker, self.state)
        self.first = self.folder / "issues0.json"
        e.checkpoint(self.first, [e.normalize("issues", issue(1, "2026-01-01T00:00:00Z"))])

    def test_interruption_and_restart(self):
        old = self.first.read_bytes()
        e.checkpoint(self.folder / "issues1.json", [e.normalize("issues", issue(2, "2026-01-02T00:00:00Z"))])
        (self.folder / "issues2.json").write_text("[")
        page = Page([issue(1, "2026-01-01T00:00:00Z"), issue(3, "2026-01-02T00:00:00Z")])
        page.links = {"next": {"url": NEXT}}
        meta = Page(dict(id=42, size=10))
        with patch.object(e, "get", side_effect=[meta, page, TimeoutError]) as get:
            with self.assertRaises(TimeoutError):
                e.extract()
            params = get.call_args_list[1].args[2]
            self.assertNotIn("page", params)
            self.assertEqual(params["since"], "2026-01-01T23:59:59+00:00")
        self.assertEqual(json.loads(self.marker.read_text())["next"]["issues"], NEXT)
        with patch.object(e, "get", side_effect=[meta, Page([issue(4,"2026-01-03T00:00:00Z")])]) as get:
            e.extract()
            self.assertEqual(get.call_args.args[1:], (NEXT, {}))
        self.assertEqual(self.first.read_bytes(), old)
        self.assertEqual(json.loads(self.marker.read_text())["pages"]["issues"], 4)
        self.assertEqual([json.loads((self.folder / f"issues{i}.json").read_text())[0][2]
                          for i in range(4)], [1, 2, 3, 4])

    def test_reject_unrelated_link(self):
        for url in ("https://example.org/repos/demo/test/issues", BASE + "/commits"):
            with self.assertRaises(ValueError):
                e.continuation(url, BASE, 42, "issues")

    def test_legacy_commits(self):
        params = {}
        self.state["resume"] = {"commits": 1500}
        self.assertEqual(e.recover(self.folder, self.state, "commits", params), (1500, None))
        self.assertEqual(params["page"], 1499)

    def test_empty_legacy_page(self):
        e.checkpoint(self.first, [])
        params = {}
        self.assertEqual(e.recover(self.folder, self.state, "issues", params), (1, None))
        self.assertNotIn("since", params)


if __name__ == "__main__":
    unittest.main()
