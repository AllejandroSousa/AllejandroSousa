import hashlib
from json import dumps
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from lxml import etree


SCRIPT = Path(__file__).resolve().parents[1] / "today.py"
ENV = {"ACCESS_TOKEN": "test-token", "USER_NAME": "test-owner"}
REPO = "test-owner/test-repo"
REPO_HASH = hashlib.sha256(REPO.encode()).hexdigest()
GOOD_CACHE_ROW = f"{REPO_HASH} 1 1 11 0\n"
BADGES = ("dark_mode.svg", "light_mode.svg")
ERROR = {"message": "Could not resolve commit history"}


class StatsUpdateTest(unittest.TestCase):
    def run_update(self, history_response, *, rebuild_cache=False, empty_repo=False, listing_error=False):
        def post(url, *, json, headers):
            query = json["query"]
            if "history(first:" in query:
                body = history_response
            elif "repositories(first: 60" in query:
                branch = None if empty_repo else {"target": {"history": {"totalCount": 2}}}
                edges = [{"node": {"nameWithOwner": REPO, "defaultBranchRef": branch}}]
                if rebuild_cache:
                    edges.append({"node": {"nameWithOwner": "test-owner/another-repo", "defaultBranchRef": None}})
                body = {"data": {"user": {"repositories": {
                    "edges": edges, "pageInfo": {"hasNextPage": False},
                }}}}
                if listing_error:
                    body["errors"] = [ERROR]
            elif "repositories(first: 100" in query:
                body = {"data": {"user": {"repositories": {"edges": [], "totalCount": 1}}}}
            elif "followers" in query:
                body = {"data": {"user": {"followers": {"totalCount": 0}}}}
            elif "user(login:" in query:
                body = {"data": {"user": {"id": "test-id"}}}
            else:
                self.fail(f"Unexpected query: {query}")
            return Mock(status_code=200, json=Mock(return_value=body), text=dumps(body))

        with TemporaryDirectory() as tmp_dir:
            workspace = Path(tmp_dir)
            cache_dir = workspace / "cache"
            cache_dir.mkdir()
            user_hash = hashlib.sha256(ENV["USER_NAME"].encode()).hexdigest()
            cache_file = cache_dir / f"{user_hash}.txt"
            cache_file.write_text("# cache\n" * 7 + GOOD_CACHE_ROW)
            for badge in BADGES:
                (workspace / badge).write_text(
                    '<svg><text id="loc_data">11</text><text id="commit_data">1</text></svg>'
                )

            original_dir = Path.cwd()
            error = None
            try:
                os.chdir(workspace)
                with patch.dict(os.environ, ENV), patch("requests.post", side_effect=post), patch("builtins.print"):
                    try:
                        runpy.run_path(str(SCRIPT), run_name="__main__")
                    except Exception as exc:
                        error = exc
            finally:
                os.chdir(original_dir)

            cache_rows = cache_file.read_text().splitlines(keepends=True)[7:]
            badge_stats = []
            for badge in BADGES:
                root = etree.parse(str(workspace / badge))
                badge_stats.append(tuple(root.find(f".//*[@id='{key}']").text for key in ("loc_data", "commit_data")))
            return cache_rows, badge_stats, error

    def test_graphql_history_error_preserves_cache_and_badges(self):
        for data in (None, {"repository": {"defaultBranchRef": None}}):
            for rebuild_cache in (False, True):
                with self.subTest(data=data, rebuild_cache=rebuild_cache):
                    cache_rows, badge_stats, error = self.run_update(
                        {"data": data, "errors": [ERROR]}, rebuild_cache=rebuild_cache,
                    )
                    self.assertEqual((cache_rows, badge_stats), ([GOOD_CACHE_ROW], [("11", "1")] * 2))
                    self.assertIsNotNone(error)
                    self.assertIn(ERROR["message"], str(error))

    def test_empty_repo_without_graphql_errors_still_counts_as_zero(self):
        cache_rows, badge_stats, error = self.run_update(None, empty_repo=True)
        self.assertIsNone(error)
        self.assertEqual((cache_rows, badge_stats), ([f"{REPO_HASH} 0 0 0 0\n"], [("0", "0")] * 2))

    def test_graphql_listing_error_with_null_branch_preserves_cache_and_badges(self):
        cache_rows, badge_stats, error = self.run_update(None, empty_repo=True, listing_error=True)
        self.assertEqual((cache_rows, badge_stats), ([GOOD_CACHE_ROW], [("11", "1")] * 2))
        self.assertIsNotNone(error)
        self.assertIn(ERROR["message"], str(error))
