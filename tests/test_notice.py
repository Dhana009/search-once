"""Tests for scripts/notice.py: the notices a briefing leaves for the hub.

Each test names the harm it guards.
"""

import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import notice  # noqa: E402
import settings  # noqa: E402


class NoticeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.tmp.name
        own = pathlib.Path(self.tmp.name) / "own.json"  # the notices folder is the test's own, never the person's
        own.write_text(json.dumps({"automations": {"folder": str(pathlib.Path(self.tmp.name) / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)

    def tearDown(self):
        for name in ("CLAUDE_PLUGIN_DATA", settings.USER_ENV):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def test_notices_come_out_in_the_order_they_were_made(self):
        # Guards: a briefing's items reaching the phone out of order (the header, then 1/6 ... 6/6).
        notice.queue("success", "old", "", notice.RESULT)
        notice.take()
        for title in ("header", "1/3", "2/3", "3/3"):
            notice.queue("success", title, "", notice.RESULT)
        self.assertEqual([n["title"] for n in notice.take()], ["header", "1/3", "2/3", "3/3"])

    def test_a_notice_given_back_goes_out_again_once(self):
        # Guards: a notice lost because the session that took it had no channel to carry it.
        one = notice.queue("success", "x", "", notice.RESULT)
        self.assertEqual(len(notice.take()), 1)
        self.assertEqual(notice.take(), [])
        self.assertTrue(notice.give_back(one["id"]))
        self.assertEqual(len(notice.take()), 1)


if __name__ == "__main__":
    unittest.main()
