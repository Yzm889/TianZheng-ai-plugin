"""gui_select 的纯逻辑测试（不点鼠标、不需要 CAD）。

守三件事：
  1. 能力门控：没开 T20_HOST_GUI 就不许往下走；
  2. 点选点必须落在对象上（线段取中点、圆/弧取圆周，别用包围盒中心）；
  3. 视图判定：目标不在视图内要提前拒绝，而不是乱点。
"""
import os
import unittest
from unittest import mock

from t20_arch_mcp import gui_select


class TestGating(unittest.TestCase):
    def test_default_is_off(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("T20_HOST_GUI", None)
            self.assertFalse(gui_select.gui_enabled())

    def test_truthy_values(self):
        for value in ("1", "true", "YES", " on "):
            with mock.patch.dict(os.environ, {"T20_HOST_GUI": value}):
                self.assertTrue(gui_select.gui_enabled(), value)

    def test_falsy_values(self):
        for value in ("0", "false", "", "off"):
            with mock.patch.dict(os.environ, {"T20_HOST_GUI": value}):
                self.assertFalse(gui_select.gui_enabled(), value)

    def test_gui_paths_refuse_without_capability(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "0"}):
            with self.assertRaises(Exception) as ctx:
                gui_select.click_targets([])
            self.assertIn("桌面控制", str(ctx.exception))
            with self.assertRaises(Exception) as ctx:
                gui_select.run_select_command("X", [])
            self.assertIn("桌面控制", str(ctx.exception))


class TestPickPoint(unittest.TestCase):
    def test_line_uses_midpoint(self):
        point = gui_select.pick_point_from_geometry(
            "AcDbLine", {"start": [0, 0], "end": [100, 50],
                         "bbox": [[0, 0], [100, 50]]})
        self.assertEqual(point, (50.0, 25.0))

    def test_circle_uses_circumference_not_centre(self):
        point = gui_select.pick_point_from_geometry(
            "AcDbCircle", {"centre": [10, 20], "radius": 5.0,
                           "bbox": [[5, 15], [15, 25]]})
        self.assertNotEqual(point, (10.0, 20.0))
        self.assertAlmostEqual(point[0], 10.0 + 5.0 * 0.7071, places=3)

    def test_wall_like_object_falls_back_to_bbox_centre(self):
        point = gui_select.pick_point_from_geometry(
            "TDbWall", {"bbox": [[0, 0], [10, 4]]})
        self.assertEqual(point, (5.0, 2.0))

    def test_no_geometry_returns_none(self):
        self.assertIsNone(gui_select.pick_point_from_geometry("TDbWall", {"bbox": None}))


class TestInsideAll(unittest.TestCase):
    def test_all_inside_and_one_outside(self):
        state = {"left": 0, "top": 0, "width": 800, "height": 600,
                 "centre": (0.0, 0.0), "viewsize": 600.0, "scale": 1.0}
        self.assertTrue(gui_select.inside_all([(400, 300), (100, 100)], state))
        self.assertFalse(gui_select.inside_all([(400, 300), (801, 100)], state))


class TestPreparedView(unittest.TestCase):
    def test_prepare_impl_zooms_extents_then_margin(self):
        doc = mock.Mock()
        with mock.patch.object(gui_select.acad_conn, "_active_document", return_value=doc), \
             mock.patch.object(gui_select.acad_conn, "doc_name", return_value="demo.dwg"):
            result = gui_select._prepare_view_impl(0.8)
        self.assertEqual(doc.SendCommand.call_args_list,
                         [mock.call("_.ZOOM\n_E\n"), mock.call("_.ZOOM\n0.8x\n")])
        self.assertEqual(result, {"document": "demo.dwg", "zoom_extents": True,
                                  "zoom_factor": 0.8})

    def test_factor_one_needs_only_extents(self):
        doc = mock.Mock()
        with mock.patch.object(gui_select.acad_conn, "_active_document", return_value=doc), \
             mock.patch.object(gui_select.acad_conn, "doc_name", return_value="demo.dwg"):
            gui_select._prepare_view_impl(1.0)
        doc.SendCommand.assert_called_once_with("_.ZOOM\n_E\n")

    def test_prepare_validates_factor_before_touching_cad(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "1"}), \
             mock.patch.object(gui_select.acad_conn, "_attach_app") as attach:
            for bad in (0, -0.5, float("nan"), float("inf"), "bad", 1.5):
                with self.assertRaises(Exception) as ctx:
                    gui_select.prepare_gui_view(bad, maximize=False)
                self.assertIn("zoom_factor", str(ctx.exception))
            attach.assert_not_called()

    def test_prepare_reports_foreground_and_document(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "1"}), \
             mock.patch.object(gui_select, "_window_target", return_value=(123, 456)), \
             mock.patch.object(gui_select.acad_conn, "_com",
                               return_value={"document": "demo.dwg", "zoom_extents": True,
                                             "zoom_factor": 0.8}), \
             mock.patch.object(gui_select.sendinput, "ensure_focus", return_value=True), \
             mock.patch.object(gui_select.time, "sleep"):
            result = gui_select.prepare_gui_view(0.8, maximize=False)
        self.assertTrue(result["ok"])
        self.assertTrue(result["foreground"])
        self.assertIsNone(result["error"])
        self.assertEqual((result["pid"], result["hwnd"]), (456, 123))

    def test_prepare_does_not_claim_visible_when_focus_refused(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "1"}), \
             mock.patch.object(gui_select, "_window_target", return_value=(123, 456)), \
             mock.patch.object(gui_select.acad_conn, "_com",
                               return_value={"document": "demo.dwg", "zoom_extents": True,
                                             "zoom_factor": 0.8}), \
             mock.patch.object(gui_select.sendinput, "ensure_focus", return_value=False), \
             mock.patch.object(gui_select.time, "sleep"):
            result = gui_select.prepare_gui_view(0.8, maximize=False)
        self.assertFalse(result["ok"])
        self.assertFalse(result["foreground"])
        self.assertIn("前台", result["error"])

    def test_window_target_attaches_via_com_worker(self):
        # Regression for the MCP stdio path: an anyio worker thread has no COM
        # apartment, so even getting AutoCAD.HWND must be routed through _com.
        with mock.patch.object(gui_select.acad_conn, "_attach_app", return_value=object()) as attach, \
             mock.patch.object(gui_select, "_hwnd_of", return_value=123), \
             mock.patch.object(gui_select, "_pid_of", return_value=456), \
             mock.patch.object(gui_select.acad_conn, "_com",
                               side_effect=lambda fn, *a, **kw: fn(*a)) as com:
            self.assertEqual(gui_select._window_target(), (123, 456))
        com.assert_called_once()
        attach.assert_called_once()
        self.assertEqual(com.call_args.args[0], gui_select._window_target_impl)

    def test_probe_pick_uses_com_worker_window_target(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "1"}), \
             mock.patch.object(gui_select, "_window_target", return_value=(123, 456)) as target, \
             mock.patch.object(gui_select.acad_conn, "_attach_app") as attach, \
             mock.patch.object(gui_select.acad_conn, "_com",
                               return_value={"ok": False, "error": "stop"}):
            out = gui_select.probe_pick("E7")
        self.assertFalse(out["ok"])
        target.assert_called_once()
        attach.assert_not_called()


class TestExplicitPixelsAndNativeType(unittest.TestCase):
    def test_explicit_screen_pixels_do_not_need_activeviewport(self):
        with mock.patch.object(gui_select.acad_conn, "_active_document", return_value=object()), \
             mock.patch.object(gui_select.screen_map, "view_state_for_doc",
                               side_effect=AssertionError("must not read stale viewport")):
            plan = gui_select._plan_impl(
                {"hwnd": 123, "pid": 456, "picks": [{"screen": [677, 450]}], "_found": {}})
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["points"][0]["screen"], (677, 450))
        self.assertIsNone(plan["view"])
        self.assertFalse(plan["viewport_checked"])

    def test_world_or_handle_still_require_viewport(self):
        with mock.patch.object(gui_select.acad_conn, "_active_document", return_value=object()), \
             mock.patch.object(gui_select.screen_map, "view_state_for_doc", return_value=None):
            plan = gui_select._plan_impl(
                {"hwnd": 123, "pid": 456, "picks": [{"world": [0, 0]}], "_found": {}})
        self.assertFalse(plan["ok"])
        self.assertIn("ActiveViewport", plan["error"])

    def test_native_axis_label_alias_is_counted(self):
        items = [mock.Mock(ObjectName=name) for name in
                 ("TDbAxisLabelSet", "TDbDimension2", "TDbAxisLabelSet", "AcDbLine")]
        msp = mock.Mock(Count=len(items), Item=lambda i: items[i])
        doc = mock.Mock(ModelSpace=msp)
        with mock.patch.object(gui_select.acad_conn, "_active_document", return_value=doc):
            got = gui_select._count_impl({"kind": "TCH_AXIS_LABEL"})
        self.assertEqual(got, {"total": 4, "typed": 2})


if __name__ == "__main__":
    unittest.main()
