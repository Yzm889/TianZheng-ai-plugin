"""layers 模块回归：不依赖 AutoCAD。

重点覆盖两类真实坑：
  1. pywin32 属性大小写：图层颜色只有小写 `color` 可读写，线型/线宽只有大写
     `Linetype`/`Lineweight`。写错就是 AttributeError，这里用假对象把行为钉死。
  2. 参数归一化：颜色（ACI/中文名）、线宽（毫米 vs 枚举）、图层规格（字典/数组）。
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from t20_arch_mcp import layers, server  # noqa: E402


# --------------------------------------------------------------------------- #
# 大小写容错
# --------------------------------------------------------------------------- #
class _LowerColorLayer:
    """模拟实测对象：有 Name / Linetype / Lineweight，但颜色只有小写 color。"""
    def __init__(self):
        self.Name = "A-WALL"
        self.color = 7
        self.Linetype = "Continuous"
        self.Lineweight = 35

    # 故意不提供 Color
    @property
    def Color(self):
        raise AttributeError("Color")


class TestAttrFallback(unittest.TestCase):
    def test_reads_lowercase_color(self):
        self.assertEqual(layers._get(_LowerColorLayer(), "color"), 7)

    def test_writes_lowercase_color(self):
        L = _LowerColorLayer()
        layers._set(L, "color", 2)
        self.assertEqual(L.color, 2)

    def test_reads_uppercase_linetype_and_lineweight(self):
        L = _LowerColorLayer()
        self.assertEqual(layers._get(L, "linetype"), "Continuous")
        self.assertEqual(layers._get(L, "lineweight"), 35)

    def test_missing_attribute_returns_none(self):
        class Empty:
            pass
        self.assertIsNone(layers._get(Empty(), "linetype"))


# --------------------------------------------------------------------------- #
# 颜色 / 线宽归一化
# --------------------------------------------------------------------------- #
class TestParseColor(unittest.TestCase):
    def test_aci_int(self):
        self.assertEqual(layers.parse_color(2), 2)

    def test_named_colours(self):
        self.assertEqual(layers.parse_color("yellow"), 2)
        self.assertEqual(layers.parse_color("黄"), 2)
        self.assertEqual(layers.parse_color("青"), 4)

    def test_numeric_string(self):
        self.assertEqual(layers.parse_color("7"), 7)

    def test_out_of_range_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers.parse_color(999)

    def test_unknown_name_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers.parse_color("not-a-colour")


class TestParseLineweight(unittest.TestCase):
    def test_mm_is_converted(self):
        self.assertEqual(layers.parse_lineweight(0.35), 35)
        self.assertEqual(layers.parse_lineweight(0.18), 18)

    def test_enum_passthrough(self):
        self.assertEqual(layers.parse_lineweight(35), 35)
        self.assertEqual(layers.parse_lineweight("35"), 35)

    def test_special_negative_values(self):
        self.assertEqual(layers.parse_lineweight(-1), -1)
        self.assertEqual(layers.parse_lineweight(-3), -3)

    def test_non_standard_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers.parse_lineweight(0.33)

    def test_non_numeric_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers.parse_lineweight("thick")


# --------------------------------------------------------------------------- #
# 规格归一化
# --------------------------------------------------------------------------- #
class TestNormalizeSpec(unittest.TestCase):
    def test_dict_of_styles(self):
        items = layers._normalize_spec({
            "A-WALL": {"color": 7, "lineweight": 0.35},
            "A-DOOR": {"color": 4},
        })
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["name"], "A-WALL")

    def test_scalar_style_becomes_colour(self):
        items = layers._normalize_spec({"A-TEXT": 3})
        self.assertEqual(items[0]["color"], 3)

    def test_list_form(self):
        items = layers._normalize_spec([{"name": "X", "color": 1}])
        self.assertEqual(items[0]["name"], "X")

    def test_duplicate_names_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers._normalize_spec([{"name": "X"}, {"name": "x"}])

    def test_empty_name_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers._normalize_spec([{"name": "  "}])

    def test_bad_type_rejected(self):
        with self.assertRaises(layers.AcadError):
            layers._normalize_spec("A-WALL")


# --------------------------------------------------------------------------- #
# 线型自动加载
# --------------------------------------------------------------------------- #
class _FakeLinetypes:
    def __init__(self, loaded=(), fail_on=()):
        self._loaded = set(loaded)
        self._fail_on = set(fail_on)
        self.calls = []

    def Load(self, name, f):
        self.calls.append((name, f))
        if name in self._fail_on:
            raise RuntimeError("not found in %s" % f)
        self._loaded.add(name)


class _FakeDoc:
    def __init__(self, linetypes):
        self.Linetypes = linetypes


class TestLinetypeAutoload(unittest.TestCase):
    def test_env_override_comes_first(self):
        with mock.patch.dict(os.environ, {"T20_LIN_FILE": r"D:\my\custom.lin"}):
            files = layers._linetype_files()
        self.assertEqual(files[0], r"D:\my\custom.lin")

    def test_loads_missing_linetype(self):
        lt = _FakeLinetypes()
        res = layers._try_load_linetypes(_FakeDoc(lt), ["DOTE"])
        self.assertEqual(res["loaded"], ["DOTE"])
        self.assertEqual(res["failed"], [])
        self.assertTrue(any(name == "DOTE" for name, _f in lt.calls))

    def test_reports_failure_with_tried_files(self):
        lt = _FakeLinetypes(fail_on=["NOPE"])
        res = layers._try_load_linetypes(_FakeDoc(lt), ["NOPE"])
        self.assertEqual(res["loaded"], [])
        self.assertEqual(res["failed"][0]["linetype"], "NOPE")
        self.assertTrue(res["failed"][0]["tried"])


# --------------------------------------------------------------------------- #
# server 工具
# --------------------------------------------------------------------------- #
class TestServerTools(unittest.TestCase):
    def test_list_layers_wraps_result(self):
        fake = {"ok": True, "count": 2, "layers": []}
        with mock.patch.object(layers, "list_layers", return_value=fake):
            payload = json.loads(server.list_layers())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 2)

    def test_list_layers_reports_error(self):
        with mock.patch.object(layers, "list_layers", side_effect=RuntimeError("no CAD")):
            payload = json.loads(server.list_layers())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_type"], "RuntimeError")

    def test_ensure_layers_parses_spec_json(self):
        with mock.patch.object(layers, "ensure_layers",
                               return_value={"ok": True}) as m:
            json.loads(server.ensure_layers('{"A-WALL": {"color": 7}}'))
        spec = m.call_args[0][0]
        self.assertIn("A-WALL", spec)

    def test_ensure_layers_rejects_bad_json(self):
        payload = json.loads(server.ensure_layers("{not json"))
        self.assertFalse(payload["ok"])

    def test_set_entity_layer_maps_arguments(self):
        with mock.patch.object(layers, "set_entity_layer",
                               return_value={"ok": True}) as m:
            json.loads(server.set_entity_layer(["15F7"], "A-WALL", auto_create=True))
        m.assert_called_once_with(["15F7"], "A-WALL", True)

    def test_set_entity_layer_reports_error(self):
        with mock.patch.object(layers, "set_entity_layer",
                               side_effect=layers.AcadError("图层不存在")):
            payload = json.loads(server.set_entity_layer(["X"], "NOPE"))
        self.assertFalse(payload["ok"])
        self.assertIn("图层不存在", payload["error"])


if __name__ == "__main__":
    unittest.main()
