import hashlib
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

with patch.dict(os.environ, {"ACCESS_TOKEN": "not-a-real-token", "USER_NAME": "test-user"}):
    import today


class LocCacheTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        Path("cache").mkdir()
        self.owner_id = {"id": "test-user-id"}
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch.object(today, "OWNER_ID", self.owner_id, create=True))
        patches.enter_context(patch.dict(today.QUERY_COUNT))
        patches.enter_context(patch.object(today.requests, "post", side_effect=self.graphql))
        self.repositories = {}
        self.history_requests = []

    def graphql(self, url, *, json, headers, timeout):
        variables = json["variables"]
        if "repo_name" in variables:
            name = f"{variables['owner']}/{variables['repo_name']}"
            self.history_requests.append(name)
            oid, history = self.repositories[name]
            repository = {"defaultBranchRef": {"target": {"oid": oid, "history": history}}}
            data = {"repository": repository}
        else:
            edges = []
            for name, (oid, history) in self.repositories.items():
                target = {"history": {"totalCount": history["totalCount"]}}
                if "oid" in json["query"].split():
                    target["oid"] = oid
                edges.append({"node": {"nameWithOwner": name, "defaultBranchRef": {"target": target}}})
            data = {"user": {"repositories": {"edges": edges, "pageInfo": {"hasNextPage": False}}}}
        return Mock(status_code=200, **{"json.return_value": {"data": data}})

    def history(self, oid, *additions):
        edges = [
            {"node": {"author": {"user": self.owner_id}, "additions": count, "deletions": 0}}
            for count in additions
        ]
        return oid, {"totalCount": len(edges), "edges": edges, "pageInfo": {"hasNextPage": False}}

    def stats(self):
        result = today.loc_query(["OWNER"], comment_size=1)
        return result[2], today.commit_counter(comment_size=1)

    def test_refreshes_when_a_repository_is_replaced_without_changing_repo_count(self):
        self.repositories = {"test-user/old": self.history("a" * 40, 6, 10)}
        self.assertEqual(self.stats(), (16, 2))

        self.repositories = {"test-user/new": self.history("b" * 40, 6, 10, 90)}
        self.assertEqual(self.stats(), (106, 3), "net LOC and authored commits after repo swap")
        self.assertEqual(self.history_requests, ["test-user/old", "test-user/new"])

    def test_refreshes_when_history_is_rewritten_without_changing_commit_count(self):
        name = "test-user/repo"
        self.repositories = {name: self.history("a" * 40, 6, 10)}
        self.assertEqual(self.stats(), (16, 2))

        oid = "b" * 40
        self.repositories = {name: self.history(oid, 6, 100)}
        self.assertEqual(self.stats(), (106, 2), "net LOC and authored commits after history rewrite")
        self.assertEqual(self.stats(), (106, 2))
        self.assertEqual(self.history_requests, [name, name])
        cache_path, = Path("cache").glob("*.txt")
        _, row = cache_path.read_text().splitlines()
        self.assertEqual(row.split()[-1], hashlib.sha256(oid.encode("utf-8")).hexdigest())

    def test_reuses_unchanged_repository_when_listing_order_changes(self):
        kept = "test-user/kept"
        old = "test-user/old"
        new = "test-user/new"
        kept_history = self.history("a" * 40, 6)
        self.repositories = {kept: kept_history, old: self.history("b" * 40, 10)}
        self.assertEqual(self.stats(), (16, 2))

        self.repositories = {new: self.history("c" * 40, 100), kept: kept_history}
        self.assertEqual(self.stats(), (106, 2))
        self.assertEqual(self.history_requests, [kept, old, new])

    def test_refreshes_legacy_cache_rows_without_a_history_oid(self):
        name = "test-user/repo"
        self.repositories = {name: self.history("a" * 40, 6, 10)}
        self.assertEqual(self.stats(), (16, 2))
        cache_path, = Path("cache").glob("*.txt")
        _, row = cache_path.read_text().splitlines()
        cache_path.write_text("Keep this comment\n" + " ".join(row.split()[:5]) + "\n")

        self.repositories = {name: self.history("b" * 40, 6, 100)}
        self.assertEqual(self.stats(), (106, 2))
        self.assertEqual(cache_path.read_text().splitlines()[0], "Keep this comment")
        self.assertEqual(self.history_requests, [name, name])
