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

    def test_every_notice_has_its_own_id(self):
        # Guards: two notices made in the same instant (Windows' clock is coarse) sharing an id, so marking one sent
        # marked both (found on the Windows runner, 2026-12-06).
        ids = {notice.queue("success", str(n), "", notice.RESULT)["id"] for n in range(50)}
        self.assertEqual(len(ids), 50)

    def test_a_notice_given_back_goes_out_again_once(self):
        # Guards: a notice lost because the session that took it had no channel to carry it.
        one = notice.queue("success", "x", "", notice.RESULT)
        self.assertEqual(len(notice.take()), 1)
        self.assertEqual(notice.take(), [])
        self.assertTrue(notice.give_back(one["id"]))
        self.assertEqual(len(notice.take()), 1)

    def test_notices_a_run_never_sent_are_taken_again_once_the_claim_runs_out(self):
        # Guards: a scheduled run that ends mid-way losing the rest of its briefing (2026-12-06: header and 3 of 6 items
        # arrived, the other 3 were marked sent and never went out).
        first, second = notice.queue("success", "1/2", "", notice.RESULT), notice.queue("success", "2/2", "", notice.RESULT)
        now = __import__("datetime").datetime.now()
        self.assertEqual([n["title"] for n in notice.take(now)], ["1/2", "2/2"])
        self.assertTrue(notice.mark_sent(first["id"]))  # the session ends before it sends the second
        self.assertEqual(notice.take(now), [])  # still claimed: another session does not send it twice
        later = now + __import__("datetime").timedelta(seconds=notice.CLAIM_SECONDS + 1)
        self.assertEqual([n["title"] for n in notice.take(later)], ["2/2"])  # only the unsent one comes back
        self.assertTrue(notice.mark_sent(second["id"]))
        self.assertEqual(notice.take(later + __import__("datetime").timedelta(days=1)), [])


if __name__ == "__main__":
    unittest.main()
