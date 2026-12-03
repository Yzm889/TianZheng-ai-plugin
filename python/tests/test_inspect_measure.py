"""inspect_deep / measure 的回归测试：不需要运行 AutoCAD。

测试数据来自真机实测（AutoCAD 2022 + T30，Drawing31_copy.dwg 的 4 个 TDbOpening）：

    handle  沿墙    垂直墙   比值    宿主墙方向
    4C4     1000    975      0.975  [1,0]
    4C5      900    877.5    0.975  [1,0]
    4C6     1800    1755     0.975  [1,0]
    4C7     1200    1170     0.975  [0,1]   ← 竖墙，投影后仍是 1200

这些数字把"包围盒投影 = 真实宽度"这条结论钉死在测试里。同时固化了另一条
被真机否定的结论：COM 没有 Explode，所以 measure 完全不创建/删除对象。
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from t20_arch_mcp import inspect_deep, measure, server  # noqa: E402


def _box(x0: float, y0: float, x1: float, y1: float) -> dict:
    return {"min": [x0, y0, 0.0], "max": [x1, y1, 0.0]}


# 真机实测的 4 个洞口：(bbox, 墙方向, 期望宽度, 期望深度)
MEASURED_OPENINGS = [
    (_box(0.0, 0.0, 1000.0, 975.0), [1.0, 0.0], 1000.0, 975.0),
    (_box(1550.0, 1200.0, 2450.0, 2077.5), [1.0, 0.0], 900.0, 877.5),
    (_box(5600.0, 0.0, 7400.0, 1755.0), [1.0, 0.0], 1800.0, 1755.0),
    (_box(9000.0, 3900.0, 10170.0, 5100.0), [0.0, 1.0], 1200.0, 1170.0),
]


class TestProjectBbox(unittest.TestCase):
    def test_measured_openings_all_recover_their_width(self):
        for bbox, direction, want_width, want_depth in MEASURED_OPENINGS:
            with self.subTest(dir=direction, width=want_width):
                res = measure.project_bbox(bbox, direction)
                self.assertAlmostEqual(res["inferred_width"], want_width, places=4)
                self.assertAlmostEqual(res["along_wall"], want_width, places=4)
                self.assertAlmostEqual(res["across_wall"], want_depth, places=4)
                self.assertAlmostEqual(res["symbol_depth"], want_depth, places=4)
                self.assertEqual(res["inferred_width_source"],
                                 "bbox_projection_along_wall")
                self.assertEqual(res["confidence"], "high")

    def test_measured_depth_ratio_is_reported(self):
        res = measure.project_bbox(_box(0, 0, 1000.0, 975.0), [1.0, 0.0])
        self.assertAlmostEqual(res["depth_ratio"], 0.975, places=4)

    def test_vertical_wall_is_not_swapped(self):
        # 4C7：bbox 是 1170 宽 × 1200 高，墙竖着 → 宽度必须是 1200 而不是 1170
        res = measure.project_bbox(_box(9000, 3900, 10170, 5100), [0.0, 1.0])
        self.assertAlmostEqual(res["inferred_width"], 1200.0, places=4)
        self.assertAlmostEqual(res["symbol_depth"], 1170.0, places=4)

    def test_no_wall_dir_falls_back_to_long_edge_with_low_confidence(self):
        res = measure.project_bbox(_box(0, 0, 1000.0, 975.0), None)
        self.assertEqual(res["inferred_width_source"], "bbox_long_edge")
        self.assertEqual(res["confidence"], "low")
        self.assertIn("wall_dir unknown", res["notes"][0])

    def test_below_min_width_is_flagged(self):
        res = measure.project_bbox(_box(0, 0, 200.0, 200.0), [1.0, 0.0])
        self.assertEqual(res["confidence"], "low")
        self.assertTrue(any("below" in n for n in res["notes"]), res["notes"])

    def test_diagonal_wall_direction(self):
        # 45° 墙：10x10 的方盒投影到对角线仍是 10*sqrt(2)/... 用已知值验证
        res = measure.project_bbox(_box(0, 0, 1000.0, 0.0), [1.0, 1.0])
        self.assertAlmostEqual(res["along_wall"], 1000.0 / (2 ** 0.5), places=3)

    def test_bad_bbox_is_rejected(self):
        self.assertFalse(measure.project_bbox({}, [1.0, 0.0])["ok"])


class TestWallDirection(unittest.TestCase):
    def test_endpoints_win_over_bbox(self):
        wall = {"start": [0.0, 0.0], "end": [0.0, 5000.0],
                "bbox": _box(0, 0, 240.0, 5000.0)}
        self.assertEqual(measure.wall_direction_from_record(wall), (0.0, 1.0))

    def test_bbox_long_edge_when_no_endpoints(self):
        self.assertEqual(
            measure.wall_direction_from_record({"bbox": _box(0, 0, 5000.0, 240.0)}),
            (1.0, 0.0))
        self.assertEqual(
            measure.wall_direction_from_record({"bbox": _box(0, 0, 240.0, 5000.0)}),
            (0.0, 1.0))

    def test_degenerate_wall_returns_none(self):
        self.assertIsNone(measure.wall_direction_from_record({"bbox": _box(0, 0, 0, 0)}))


class TestNearestWall(unittest.TestCase):
    def test_picks_the_touching_wall(self):
        opening = _box(0, 0, 1000.0, 975.0)
        walls = [
            {"handle": "far", "bbox": _box(0, 5000, 5000, 5240)},
            {"handle": "host", "bbox": _box(0, 975.0, 5000, 1215)},
        ]
        host, dist = measure.nearest_wall(opening, walls)
        self.assertEqual(host["handle"], "host")
        self.assertAlmostEqual(dist, 0.0, places=6)

    def test_no_walls(self):
        self.assertEqual(measure.nearest_wall(_box(0, 0, 1, 1), []), (None, None))


# --------------------------------------------------------------------------- #
# _measure_in_doc：给 template_clone 在 STA worker 内直接调用（避免 _com 死锁）
# --------------------------------------------------------------------------- #
class TestMeasureInDoc(unittest.TestCase):
    def test_accepts_precollected_walls_kwarg(self):
        import inspect as _inspect
        params = _inspect.signature(measure._measure_in_doc).parameters
        self.assertIn("walls", params,
                      "template_clone must be able to reuse one wall scan")

    def test_missing_handle_raises_acad_error(self):
        class _Space:
            Count = 0

        class _Doc:
            ModelSpace = _Space()

        with self.assertRaises(measure.AcadError):
            measure._measure_in_doc(_Doc(), "DEAD", walls=[])


# --------------------------------------------------------------------------- #
# COM 读取小工具（mock 实体）
# --------------------------------------------------------------------------- #
class _FakeEntity:
    def __init__(self, xdata=None, raises=None, has_dict=False, dict_count=0):
        self._xdata = xdata
        self._raises = raises
        self.HasExtensionDictionary = has_dict
        self._dict_count = dict_count

    def GetXData(self, app):
        if self._raises:
            raise self._raises
        return self._xdata

    def GetExtensionDictionary(self):
        if self._raises:
            raise self._raises
        outer = self

        class _D:
            @property
            def Count(self):
                return outer._dict_count
        return _D()


class TestProbeXdata(unittest.TestCase):
    def test_null_null_is_reported_as_not_found(self):
        out = inspect_deep._probe_xdata(_FakeEntity(xdata=(None, None)), ["TCH"])
        self.assertFalse(out[0]["ok"])
        self.assertIn("[null, null]", out[0]["detail"])

    def test_real_xdata_is_reported_as_hit(self):
        out = inspect_deep._probe_xdata(_FakeEntity(xdata=("TCH", (1, 2, 3))), ["TCH"])
        self.assertTrue(out[0]["ok"])
        self.assertEqual(out[0]["value_count"], 3)

    def test_exception_is_recorded_not_swallowed(self):
        out = inspect_deep._probe_xdata(_FakeEntity(raises=RuntimeError("boom")), ["TCH"])
        self.assertFalse(out[0]["ok"])
        self.assertIn("RuntimeError", out[0]["error"])

    def test_none_result_is_not_a_hit(self):
        out = inspect_deep._probe_xdata(_FakeEntity(xdata=None), ["TCH"])
        self.assertFalse(out[0]["ok"])


class TestExtensionDictionary(unittest.TestCase):
    def test_absent_dictionary(self):
        self.assertFalse(inspect_deep._extension_dictionary(
            _FakeEntity(has_dict=False))["has"])

    def test_present_dictionary_reports_count_but_not_keys(self):
        out = inspect_deep._extension_dictionary(
            _FakeEntity(has_dict=True, dict_count=3))
        self.assertTrue(out["has"])
        self.assertEqual(out["count"], 3)
        self.assertIsNone(out["keys"])


# --------------------------------------------------------------------------- #
# server 三个新工具
# --------------------------------------------------------------------------- #
class TestServerTools(unittest.TestCase):
    def test_inspect_entity_returns_json_on_success(self):
        fake = {"ok": True, "handle": "4C4", "native_class": "TDbOpening"}
        with mock.patch.object(inspect_deep, "inspect_entity", return_value=fake):
            payload = json.loads(server.inspect_entity("4C4"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["native_class"], "TDbOpening")

    def test_inspect_entity_reports_error_instead_of_raising(self):
        with mock.patch.object(inspect_deep, "inspect_entity",
                               side_effect=RuntimeError("no CAD")):
            payload = json.loads(server.inspect_entity("dead"))
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_type"], "RuntimeError")

    def test_list_block_entities_maps_arguments(self):
        with mock.patch.object(inspect_deep, "list_block_entities",
                               return_value={"ok": True, "returned": 0}) as m:
            json.loads(server.list_block_entities(handle="A1", block_name=None, limit=7))
        m.assert_called_once_with("A1", None, 7)

    def test_measure_entity_passes_wall_dir(self):
        with mock.patch.object(measure, "measure_entity",
                               return_value={"ok": True}) as m:
            json.loads(server.measure_entity("4C4", wall_dir=[1.0, 0.0]))
        m.assert_called_once_with("4C4", [1.0, 0.0])

    def test_measure_entity_reports_error(self):
        with mock.patch.object(measure, "measure_entity",
                               side_effect=RuntimeError("foreign doc")):
            payload = json.loads(server.measure_entity("4C4"))
        self.assertFalse(payload["ok"])
        self.assertIn("foreign doc", payload["error"])


if __name__ == "__main__":
    unittest.main()
