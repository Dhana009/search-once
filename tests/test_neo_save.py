"""Tests for the research skill's neo_save.py.

Guards against: a BrowserOS neo output file whose shape changed (JSON with
structuredContent.value instead of "return: <JSON string>") making every
blocked page unsavable, as it did on 2026-12-02.
"""

import importlib.util
import json
import pathlib
import unittest

_PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "neo_save.py"
_SPEC = importlib.util.spec_from_file_location("neo_save", _PATH)
neo_save = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(neo_save)

_PAGE = ("[UNTRUSTED_PAGE_CONTENT nonce=1 origin=x] Untrusted page content follows.\n"
         "# Title\n\nBody   text\n[END_UNTRUSTED_PAGE_CONTENT nonce=1]\n")


class PageTextTest(unittest.TestCase):

    def test_old_text_shape(self):
        raw = "logs: []\nreturn: " + json.dumps(_PAGE)
        self.assertEqual(neo_save.page_text(raw), "# Title\n\nBody text\n")

    def test_new_json_shape(self):
        raw = json.dumps({"isError": False,
                          "structuredContent": {"ok": True, "value": _PAGE}})
        self.assertEqual(neo_save.page_text(raw), "# Title\n\nBody text\n")


if __name__ == "__main__":
    unittest.main()
