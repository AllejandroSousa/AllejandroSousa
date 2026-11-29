import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests


SCRIPT = Path(__file__).resolve().parents[1] / "today.py"
ENV = {"ACCESS_TOKEN": "test-token", "USER_NAME": "test-owner"}


def stalled_server(url, *, json, headers, timeout=None):
    """Stands in for a GitHub endpoint that accepts the connection but never answers."""
    if timeout is None:
        raise AssertionError("request sent without a timeout would block forever on a stalled server")
    raise requests.exceptions.ReadTimeout(f"no response within {timeout}")


class RequestTimeoutTest(unittest.TestCase):
    def setUp(self):
        tempdir = TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tempdir.name)
        Path("cache").mkdir()
        with patch.dict(os.environ, ENV):
            self.today = runpy.run_path(str(SCRIPT))

    def assert_gives_up_on_stalled_server(self, call):
        with patch("requests.post", side_effect=stalled_server) as post:
            with self.assertRaises(requests.exceptions.Timeout):
                call()
        connect_timeout, read_timeout = post.call_args.kwargs["timeout"]
        self.assertGreater(connect_timeout, 0)
        self.assertGreater(read_timeout, 0)

    def test_simple_request_times_out_on_stalled_server(self):
        self.assert_gives_up_on_stalled_server(
            lambda: self.today["graph_repos_stars"]("repos", ["OWNER"])
        )

    def test_commit_history_request_times_out_on_stalled_server(self):
        self.assert_gives_up_on_stalled_server(
            lambda: self.today["recursive_loc"]("test-owner", "test-repo", [], [])
        )


if __name__ == "__main__":
    unittest.main()
