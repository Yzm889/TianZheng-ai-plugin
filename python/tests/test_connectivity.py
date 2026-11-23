"""Connection-state regressions: no live CAD needed.

Covers two live-measured defects:
  1. PROGIDS was missing "AutoCAD.Application.24", the only GetActiveObject ID
     that worked on the installed AutoCAD 2022 (the generic ID returned
     MK_E_UNAVAILABLE). HANDOFF.md told callers to use .24, but the plugin could not.
  2. get_active_document / check_tianzheng_loaded returned ok:true even when
     COM fields were None or Tianzheng was not loaded - "success" with no data.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from t20_arch_mcp import acad_conn, server  # noqa: E402


class TestProgIds(unittest.TestCase):
    def test_versioned_24_progid_present(self):
        # Measured: GetActiveObject("AutoCAD.Application") -> MK_E_UNAVAILABLE,
        # "AutoCAD.Application.24" -> OK ver=24.1s.
        self.assertIn("AutoCAD.Application.24", acad_conn.PROGIDS)

    def test_generic_progid_still_first(self):
        # Keep the generic ID first so other installs (2019/2025/...) still work.
        self.assertEqual(acad_conn.PROGIDS[0], "AutoCAD.Application")

    def test_no_duplicate_progids(self):
        self.assertEqual(len(acad_conn.PROGIDS), len(set(acad_conn.PROGIDS)))


class TestStatusToolsOkFlag(unittest.TestCase):
    def test_get_active_document_ok_when_healthy(self):
        healthy = {
            "application": {"Name": "AutoCAD", "Version": "24.1s (LMS Tech)"},
            "document_count": 2,
            "is_quiescent": True,
        }
        with mock.patch.object(acad_conn, "get_active_document_info", return_value=healthy):
            out = json.loads(server.get_active_document())
        self.assertTrue(out["ok"])
        self.assertEqual(out["application"]["Version"], "24.1s (LMS Tech)")

    def test_get_active_document_not_ok_when_fields_are_none(self):
        # This is the real failure shape from _describe_active: no exception, all None.
        broken = {
            "application": {"Name": None, "Version": None},
            "document_count": None,
            "is_quiescent": None,
        }
        with mock.patch.object(acad_conn, "get_active_document_info", return_value=broken):
            out = json.loads(server.get_active_document())
        self.assertFalse(out["ok"])
        self.assertIn("error", out)

    def test_check_tianzheng_loaded_ok_tracks_tianzheng_loaded(self):
        for loaded, expected in ((True, True), (False, False)):
            with self.subTest(loaded=loaded):
                report = {"tianzheng_loaded": loaded, "tch_module_count": 31 if loaded else 0}
                with mock.patch.object(acad_conn, "check_tianzheng_loaded", return_value=report):
                    out = json.loads(server.check_tianzheng_loaded())
                self.assertEqual(out["ok"], expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
