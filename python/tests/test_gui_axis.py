"""Pure-logic and orchestration tests for one-click native axis annotation."""
import os
import unittest
from unittest import mock

from t20_arch_mcp import gui_axis


def make_red_grid(width=400, height=300):
    raw = bytearray(width * height * 4)

    def pixel(x, y):
        i = (y * width + x) * 4
        raw[i + 2] = 224

    for x in (80, 81, 200, 320):
        for y in range(50, 251):
            pixel(x, y)
    for y in (60, 150, 240):
        for x in range(50, 351):
            pixel(x, y)
    # Short red UI marks must be discarded by the long-run threshold.
    for y in range(10, 31):
        pixel(10, y)
        pixel(390, y)
    return bytes(raw)


def geometry_before():
    return {
        "ok": True, "document": "demo.dwg", "rejected": [],
        "vertical_offsets": [0.0, 6000.0, 12000.0],
        "horizontal_offsets": [0.0, 5000.0, 10000.0],
        "vertical_count": 3, "horizontal_count": 3,
        "line_count": 6, "dote_line_count": 6,
        "existing_labels": 0, "dimension_count": 0,
        "native_labels": [], "native_axis_dimensions": [],
    }


def axis_label(handle="L1"):
    return {"handle": handle, "layer": "AXIS",
            "bbox": [[-400, -4800], [12400, 14800]]}


def axis_dimensions(vertical=False, horizontal=False):
    dims = []
    if vertical:
        dims.extend([
            {"handle": "V1", "layer": "AXIS", "bbox": [[0, -3550], [12000, -300]]},
            {"handle": "V2", "layer": "AXIS", "bbox": [[0, -2750], [12000, -300]]},
            {"handle": "V3", "layer": "AXIS", "bbox": [[0, 10300], [12000, 13550]]},
            {"handle": "V4", "layer": "AXIS", "bbox": [[0, 10300], [12000, 12750]]},
        ])
    if horizontal:
        dims.extend([
            {"handle": "H1", "layer": "AXIS", "bbox": [[-3550, 0], [-300, 10000]]},
            {"handle": "H2", "layer": "AXIS", "bbox": [[-2750, 0], [-300, 10000]]},
            {"handle": "H3", "layer": "AXIS", "bbox": [[12300, 0], [13550, 10000]]},
            {"handle": "H4", "layer": "AXIS", "bbox": [[12300, 0], [12750, 10000]]},
        ])
    return dims


def geometry_with_annotations(vertical=False, horizontal=False):
    got = geometry_before()
    labels = []
    if vertical:
        labels.append(axis_label("L1"))
    if horizontal:
        labels.append(axis_label("L2"))
    dims = axis_dimensions(vertical=vertical, horizontal=horizontal)
    got.update({
        "existing_labels": len(labels),
        "dimension_count": len(dims),
        "native_labels": labels,
        "native_axis_dimensions": dims,
    })
    return got


def geometry_after():
    return geometry_with_annotations(vertical=True, horizontal=True)


class TestDetector(unittest.TestCase):
    def test_red_grid_lines_found_but_ui_marks_filtered(self):
        raw = make_red_grid()
        got = gui_axis._detect_red_lines(raw, 400, 300)
        self.assertEqual([v["pixel"] for v in got["vertical_pixels"]], [80, 200, 320])
        self.assertEqual([h["pixel"] for h in got["horizontal_pixels"]], [60, 150, 240])
        self.assertTrue(all(v["run"] >= 48 for v in got["vertical_pixels"]))

    def test_points_avoid_crossings_and_are_red(self):
        raw = make_red_grid()
        got = gui_axis._detect_geometry(raw, 400, 300, geometry_before())
        self.assertTrue(got["ok"], got)
        self.assertEqual(len(got["vertical_points"]), 2)
        self.assertEqual(len(got["horizontal_points"]), 2)
        self.assertEqual(got["vertical_points"][0][0], 80)
        self.assertEqual(got["vertical_points"][1][0], 320)
        self.assertEqual(got["horizontal_points"][0][1], 60)
        self.assertEqual(got["horizontal_points"][1][1], 240)
        for x, y in got["vertical_all_points"]:
            self.assertIn(x, (80, 200, 320))
            self.assertTrue(gui_axis._is_red(raw, 400, x, y))
            self.assertNotIn(y, (60, 150, 240))
        for x, y in got["horizontal_all_points"]:
            self.assertIn(y, (60, 150, 240))
            self.assertTrue(gui_axis._is_red(raw, 400, x, y))
            self.assertNotIn(x, (80, 81, 200, 320))

    def test_geometry_mismatch_stops_detection(self):
        raw = make_red_grid()
        geom = geometry_before()
        geom["vertical_count"] = 2
        geom["vertical_offsets"] = [0.0, 6000.0]
        got = gui_axis._detect_geometry(raw, 400, 300, geom)
        self.assertFalse(got["ok"])
        self.assertEqual(got["stage"], "detect")
        self.assertIn("未发送点击", got["error"])

    def test_fit_checks_spacing_and_order(self):
        vertical = gui_axis._fit_axis_pixels(
            [0, 6000, 12000], [80, 200, 320], image_axis_reversed=False)
        horizontal = gui_axis._fit_axis_pixels(
            [0, 5000, 10000], [240, 150, 60], image_axis_reversed=True)
        self.assertTrue(vertical["ok"])
        self.assertTrue(horizontal["ok"])
        wrong = gui_axis._fit_axis_pixels(
            [0, 5000, 12000], [60, 150, 240], image_axis_reversed=True)
        self.assertFalse(wrong["ok"])


class TestGeometrySummary(unittest.TestCase):
    def test_classifies_orthogonal_dote_lines(self):
        records = [
            {"handle": "1", "start": [0, 0], "end": [0, 100]},
            {"handle": "2", "start": [100, 0], "end": [100, 100]},
            {"handle": "3", "start": [0, 0], "end": [100, 0]},
            {"handle": "4", "start": [0, 100], "end": [100, 100]},
        ]
        got = gui_axis._summarize_dote_lines(records)
        self.assertTrue(got["ok"])
        self.assertEqual(got["vertical_offsets"], [0.0, 100.0])
        self.assertEqual(got["horizontal_offsets"], [0.0, 100.0])

    def test_rejects_diagonal_and_duplicate_lines(self):
        diagonal = gui_axis._summarize_dote_lines(
            [{"handle": "1", "start": [0, 0], "end": [10, 10]}])
        self.assertFalse(diagonal["ok"])
        duplicate = gui_axis._summarize_dote_lines([
            {"handle": "1", "start": [0, 0], "end": [0, 10]},
            {"handle": "2", "start": [0, 0], "end": [0, 10]},
        ])
        self.assertFalse(duplicate["ok"])


class TestAnnotationClassification(unittest.TestCase):
    def test_classifies_both_directions_and_rejects_inside_dimension(self):
        state = gui_axis._axis_annotation_state(geometry_after())
        self.assertTrue(state["ok"], state)
        self.assertEqual(state["vertical"], 4)
        self.assertEqual(state["horizontal"], 4)
        bad = geometry_with_annotations(vertical=True)
        bad["native_axis_dimensions"].append({
            "handle": "BAD", "layer": "AXIS",
            "bbox": [[1000, 1000], [2000, 2000]],
        })
        state = gui_axis._axis_annotation_state(bad)
        self.assertFalse(state["ok"])
        self.assertEqual(state["vertical"], 4)
        self.assertEqual(state["horizontal"], 0)
        self.assertEqual(state["unclassified"][0]["handle"], "BAD")

    def test_narrow_tall_grid_uses_coverage_not_bbox_aspect(self):
        geom = geometry_before()
        geom["vertical_offsets"] = [0.0, 1000.0]
        geom["horizontal_offsets"] = [0.0, 50000.0]
        dims = []
        for handle, (xlo, ylo, xhi, yhi) in (
            ("V1", (0, -2100, 1000, -100)),
            ("V2", (0, -1600, 1000, -100)),
            ("V3", (0, 50100, 1000, 52200)),
            ("V4", (0, 50100, 1000, 51600)),
            ("H1", (-2100, 0, -100, 50000)),
            ("H2", (-1600, 0, -100, 50000)),
            ("H3", (1100, 0, 52200, 50000)),
            ("H4", (1100, 0, 51600, 50000)),
        ):
            dims.append({"handle": handle, "layer": "AXIS",
                         "bbox": [[xlo, ylo], [xhi, yhi]]})
        geom["native_axis_dimensions"] = dims
        state = gui_axis._axis_annotation_state(geom)
        self.assertTrue(state["ok"], state)
        self.assertEqual(state["vertical"], 4)
        self.assertEqual(state["horizontal"], 4)


class TestOneClick(unittest.TestCase):
    def run_tool(self, before=None, after=None, prepare=None, detected=None,
                 runs=None, save_result=None, save=False, resume=False):
        before = before or geometry_before()
        after = after or geometry_after()
        prepare = prepare if prepare is not None else [
            {"ok": True, "document": "demo.dwg", "hwnd": 123},
            {"ok": True, "document": "demo.dwg", "hwnd": 123},
        ]
        detected = detected if detected is not None else [
            {"ok": True, "vertical_points": [[80, 105], [320, 105]],
             "vertical_pixels": [80, 200, 320],
             "horizontal_pixels": [60, 150, 240],
             "fits": {"vertical": {"ok": True}, "horizontal": {"ok": True}}},
            {"ok": True, "vertical_points": [[80, 105], [320, 105]],
             "vertical_pixels": [80, 200, 320],
             "horizontal_pixels": [60, 150, 240],
             "horizontal_points": [[130, 60], [260, 60]],
             "fits": {"vertical": {"ok": True}, "horizontal": {"ok": True}}},
        ]
        runs = runs if runs is not None else [
            {"ok": True, "typed_delta": 1, "before": {"typed": 0}, "after": {"typed": 1}},
            {"ok": True, "typed_delta": 1, "before": {"typed": 1}, "after": {"typed": 2}},
        ]
        run_mock = mock.Mock(side_effect=runs)
        patches = [
            mock.patch.dict(os.environ, {"T20_HOST_GUI": "1"}),
            mock.patch.object(gui_axis.acad_conn, "_com",
                              side_effect=[before, after]),
            mock.patch.object(gui_axis.gui_select, "prepare_gui_view",
                              side_effect=prepare),
            mock.patch.object(gui_axis.sendinput, "ensure_focus", return_value=True),
            mock.patch.object(gui_axis, "_capture_screen",
                              return_value={"width": 2, "height": 2, "raw": b"\0" * 16}),
            mock.patch.object(gui_axis, "_detect_geometry", side_effect=detected),
            mock.patch.object(gui_axis.gui_select, "run_select_command",
                              new=run_mock),
        ]
        if save_result is not None:
            save_mock = mock.Mock(return_value=save_result)
            patches.append(mock.patch("t20_arch_mcp.native_tools.save_drawing",
                                      new=save_mock))
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.prepare_mock = gui_axis.gui_select.prepare_gui_view
        self.run_mock = run_mock
        if save_result is not None:
            self.save_mock = save_mock
        return gui_axis.annotate_axis_grid(save=save, resume=resume)

    def test_two_directions_complete_and_verify(self):
        got = self.run_tool()
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["outcome"], "completed")
        self.assertFalse(got["partial"])
        self.assertEqual(self.prepare_mock.call_count, 2)
        self.assertEqual(self.run_mock.call_count, 2)
        first, second = [call.kwargs for call in self.run_mock.call_args_list]
        self.assertEqual(first["screen_points"], [[80, 105], [320, 105]])
        self.assertEqual(second["screen_points"], [[130, 60], [260, 60]])
        self.assertEqual(got["verified"],
                         {"native_axis_label_sets": 2, "dimensions_added": 8,
                          "native_axis_dimensions": 8,
                          "dote_lines": 6})

    def test_existing_labels_abort_before_view_or_input(self):
        before = geometry_before()
        before["existing_labels"] = 1
        got = self.run_tool(before=before)
        self.assertFalse(got["ok"])
        self.assertEqual(got["outcome"], "not_started")
        self.prepare_mock.assert_not_called()
        self.assertIn("防止重复", got["error"])

    def test_detection_failure_aborts_before_command(self):
        got = self.run_tool(detected=[{"ok": False, "error": "counts differ"}])
        self.assertFalse(got["ok"])
        self.assertEqual(got["stage"], "detect")
        self.run_mock.assert_not_called()

    def test_vertical_failure_does_not_try_horizontal(self):
        got = self.run_tool(runs=[{"ok": False, "typed_delta": 0}])
        self.assertFalse(got["ok"])
        self.assertEqual(got["stage"], "vertical")
        self.assertFalse(got["partial"])
        self.assertEqual(self.run_mock.call_count, 1)

    def test_unreadable_vertical_is_uncertain(self):
        got = self.run_tool(runs=[{"ok": None, "count_unreliable": True}])
        self.assertFalse(got["ok"])
        self.assertEqual(got["outcome"], "uncertain")
        self.assertEqual(self.run_mock.call_count, 1)

    def test_horizontal_failure_preserves_partial_state(self):
        got = self.run_tool(runs=[
            {"ok": True, "typed_delta": 1},
            {"ok": False, "typed_delta": 0},
        ])
        self.assertFalse(got["ok"])
        self.assertTrue(got["partial"])
        self.assertEqual(got["outcome"], "partial")
        self.assertIn("vertical", got["directions"])
        self.assertIn("horizontal", got["directions"])

    def test_resume_vertical_done_finishes_only_horizontal(self):
        before = geometry_with_annotations(vertical=True)
        horizontal_detected = {
            "ok": True,
            "vertical_points": [[80, 105], [320, 105]],
            "vertical_pixels": [80, 200, 320],
            "horizontal_pixels": [60, 150, 240],
            "horizontal_points": [[130, 60], [260, 60]],
            "fits": {"vertical": {"ok": True}, "horizontal": {"ok": True}},
        }
        got = self.run_tool(
            before=before, detected=[horizontal_detected],
            runs=[{"ok": True, "typed_delta": 1}], resume=True)
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["outcome"], "completed")
        self.assertTrue(got["resumed"])
        self.assertFalse(got["partial"])
        self.assertEqual(got["missing_directions"], ["horizontal"])
        self.assertEqual(got["resume"]["mode"], "resume")
        self.assertEqual(got["resume"]["completed_directions"], ["vertical"])
        self.assertEqual(self.prepare_mock.call_count, 1)
        self.assertEqual(self.run_mock.call_count, 1)
        self.assertEqual(self.run_mock.call_args.kwargs["screen_points"],
                         [[130, 60], [260, 60]])
        self.assertEqual(got["verified"],
                         {"native_axis_label_sets": 2, "dimensions_added": 4,
                          "native_axis_dimensions": 8, "dote_lines": 6})

    def test_resume_horizontal_done_finishes_only_vertical(self):
        before = geometry_with_annotations(horizontal=True)
        vertical_detected = {
            "ok": True,
            "vertical_points": [[80, 105], [320, 105]],
            "vertical_pixels": [80, 200, 320],
            "horizontal_pixels": [60, 150, 240],
            "fits": {"vertical": {"ok": True}, "horizontal": {"ok": True}},
        }
        got = self.run_tool(
            before=before, detected=[vertical_detected],
            runs=[{"ok": True, "typed_delta": 1}], resume=True)
        self.assertTrue(got["ok"], got)
        self.assertFalse(got["partial"])
        self.assertEqual(got["resume"]["completed_directions"], ["horizontal"])
        self.assertEqual(got["missing_directions"], ["vertical"])
        self.assertEqual(self.prepare_mock.call_count, 1)
        self.assertEqual(self.run_mock.call_count, 1)
        self.assertEqual(self.run_mock.call_args.kwargs["screen_points"],
                         [[80, 105], [320, 105]])
        self.assertNotIn("horizontal", got["directions"])

    def test_resume_already_complete_is_idempotent_without_input_or_save(self):
        got = self.run_tool(
            before=geometry_after(), resume=True, save=True,
            save_result={"ok": True, "saved": True})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["outcome"], "already_complete")
        self.assertFalse(got["resumed"])
        self.assertFalse(got["partial"])
        self.assertFalse(got["saved"])
        self.assertEqual(got["verified"]["dimensions_added"], 0)
        self.assertEqual(got["verified"]["native_axis_dimensions"], 8)
        self.prepare_mock.assert_not_called()
        self.run_mock.assert_not_called()
        self.save_mock.assert_not_called()

    def test_resume_ambiguous_native_counts_abort_before_view(self):
        before = geometry_with_annotations(vertical=True)
        before["native_axis_dimensions"] = before["native_axis_dimensions"][:3]
        before["dimension_count"] = 3
        got = self.run_tool(before=before, resume=True)
        self.assertFalse(got["ok"])
        self.assertEqual(got["outcome"], "not_started")
        self.assertFalse(got["partial"])
        self.assertIn("不构成可安全续跑", got["error"])
        self.prepare_mock.assert_not_called()
        self.run_mock.assert_not_called()

    def test_resume_label_outside_axis_layer_aborts_before_view(self):
        before = geometry_with_annotations(vertical=True)
        before["native_labels"][0]["layer"] = "OTHER"
        got = self.run_tool(before=before, resume=True)
        self.assertFalse(got["ok"])
        self.assertEqual(got["outcome"], "not_started")
        self.assertIn("不在 AXIS 图层", got["error"])
        self.prepare_mock.assert_not_called()
        self.run_mock.assert_not_called()

    def test_resume_missing_direction_failure_preserves_partial(self):
        before = geometry_with_annotations(vertical=True)
        horizontal_detected = {
            "ok": True,
            "horizontal_pixels": [60, 150, 240],
            "horizontal_points": [[130, 60], [260, 60]],
            "fits": {"horizontal": {"ok": True}},
        }
        got = self.run_tool(
            before=before, detected=[horizontal_detected],
            runs=[{"ok": False, "typed_delta": 0}], resume=True)
        self.assertFalse(got["ok"])
        self.assertTrue(got["resumed"])
        self.assertTrue(got["partial"])
        self.assertEqual(got["outcome"], "partial")
        self.assertEqual(got["stage"], "horizontal")
        self.assertEqual(self.run_mock.call_count, 1)
        self.assertIn("已有方向结果已保留", got["error"])

    def test_resume_detection_failure_preserves_partial_without_click(self):
        before = geometry_with_annotations(vertical=True)
        got = self.run_tool(
            before=before, detected=[{"ok": False, "error": "blurred screen"}],
            resume=True)
        self.assertFalse(got["ok"])
        self.assertTrue(got["resumed"])
        self.assertTrue(got["partial"])
        self.assertEqual(got["outcome"], "partial")
        self.assertEqual(got["stage"], "horizontal_detect")
        self.assertEqual(self.prepare_mock.call_count, 1)
        self.run_mock.assert_not_called()

    def test_save_only_after_success(self):
        got = self.run_tool(save=True, save_result={"ok": True, "saved": True})
        self.assertTrue(got["ok"])
        self.assertTrue(got["saved"])
        got = self.run_tool(save=True, save_result={"ok": False, "saved": False})
        self.assertFalse(got["ok"])
        self.assertEqual(got["stage"], "save")
        self.assertEqual(got["outcome"], "modified_not_saved")
        self.assertEqual(self.run_mock.call_count, 2)

    def test_disabled_gui_raises_before_touching_cad(self):
        with mock.patch.dict(os.environ, {"T20_HOST_GUI": "0"}), \
             mock.patch.object(gui_axis.acad_conn, "_com") as com:
            with self.assertRaises(Exception):
                gui_axis.annotate_axis_grid()
            com.assert_not_called()


if __name__ == "__main__":
    unittest.main()
