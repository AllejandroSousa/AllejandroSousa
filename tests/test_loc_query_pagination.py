import os
import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch


class LocQueryPaginationTest(unittest.TestCase):
    def test_repeat_call_does_not_count_first_page_twice(self):
        owner_id = {"id": "mock-owner"}
        with patch.dict(os.environ, {"ACCESS_TOKEN": "unused", "USER_NAME": "mock"}):
            loc_query = runpy.run_module("today", init_globals={"OWNER_ID": owner_id})["loc_query"]

        cache_root = TemporaryDirectory()
        self.addCleanup(cache_root.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        Path(cache_root.name, "cache").mkdir()
        os.chdir(cache_root.name)

        repositories = [
            {"node": {
                "nameWithOwner": f"mock/repo-{index}",
                "defaultBranchRef": {"target": {"oid": f"{index:040x}", "history": {"totalCount": 1}}},
            }}
            for index in range(61)
        ]
        pages = {
            None: {"edges": repositories[:60], "pageInfo": {"hasNextPage": True, "endCursor": "page-2"}},
            "page-2": {"edges": repositories[60:], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        }
        history = {
            "edges": [
                {"node": {"author": {"user": owner_id}, "additions": 1, "deletions": 1}},
            ],
            "pageInfo": {"hasNextPage": False},
        }

        def post_graphql(url, *, json, headers, timeout):
            variables = json["variables"]
            if "repo_name" in variables:
                data = {"repository": {"defaultBranchRef": {"target": {"history": history}}}}
            else:
                data = {"user": {"repositories": pages[variables["cursor"]]}}
            response = Mock(status_code=200)
            response.json.return_value = {"data": data}
            return response

        with patch("requests.post", side_effect=post_graphql):
            self.assertEqual(loc_query(["OWNER"]), [61, 61, 0, False])
            self.assertEqual(loc_query(["OWNER"]), [61, 61, 0, True])


if __name__ == "__main__":
    unittest.main()
