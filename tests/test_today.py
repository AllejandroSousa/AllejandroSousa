import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


TODAY = Path(__file__).resolve().parents[1] / "today.py"


class RepositoryStatsTests(unittest.TestCase):
    def setUp(self):
        tempdir = TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tempdir.name)
        Path("cache").mkdir()
        with patch.dict(os.environ, {"ACCESS_TOKEN": "test-token", "USER_NAME": "test-user"}):
            self.today = runpy.run_path(str(TODAY))

    def test_stars_include_repositories_after_first_page(self):
        pages = {
            None: self.repository_page(100, end_cursor="page-one", has_next_page=True),
            "page-one": self.repository_page(1, end_cursor="page-two", has_next_page=False),
        }

        def post(url, *, json, headers):
            return pages[json["variables"]["cursor"]]

        with patch("requests.post", side_effect=post) as request:
            stars = self.today["graph_repos_stars"]("stars", ["OWNER"])

        self.assertEqual(stars, 101)
        self.assertEqual(
            [request_call.kwargs["json"]["variables"] for request_call in request.call_args_list],
            [
                {"owner_affiliation": ["OWNER"], "login": "test-user", "cursor": None},
                {"owner_affiliation": ["OWNER"], "login": "test-user", "cursor": "page-one"},
            ],
        )

    def test_repository_count_uses_total_count_without_pagination(self):
        first_page = self.repository_page(100, end_cursor="page-one", has_next_page=True)
        with patch("requests.post", side_effect=[first_page]) as request:
            total = self.today["graph_repos_stars"]("repos", ["OWNER"])

        self.assertEqual(total, 101)
        self.assertEqual(request.call_count, 1)

    @staticmethod
    def repository_page(size, *, end_cursor, has_next_page):
        repositories = {
            "totalCount": 101,
            "edges": [{"node": {"stargazers": {"totalCount": 1}}} for _ in range(size)],
            "pageInfo": {"endCursor": end_cursor, "hasNextPage": has_next_page},
        }
        response = Mock(status_code=200)
        response.json.return_value = {"data": {"user": {"repositories": repositories}}}
        return response
