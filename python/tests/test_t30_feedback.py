"""Offline regression tests for the T30 contributor paths.

No AutoCAD or pywin32 is used. The raw PROPERTYGET/PROPERTYPUT calls, DOTE
line objects and Tianzheng command runner are local fakes. These tests prove
our request order, guards and reporting, not that a particular CAD build works.
"""
from __future__ import annotations

import math
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from t20_arch_mcp import (  # noqa: E402
    axis_grid, nl_dispatch, nl_parser, parking, raw_com, scene_build,
    template_clone, tianzheng_runner, wall_width,
)


class FakeDispatch:
    """Small late-bound COM object with PUT-before-raise hooks."""

    def __init__(self, props, ids=None, hook=None):
        self.value = dict(props)
        self.ids = dict(ids or {k: i + 1 for i, k in enumerate(self.value)})
        self.hook = hook
        self.lookups, self.gets, self.puts = [], [], []
        self._oleobj_ = self

    def GetIDsOfNames(self, namespace, name):
        self.lookups.append((namespace, name))
        if name not in self.ids:
            raise RuntimeError("DISP_E_UNKNOWNNAME: " + name)
        return self.ids[name]

    def Invoke(self, dispid, lcid, flags, ret, *args):
        name = next(k for k, v in self.ids.items() if v == dispid)
        # Real OLE Automation uses 2 for PROPERTYGET (1 is METHOD).  Using 1
        # here previously hid a dispatch-flag bug that broke real T20 walls.
        if flags == 2 and ret is True:
            self.gets.append(name)
            return self.value[name]
        if flags == 4 and ret is False:
            self.puts.append((name, args[0]))
            if self.hook:
                self.hook(name, args[0], self)  # may write then raise, or refuse
            if name in ("LeftWidth", "RightWidth", "Width"):
                self.value[name] = float(args[0])
                if "TotalWidth" in self.value and name in ("LeftWidth", "RightWidth"):
                    self.value["TotalWidth"] = self.value["LeftWidth"] + self.value["RightWidth"]
            return None
        raise RuntimeError("unexpected Invoke")


class FakeItem:
    def __init__(self, handle, values, object_name="TDbWall", hook=None):
        self.Handle, self.ObjectName = handle, object_name
        self.widths = FakeDispatch(values, hook=hook)
        self._oleobj_ = self.widths


class FakeItems:
    def __init__(self, items):
        self.items = items

    @property
    def Count(self):
        return len(self.items)

    def Item(self, index):
        return self.items[index]


class FakeDoc:
    def __init__(self, items, hook=None):
        self.Name = "feedback-test.dwg"
        self.ModelSpace = FakeItems(items)
        self.events = []
        self.regen_error = None

    def StartUndoMark(self):
        self.events.append("undo_start")

    def EndUndoMark(self):
        self.events.append("undo_end")

    def Regen(self, mode):
        self.events.append(("regen", mode))
        if self.regen_error:
            raise self.regen_error


class RawComTests(unittest.TestCase):
    def test_dispid_resolved_by_name_every_time(self):
        obj = FakeDispatch({"LeftWidth": 150.0}, ids={"LeftWidth": 2})
        self.assertEqual(raw_com.get_property(obj, "LeftWidth")["dispid"], 2)
        obj.ids["LeftWidth"] = 77  # a different version / instance
        got = raw_com.get_property(obj, "LeftWidth")
        self.assertEqual((got["dispid"], got["value"]), (77, 150.0))
        self.assertEqual(obj.lookups, [(0, "LeftWidth"), (0, "LeftWidth")])
        self.assertEqual(obj.puts, [])

    def test_put_uses_the_get_obtained_dispid_only_when_supplied(self):
        obj = FakeDispatch({"Width": 1500.0}, ids={"Width": 31})
        result = raw_com.put_property(obj, "Width", 1500, 31.0)
        self.assertTrue(result["ok"], result)
        self.assertEqual(obj.lookups, [])
        self.assertEqual(obj.puts, [("Width", 1500.0)])
        raw_com.put_property(obj, "Width", 1400.0)
        self.assertEqual(obj.lookups, [(0, "Width")])

    def test_missing_property_is_structured_failure(self):
        obj = FakeDispatch({})
        self.assertFalse(raw_com.get_property(obj, "Width")["ok"])
        self.assertFalse(raw_com.put_property(obj, "Width", 1.0)["ok"])
        self.assertEqual(obj.puts, [])


class WallWidthTests(unittest.TestCase):
    def _run(self, wall, doc, fn, *args):
        with mock.patch.object(wall_width, "_active_document", return_value=doc), \
             mock.patch.object(wall_width, "is_owned_document", return_value=True):
            return fn(*args)

    def test_probe_reads_only_and_reports_three_values(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._get_wall_width_impl, "1a")
        self.assertTrue(out["ok"], out)
        self.assertFalse(out["mutated"])
        self.assertEqual(out["handle"], "1A")
        self.assertEqual(out["values"], {"left": 150.0, "right": 150.0, "total": 300.0})
        self.assertTrue(out["centered"] and out["sum_matches_total"])
        self.assertEqual([v["dispid"] for v in out["properties"].values()], [1, 2, 3])
        self.assertEqual(wall.widths.puts, [])
        self.assertEqual(doc.events, [])

    def test_centered_width_change_is_half_half_same_undo_group_and_readback(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 250.0)
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["changed"] and out["verified"] and out["undo_grouped"])
        self.assertEqual(wall.widths.puts, [("LeftWidth", 125.0), ("RightWidth", 125.0)])
        self.assertEqual(wall.widths.value["TotalWidth"], 250.0)
        self.assertEqual(out["total"], 250.0)
        self.assertEqual(doc.events, ["undo_start", ("regen", 1), "undo_end"])
        self.assertEqual([w["verified"] for w in out["writes"]], [True, True])

    def test_already_at_target_does_not_write_or_open_undo(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 300.0)
        self.assertTrue(out["ok"], out)
        self.assertFalse(out["changed"])
        self.assertEqual(wall.widths.puts, [])
        self.assertEqual(doc.events, [])

    def test_eccentric_or_inconsistent_wall_is_refused_without_any_put(self):
        for props in (
            {"LeftWidth": 100.0, "RightWidth": 200.0, "TotalWidth": 300.0},
            {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 400.0},
        ):
            with self.subTest(props=props):
                wall = FakeItem("1A", props)
                doc = FakeDoc([wall])
                out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 250.0)
                self.assertFalse(out["ok"])
                self.assertEqual(wall.widths.puts, [])
                self.assertEqual(doc.events, [])

    def test_missing_total_property_never_writes(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0})
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 250.0)
        self.assertFalse(out["ok"])
        self.assertEqual(wall.widths.puts, [])
        self.assertIn("未写入", out["error"])

    def test_second_put_raises_after_applying_then_rollback_restores_original(self):
        fail = {"armed": True}

        def hook(name, value, obj):
            if name == "RightWidth" and value == 100.0 and fail["armed"]:
                fail["armed"] = False
                obj.value[name] = value
                obj.value["TotalWidth"] = obj.value["LeftWidth"] + value
                raise RuntimeError("connection dropped after applying PUT")

        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0}, hook=hook)
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 200.0)
        self.assertFalse(out["ok"])
        self.assertFalse(out["partial"], out)
        self.assertTrue(out["rollback"]["ok"], out["rollback"])
        self.assertIn("RightWidth", out["error"])
        self.assertEqual(wall.widths.value, {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        self.assertEqual(len(out["writes"]), 2)
        self.assertTrue(out["writes"][0]["verified"])
        self.assertFalse(out["writes"][1]["verified"])
        self.assertEqual(doc.events, ["undo_start", ("regen", 1), "undo_end"])

    def test_failed_rollback_is_reported_partial_not_success(self):
        def hook(name, value, obj):
            if name == "RightWidth" and value == 100.0:
                obj.value[name] = value
                obj.value["TotalWidth"] = obj.value["LeftWidth"] + value
                raise RuntimeError("lost after apply")
            if name == "RightWidth" and value == 150.0:
                raise RuntimeError("cannot restore right side")

        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0}, hook=hook)
        doc = FakeDoc([wall])
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 200.0)
        self.assertFalse(out["ok"])
        self.assertTrue(out["partial"])
        self.assertFalse(out["rollback"]["ok"])
        self.assertEqual(wall.widths.value["LeftWidth"], 150.0)
        self.assertEqual(wall.widths.value["RightWidth"], 100.0)
        self.assertEqual(doc.events, ["undo_start", ("regen", 1), "undo_end"])

    def test_regen_failure_is_not_reported_as_verified(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        doc = FakeDoc([wall])
        doc.regen_error = RuntimeError("regen failed")
        out = self._run(wall, doc, wall_width._set_wall_width_impl, "1A", 200.0)
        self.assertFalse(out["ok"])
        self.assertFalse(out.get("verified", False))
        self.assertIn("rollback", out)
        self.assertEqual(wall.widths.value["TotalWidth"], 300.0)
        # First Regen is the failed write; the second belongs to rollback verification.
        self.assertEqual(doc.events, ["undo_start", ("regen", 1), ("regen", 1), "undo_end"])

    def test_foreign_drawing_is_refused_before_lookup(self):
        wall = FakeItem("1A", {"LeftWidth": 150.0, "RightWidth": 150.0, "TotalWidth": 300.0})
        doc = FakeDoc([wall])
        with mock.patch.object(wall_width, "_active_document", return_value=doc), \
             mock.patch.object(wall_width, "is_owned_document", return_value=False), \
             mock.patch.object(wall_width, "allow_foreign_document", return_value=False):
            with self.assertRaises(Exception):
                wall_width._set_wall_width_impl("1A", 200.0)
        self.assertEqual(wall.widths.lookups, [])
        self.assertEqual(doc.events, [])

    def test_public_input_validation_happens_before_com_dispatch(self):
        for bad in (0, -1, float("nan"), float("inf"), "x"):
            with self.subTest(bad=bad):
                with mock.patch.object(wall_width, "_com") as dispatch:
                    with self.assertRaises(Exception):
                        wall_width.set_wall_width("1A", bad)
                dispatch.assert_not_called()


class CopiedOpeningRefreshTests(unittest.TestCase):
    def test_reads_own_width_puts_same_value_then_regens_and_reads_back(self):
        opening = FakeItem("B2", {"Width": 1120.0}, object_name="TDbOpening")
        doc = FakeDoc([opening])
        out = template_clone._refresh_copied_opening(opening, doc)
        self.assertTrue(out["verified"], out)
        self.assertTrue(out["attempted"] and out["regen_ok"] and out["readback_ok"])
        self.assertEqual(out["width"], 1120.0)
        self.assertEqual(out["readback_width"], 1120.0)
        self.assertEqual(opening.widths.gets, ["Width", "Width"])
        self.assertEqual(opening.widths.puts, [("Width", 1120.0)])
        self.assertEqual(doc.events, [("regen", 1)])

    def test_missing_width_does_not_guess_or_put(self):
        opening = FakeItem("B2", {}, object_name="TDbOpening")
        doc = FakeDoc([opening])
        out = template_clone._refresh_copied_opening(opening, doc)
        self.assertFalse(out["verified"])
        self.assertFalse(out["attempted"])
        self.assertEqual(out["reason"], "width_unavailable")
        self.assertEqual(opening.widths.puts, [])
        self.assertEqual(doc.events, [])

    def test_non_opening_is_never_touched(self):
        wall = FakeItem("A1", {"Width": 300.0}, object_name="TDbWall")
        out = template_clone._refresh_copied_opening(wall, FakeDoc([wall]))
        self.assertEqual(out["reason"], "not_an_opening")
        self.assertEqual(wall.widths.lookups, [])
        self.assertEqual(wall.widths.puts, [])

    def test_put_error_is_not_masked_by_unchanged_readback(self):
        def hook(name, value, obj):
            raise RuntimeError("put rejected")

        opening = FakeItem("B2", {"Width": 1500.0}, object_name="TDbOpening", hook=hook)
        out = template_clone._refresh_copied_opening(opening, FakeDoc([opening]))
        self.assertFalse(out["verified"])
        self.assertTrue(out["attempted"])
        self.assertFalse(out["put_ok"])
        self.assertIn("put rejected", out["put_error"])

    def test_existing_handle_refresh_reports_verification_and_owner_guard(self):
        opening = FakeItem("b2", {"Width": 1500.0}, object_name="TDbOpening")
        doc = FakeDoc([opening])
        with mock.patch.object(template_clone, "_active_document", return_value=doc), \
             mock.patch.object(template_clone, "is_owned_document", return_value=True):
            out = template_clone._refresh_opening_handle_impl("B2")
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["mutated"] and out["verified"])
        self.assertEqual(out["handle"], "b2")
        with mock.patch.object(template_clone, "_active_document", return_value=doc), \
             mock.patch.object(template_clone, "is_owned_document", return_value=False), \
             mock.patch.object(template_clone, "allow_foreign_document", return_value=False):
            with self.assertRaises(Exception):
                template_clone._refresh_opening_handle_impl("B2")


class AxisGridTests(unittest.TestCase):
    def test_spacings_become_cumulative_offsets_and_bounds_cross_all_axes(self):
        g = axis_grid.build_axis_geometry(
            origin="1000,2000", x_spacings=[6000.0] * 4, y_spacings=[5000.0] * 3, extension=500.0)
        self.assertEqual(g["x_offsets"], [0.0, 6000.0, 12000.0, 18000.0, 24000.0])
        self.assertEqual(g["y_offsets"], [0.0, 5000.0, 10000.0, 15000.0])
        self.assertEqual((g["vertical_count"], g["horizontal_count"], g["axis_count"]), (5, 4, 9))
        self.assertEqual(g["bounds"], [1000.0, 2000.0, 25000.0, 17000.0])
        first, horizontal_first = g["segments"][0], g["segments"][5]
        self.assertEqual(first["start"], [1000.0, 1500.0])
        self.assertEqual(first["end"], [1000.0, 17500.0])
        self.assertEqual(horizontal_first["start"], [500.0, 2000.0])
        self.assertEqual(horizontal_first["end"], [25500.0, 2000.0])
        self.assertEqual(g["annotation_points"]["vertical"], [[1000.0, 9500.0], [25000.0, 9500.0]])
        self.assertEqual(g["annotation_points"]["horizontal"], [[13000.0, 2000.0], [13000.0, 17000.0]])

    def test_offsets_may_start_negative_but_must_increase(self):
        g = axis_grid.build_axis_geometry(origin=(0, 0), x_offsets=[-3000, 0, 2000], y_offsets=[0, 4000])
        self.assertEqual(g["bounds"], [-3000.0, 0.0, 2000.0, 4000.0])
        with self.assertRaises(Exception):
            axis_grid.build_axis_geometry(x_offsets=[0, 0], y_offsets=[0, 1000])
        with self.assertRaises(Exception):
            axis_grid.build_axis_geometry(x_offsets=[0, 1000], y_offsets=[0, 1000], x_spacings=[1000])
        with self.assertRaises(Exception):
            axis_grid.build_axis_geometry(x_spacings=[1000, -1], y_offsets=[0, 1000])
        with self.assertRaises(Exception):
            axis_grid.build_axis_geometry(x_offsets=[0, 1000], y_offsets=[])
        with self.assertRaises(Exception):
            axis_grid.build_axis_geometry(x_offsets=[math.inf], y_offsets=[0])


class FakeLine:
    next_handle = 100

    def __init__(self, start, end, layer="0"):
        type(self).next_handle += 1
        self.Handle, self.ObjectName, self.Layer = format(type(self).next_handle, "X"), "AcDbLine", layer
        self.start, self.end = start, end

    def Delete(self):
        self.Layer = "DELETED"


class FakePlainEntity:
    next_handle = 1000

    def __init__(self, object_name, **props):
        type(self).next_handle += 1
        self.Handle, self.ObjectName, self.Layer = format(type(self).next_handle, "X"), object_name, "0"
        for key, value in props.items():
            setattr(self, key, value)

    def Delete(self):
        self.Layer = "DELETED"


class FakeLayerTable:
    def __init__(self, doc):
        self.doc = doc
        self.names = {"0"}
        self.item_attempts = 0
        self.add_attempts = 0
        self.fail_busy_item = False
        self.fail_busy_add = False

    def Item(self, name):
        self.item_attempts += 1
        if self.fail_busy_item:
            self.fail_busy_item = False
            exc = RuntimeError("layer table is busy")
            exc.hresult = -2147418111
            raise exc
        if name not in self.names:
            raise KeyError(name)
        return name

    def Add(self, name):
        self.add_attempts += 1
        if self.fail_busy_add:
            self.fail_busy_add = False
            exc = RuntimeError("layer add is busy")
            exc.hresult = -2147418111
            raise exc
        self.names.add(name)
        return name


class FakeSpace(FakeItems):
    def __init__(self, doc):
        super().__init__([])
        self.doc = doc

    def AddLine(self, start, end):
        attempt = len(self.doc.add_attempts) + 1
        self.doc.add_attempts.append(attempt)
        if getattr(self.doc, "busy_add_times", 0) > 0:
            self.doc.busy_add_times -= 1
            exc = RuntimeError("AddLine is busy")
            exc.hresult = -2147418111
            raise exc
        if self.doc.fail_on_add == attempt:
            raise RuntimeError("AddLine rejected")
        line = FakeLine(start, end)
        self.items.append(line)
        self.doc.added.append(line)
        return line

    def AddCircle(self, center, radius):
        circle = FakePlainEntity("AcDbCircle", Center=center, Radius=radius)
        self.items.append(circle)
        self.doc.added.append(circle)
        return circle

    def AddText(self, text, insertion, height):
        self.doc.text_attempts += 1
        if self.doc.fail_text_on == self.doc.text_attempts:
            raise RuntimeError("AddText rejected")
        item = FakePlainEntity("AcDbText", TextString=text, InsertionPoint=insertion, Height=height)
        self.items.append(item)
        self.doc.added.append(item)
        return item


class FakeCadDoc:
    def __init__(self, fail_on_add=None):
        self.Name = "axis-test.dwg"
        self.added, self.add_attempts, self.events = [], [], []
        self.fail_on_add = fail_on_add
        self.fail_text_on = None
        self.text_attempts = 0
        self.ModelSpace = FakeSpace(self)
        self.Layers = FakeLayerTable(self)

    def Regen(self, mode):
        self.events.append(("regen", mode))


class AxisDrawingTests(unittest.TestCase):
    def setUp(self):
        self.doc = FakeCadDoc()
        self.patches = [
            mock.patch.object(axis_grid, "_active_document", return_value=self.doc),
            mock.patch.object(axis_grid, "is_owned_document", return_value=True),
            mock.patch("t20_arch_mcp.template_clone._vpt", side_effect=lambda x, y, z=0: (x, y, z)),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_draw_creates_native_lines_on_dote_and_verifies_delta(self):
        g = axis_grid.build_axis_geometry(x_spacings=[6000] * 4, y_spacings=[5000] * 3)
        out = axis_grid._draw_axes_impl(g["segments"])
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["attempted_count"], out["created_count"], out["failed_count"]), (9, 9, 0))
        self.assertEqual((out["dote_lines_before"], out["dote_lines_after"], out["dote_lines_delta"]), (0, 9, 9))
        self.assertTrue(out["layer_created"])
        self.assertFalse(out["partial"])
        self.assertTrue(all(a["ok"] and a["layer"] == "DOTE" for a in out["axes"]))
        self.assertEqual(len({a["handle"] for a in out["axes"]}), 9)
        self.assertEqual(self.doc.events, [("regen", 1)])
        self.assertEqual(self.doc.added[0].start, (0.0, 0.0, 0.0))
        self.assertEqual(self.doc.added[0].end, (0.0, 15000.0, 0.0))

    def test_transient_busy_layer_lookup_and_add_are_retried(self):
        self.doc.Layers.fail_busy_item = True
        self.doc.Layers.fail_busy_add = True
        g = axis_grid.build_axis_geometry(x_offsets=[0, 6000], y_offsets=[0, 5000])
        with mock.patch("t20_arch_mcp.axis_grid.time.sleep"):
            out = axis_grid._draw_axes_impl(g["segments"])
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["layer_created"])
        self.assertEqual(out["created_count"], 4)
        self.assertEqual(self.doc.Layers.item_attempts, 3)
        self.assertEqual(self.doc.Layers.add_attempts, 2)

    def test_transient_busy_addline_is_retried_without_partial_failure(self):
        self.doc.busy_add_times = 1
        g = axis_grid.build_axis_geometry(x_offsets=[0, 6000], y_offsets=[0, 5000])
        with mock.patch("t20_arch_mcp.axis_grid.time.sleep"):
            out = axis_grid._draw_axes_impl(g["segments"])
        self.assertTrue(out["ok"], out)
        self.assertFalse(out["partial"])
        self.assertEqual(out["created_count"], 4)
        self.assertEqual(len(self.doc.added), 4)
        self.assertEqual(len(self.doc.add_attempts), 5)

    def test_transient_busy_handle_and_layer_reads_are_retried(self):
        class BusyRead(Exception):
            hresult = -2147418111

        class BusyLine:
            ObjectName = "AcDbLine"

            def __init__(self, handle):
                self._handle, self._layer = handle, "0"
                self.busy_handle_reads, self.busy_layer_reads = 1, 1

            @property
            def Handle(self):
                if self.busy_handle_reads:
                    self.busy_handle_reads -= 1
                    raise BusyRead("handle read is busy")
                return self._handle

            @property
            def Layer(self):
                if self.busy_layer_reads:
                    self.busy_layer_reads -= 1
                    raise BusyRead("layer read is busy")
                return self._layer

            @Layer.setter
            def Layer(self, value):
                self._layer = value

        counter = {"n": 0}

        def add_line(start, end):
            counter["n"] += 1
            line = BusyLine(f"A{counter['n']}")
            self.doc.ModelSpace.items.append(line)
            self.doc.added.append(line)
            return line

        self.doc.ModelSpace.AddLine = add_line
        g = axis_grid.build_axis_geometry(x_offsets=[0], y_offsets=[0, 5000])
        with mock.patch("t20_arch_mcp.axis_grid.time.sleep"):
            out = axis_grid._draw_axes_impl(g["segments"])
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["created_count"], out["dote_lines_after"]), (3, 3))
        self.assertTrue(all(a["layer"] == "DOTE" for a in out["axes"]))
        self.assertEqual([a["handle"] for a in out["axes"]], ["A1", "A2", "A3"])

    def test_dote_line_count_retries_when_item_read_is_busy(self):
        class BusyRead(Exception):
            hresult = -2147418111

        original_item = self.doc.ModelSpace.Item
        state = {"busy": 1}

        def flaky_item(index):
            if state["busy"]:
                state["busy"] -= 1
                raise BusyRead("item read is busy")
            return original_item(index)

        self.doc.ModelSpace.Item = flaky_item
        g = axis_grid.build_axis_geometry(x_offsets=[0], y_offsets=[0, 5000])
        with mock.patch("t20_arch_mcp.axis_grid.time.sleep"):
            out = axis_grid._draw_axes_impl(g["segments"])
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["dote_lines_before"], out["dote_lines_after"]), (0, 3))
        self.assertEqual(state["busy"], 0)

    def test_one_failed_add_is_partial_and_not_verified(self):
        doc = FakeCadDoc(fail_on_add=2)
        with mock.patch.object(axis_grid, "_active_document", return_value=doc):
            g = axis_grid.build_axis_geometry(x_spacings=[6000] * 4, y_spacings=[5000] * 3)
            out = axis_grid._draw_axes_impl(g["segments"])
        self.assertFalse(out["ok"])
        self.assertTrue(out["partial"])
        self.assertEqual((out["created_count"], out["failed_count"]), (8, 1))
        self.assertEqual(out["dote_lines_delta"], 8)
        self.assertFalse(out["axes"][1]["ok"])
        self.assertEqual(len(doc.added), 8)

    def test_draw_plus_two_direction_annotations_and_one_failure_is_partial(self):
        calls = []

        def annotate(first, last, timeout):
            calls.append((first, last, timeout))
            return {"ok": len(calls) == 1, "success": len(calls) == 1, "verify_type": "TCH_AXIS_LABEL"}

        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: fn(*a)), \
             mock.patch.object(axis_grid, "annotate_axis_span", side_effect=annotate):
            out = axis_grid.create_custom_axis_grid(
                origin="1000,2000", x_spacings=[6000] * 4, y_spacings=[5000] * 3, extension=500,
                annotation_timeout=17.0, plain_fallback=False)
        self.assertFalse(out["ok"])
        self.assertTrue(out["partial"] and out["annotation_incomplete"])
        self.assertEqual(out["annotation_ok_count"], 1)
        self.assertEqual(out["geometry"]["axis_count"], 9)
        self.assertEqual([a["direction"] for a in out["annotations"]], ["vertical", "horizontal"])
        self.assertEqual(calls[0], ([1000.0, 9500.0], [25000.0, 9500.0], 17.0))
        self.assertEqual(calls[1], ([13000.0, 2000.0], [13000.0, 17000.0], 17.0))

    def test_annotation_not_sent_when_line_drawing_fails(self):
        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: {"ok": False, "error": "no lines"}), \
             mock.patch.object(axis_grid, "annotate_axis_span") as annotate:
            out = axis_grid.create_custom_axis_grid(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        self.assertFalse(out["ok"])
        self.assertIn("annotation_skipped", out)
        annotate.assert_not_called()

    def test_single_axis_direction_is_not_sent_to_batch_annotator(self):
        def annotate(first, last, timeout):
            return {"ok": True, "success": True}

        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: fn(*a)), \
             mock.patch.object(axis_grid, "annotate_axis_span", side_effect=annotate) as call:
            out = axis_grid.create_custom_axis_grid(x_offsets=[0, 6000], y_offsets=[0])
        self.assertEqual(call.call_count, 1)
        self.assertTrue(any("horizontal" in msg and "annotate_single_axis" in msg for msg in out["annotation_skipped"]))
        self.assertEqual(out["annotation_ok_count"], 1)
        self.assertFalse(out["ok"])
        self.assertTrue(out["annotation_incomplete"])
        self.assertEqual(out["created_count"], 3)

    def test_plain_fallback_draws_bubbles_leaders_and_spans_with_readback(self):
        g = axis_grid.build_axis_geometry(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        v = axis_grid._draw_plain_axis_annotations_impl(g, "vertical")
        self.assertTrue(v["ok"], v)
        self.assertTrue(v["fallback"] and v["verified"])
        self.assertEqual(v["command"], "PLAIN_AXIS_FALLBACK")
        self.assertEqual((v["attempted_count"], v["created_count"], v["failed_count"]), (11, 11, 0))
        self.assertEqual(v["type_deltas"], {"TEXT": 5, "CIRCLE": 3, "LINE": 3})
        self.assertEqual([i["text"] for i in v["items"] if i["kind"] == "TEXT"],
                         ["1", "2", "3", "6000", "6000"])
        self.assertTrue(all(i["layer"] == axis_grid.PLAIN_AXIS_LAYER for i in v["items"]))
        self.assertEqual(sum(1 for i in self.doc.added if i.ObjectName == "AcDbLine"), 3)
        h = axis_grid._draw_plain_axis_annotations_impl(g, "horizontal")
        self.assertTrue(h["ok"], h)
        self.assertEqual([i["text"] for i in h["items"] if i["kind"] == "TEXT"],
                         ["A", "B", "C", "5000", "5000"])
        self.assertEqual(h["type_deltas"], {"TEXT": 5, "CIRCLE": 3, "LINE": 3})
        # Both directions coexist on their own layer; DOTE line counting is untouched.
        self.assertEqual(axis_grid._plain_axis_counts(self.doc, axis_grid.PLAIN_AXIS_LAYER),
                         {"TEXT": 10, "CIRCLE": 6, "LINE": 6})
        self.assertEqual(axis_grid._dote_line_count(self.doc), 0)

    def test_auto_fallback_marks_compat_verified_not_native(self):
        native = {"ok": False, "success": False, "command": "TAxisDim2p", "error": "选择无效"}
        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: fn(*a)), \
             mock.patch.object(axis_grid, "annotate_axis_span", return_value=dict(native)) as call:
            out = axis_grid.create_custom_axis_grid(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        self.assertTrue(out["ok"], out)
        self.assertFalse(out.get("annotation_incomplete", False))
        self.assertEqual(call.call_count, 2)
        self.assertEqual((out["annotation_ok_count"], out["annotation_native_ok_count"],
                          out["annotation_fallback_ok_count"]), (2, 0, 2))
        self.assertTrue(out["plain_fallback_requested"])
        for a in out["annotations"]:
            self.assertTrue(a["ok"] and a["native_ok"] is False)
            self.assertEqual(a["verified_by"], "plain_compat")
            self.assertTrue(a["fallback"]["ok"])
            self.assertEqual(a["command"], "TAxisDim2p")
            self.assertEqual(a["fallback"]["command"], "PLAIN_AXIS_FALLBACK")
        self.assertEqual(out["created_count"], 6)
        self.assertEqual(axis_grid._dote_line_count(self.doc), 6)
        self.assertEqual(axis_grid._plain_axis_counts(self.doc, axis_grid.PLAIN_AXIS_LAYER),
                         {"TEXT": 10, "CIRCLE": 6, "LINE": 6})

    def test_failed_fallback_is_partial_and_never_reported_as_success(self):
        self.doc.fail_text_on = 2
        native = {"ok": False, "success": False, "command": "TAxisDim2p"}
        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: fn(*a)), \
             mock.patch.object(axis_grid, "annotate_axis_span", return_value=dict(native)):
            out = axis_grid.create_custom_axis_grid(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        self.assertFalse(out["ok"])
        self.assertTrue(out["annotation_incomplete"] and out["partial"])
        self.assertEqual((out["annotation_ok_count"], out["annotation_fallback_ok_count"]), (1, 1))
        bad = out["annotations"][0]
        self.assertFalse(bad["native_ok"] or bad["ok"])
        self.assertFalse(bad["fallback"]["ok"])
        self.assertTrue(bad["fallback"]["partial"])
        self.assertEqual((bad["fallback"]["created_count"], bad["fallback"]["failed_count"]), (10, 1))
        self.assertIn("AddText rejected", bad["fallback"]["errors"][0])
        self.assertIn("兼容标注均未通过校验", out["error"])

    def test_native_success_does_not_invoke_plain_fallback(self):
        native = {"ok": True, "success": True, "command": "TAxisDim2p"}
        with mock.patch.object(axis_grid, "_com", side_effect=lambda fn, *a, **kw: fn(*a)), \
             mock.patch.object(axis_grid, "annotate_axis_span", return_value=dict(native)), \
             mock.patch.object(axis_grid, "_plain_axis_fallback") as fallback:
            out = axis_grid.create_custom_axis_grid(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        self.assertTrue(out["ok"])
        fallback.assert_not_called()
        self.assertEqual((out["annotation_native_ok_count"], out["annotation_fallback_ok_count"]), (2, 0))
        self.assertEqual(axis_grid._plain_axis_counts(self.doc, axis_grid.PLAIN_AXIS_LAYER),
                         {"TEXT": 0, "CIRCLE": 0, "LINE": 0})

    def test_busy_document_name_readback_does_not_undo_completed_axis_work(self):
        class BusyNameDoc(FakeCadDoc):
            @property
            def Name(self):
                raise RuntimeError("Call was rejected by callee")

            @Name.setter
            def Name(self, value):
                pass

        doc = BusyNameDoc()
        g = axis_grid.build_axis_geometry(x_spacings=[6000, 6000], y_spacings=[5000, 5000])
        with mock.patch.object(axis_grid, "_active_document", return_value=doc):
            drawn = axis_grid._draw_axes_impl(g["segments"])
            compat = axis_grid._draw_plain_axis_annotations_impl(g, "vertical")
        self.assertTrue(drawn["ok"], drawn)
        self.assertTrue(compat["ok"], compat)
        self.assertEqual(drawn["document"], "")
        self.assertEqual(compat["document"], "")

    def test_transient_rpc_rejection_after_regen_retries_readback_without_redrawing(self):
        class BusyRead(Exception):
            hresult = -2147418111

        class BusyAfterRegenSpace(FakeSpace):
            @property
            def Count(self):
                if ("regen", 1) in self.doc.events and self.doc.busy_reads > 0:
                    self.doc.busy_reads -= 1
                    raise BusyRead("Call was rejected by callee")
                return len(self.items)

        doc = FakeCadDoc()
        doc.busy_reads = 2
        doc.ModelSpace = BusyAfterRegenSpace(doc)
        doc.Layers.Add(axis_grid.PLAIN_AXIS_LAYER)
        g = axis_grid.build_axis_geometry(x_spacings=[6000] * 2, y_spacings=[5000] * 2)
        with mock.patch.object(axis_grid, "_active_document", return_value=doc), \
             mock.patch.object(axis_grid.time, "sleep") as sleep:
            out = axis_grid._draw_plain_axis_annotations_impl(g, "vertical")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["after_counts"], out["expected_type_counts"])
        self.assertEqual((out["created_count"], out["attempted_count"]), (11, 11))
        self.assertEqual(len(doc.added), 11)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(sleep.call_args.args, (0.25,))
        self.assertEqual(doc.busy_reads, 0)


class TianzhengPointCommandTests(unittest.TestCase):
    def test_axis_span_input_order_and_label_check(self):
        with mock.patch.object(tianzheng_runner, "run_command",
                               return_value={"success": True, "type_deltas": {"TCH_AXIS_LABEL": 2}}) as run:
            out = axis_grid.annotate_axis_span("0,5000", "24000,5000", timeout_seconds=12.0)
        self.assertTrue(out["ok"])
        run.assert_called_once_with("TAxisDim2p", ["0,5000", "24000,5000", ""],
                                    verify_type="TCH_AXIS_LABEL", timeout=12.0)

    def test_single_axis_uses_taxis_dimp_and_only_claims_runner_success(self):
        with mock.patch.object(tianzheng_runner, "run_command",
                               return_value={"success": False, "error": "bad point"}) as run:
            out = axis_grid.annotate_single_axis("0,5000", timeout_seconds=9.0)
        self.assertFalse(out["ok"])
        self.assertEqual(run.call_args.args,
                         ("TAxisDimp", ["0,5000"],))
        self.assertEqual(run.call_args.kwargs, {"verify_type": "TCH_AXIS_LABEL", "timeout": 9.0})

    def test_parking_create_finishes_point_input_with_enter_and_uses_model_delta(self):
        with mock.patch.object(tianzheng_runner, "run_command",
                               return_value={"success": True, "counts": {"delta": 5}}) as run:
            out = parking.create_parking_spaces("0,0", "6000,2500", timeout_seconds=22.0)
        self.assertTrue(out["ok"])
        run.assert_called_once_with("TParkingSpace", ["0,0", "6000,2500", ""],
                                    verify_type=None, timeout=22.0)

    def test_parking_numbering_sends_corners_enter_side_and_checks_text(self):
        with mock.patch.object(tianzheng_runner, "resolve_command",
                               return_value={"ok": True, "command": "TParkingNumber_C"}) as probe, \
             mock.patch.object(tianzheng_runner, "run_command",
                               return_value={"success": True, "type_deltas": {"TCH_TEXT": 5}}) as run:
            out = parking.number_parking_spaces("0,0", "7000,5000", "3000,2500", timeout_seconds=33.0)
        self.assertTrue(out["ok"])
        probe.assert_called_once_with(("TParkingNumber", "TParkingNumber_C"))
        run.assert_called_once_with("TParkingNumber_C", ["0,0", "7000,5000", "", "3000,2500"],
                                    verify_type="TCH_TEXT", timeout=33.0, retry_unaccepted=True)
        self.assertIn("TCH_TEXT", out["input_note"])

    def test_parking_numbering_uses_runtime_t20_command_without_extra_fallback(self):
        with mock.patch.object(tianzheng_runner, "resolve_command",
                               return_value={"ok": True, "command": "TParkingNumber"}), \
             mock.patch.object(tianzheng_runner, "run_command",
                               return_value={"success": True, "type_deltas": {"TDBTEXT": 12}}) as run:
            out = parking.number_parking_spaces("-100,-100", "29000,5400", "15000,-1000", timeout_seconds=33.0)
        self.assertTrue(out["ok"])
        run.assert_called_once_with("TParkingNumber", ["-100,-100", "29000,5400", "", "15000,-1000"],
                                    verify_type="TCH_TEXT", timeout=33.0, retry_unaccepted=True)
        self.assertEqual(out["command"], "TParkingNumber")

    def test_parking_numbering_failure_is_not_success(self):
        with mock.patch.object(tianzheng_runner, "resolve_command",
                               return_value={"ok": True, "command": "TParkingNumber"}), \
             mock.patch.object(tianzheng_runner, "run_command", return_value={"success": False, "error": "选不到车位"}):
            out = parking.number_parking_spaces("0,0", "7000,5000", "3000,2500")
        self.assertFalse(out["ok"])

    def test_parking_numbering_does_not_send_command_when_probe_finds_none(self):
        with mock.patch.object(tianzheng_runner, "resolve_command",
                               return_value={"ok": False, "command": None, "error": "未注册"}), \
             mock.patch.object(tianzheng_runner, "run_command") as run:
            out = parking.number_parking_spaces("0,0", "7000,5000", "3000,2500")
        self.assertFalse(out["ok"])
        self.assertFalse(out["success"])
        self.assertEqual(out["command_candidates"], ["TParkingNumber", "TParkingNumber_C"])
        run.assert_not_called()


class FakeCommandProbeDoc:
    Name = "probe-test.dwg"

    def __init__(self, registered):
        self.registered, self.expressions, self.last_prompt = set(registered), [], ""

    def SendCommand(self, expression):
        self.expressions.append(expression)
        match = re.search(r'\(getcname "([^"]+)"\)', expression)
        registered = bool(match and match.group(1) in self.registered)
        self.last_prompt = "T20PROBEAVAILABLE" if registered else "T20PROBEMISSING"
        self.last_prompt *= 2  # LASTPROMPT may echo the same marker twice

    def GetVariable(self, name):
        assert name == "LASTPROMPT"
        return self.last_prompt


class CommandResolutionTests(unittest.TestCase):
    def _resolve(self, doc, candidates=("TParkingNumber", "TParkingNumber_C")):
        with mock.patch.object(tianzheng_runner, "_attach_app", return_value=object()), \
             mock.patch.object(tianzheng_runner, "_active_document", return_value=doc), \
             mock.patch.object(tianzheng_runner, "is_owned_document", return_value=True), \
             mock.patch.object(tianzheng_runner, "clear_pending", return_value={}), \
             mock.patch.object(tianzheng_runner, "_wait_quiescent", return_value=True):
            return tianzheng_runner._resolve_command_impl(list(candidates))

    def test_t20_first_candidate_found_and_no_fallback_probe(self):
        doc = FakeCommandProbeDoc({"TParkingNumber"})
        out = self._resolve(doc)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["command"], "TParkingNumber")
        self.assertEqual(len(doc.expressions), 1)
        self.assertIn('(getcname "TParkingNumber")', doc.expressions[0])

    def test_t30_second_candidate_found_after_first_missing(self):
        doc = FakeCommandProbeDoc({"TParkingNumber_C"})
        out = self._resolve(doc)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["command"], "TParkingNumber_C")
        self.assertEqual(len(doc.expressions), 2)
        self.assertEqual([x["available"] for x in out["checked"]], [False, True])

    def test_unknown_probe_output_fails_closed(self):
        doc = FakeCommandProbeDoc({"TParkingNumber"})
        def send(expression):
            doc.expressions.append(expression)
            doc.last_prompt = "garbled"
        doc.SendCommand = send
        out = self._resolve(doc)
        self.assertFalse(out["ok"])
        self.assertIsNone(out["command"])
        self.assertIn("无法", out["error"])

    def test_none_found_is_reported_after_all_candidates(self):
        doc = FakeCommandProbeDoc(set())
        out = self._resolve(doc)
        self.assertFalse(out["ok"])
        self.assertEqual(len(doc.expressions), 2)
        self.assertIn("TParkingNumber_C", out["error"])

    def test_invalid_command_name_never_reaches_sendcommand(self):
        doc = FakeCommandProbeDoc(set())
        with self.assertRaises(ValueError):
            self._resolve(doc, candidates=['TParkingNumber"); (command "ERASE"'])
        self.assertEqual(doc.expressions, [])


class SilentPostRetryTests(unittest.TestCase):
    """Opt-in recovery for a PostCommand that was accepted by COM but never ran."""

    def test_unaccepted_dispatch_is_reprobed_before_a_fresh_round(self):
        results = [
            {"success": False, "dispatch_accepted": False, "dispatch_attempts": 3},
            {"success": True, "dispatch_accepted": True, "dispatch_attempts": 1},
        ]
        with mock.patch.object(tianzheng_runner, "_com", side_effect=lambda *a, **k: results.pop(0)) as com, \
             mock.patch.object(tianzheng_runner, "resolve_command",
                               return_value={"ok": True, "command": "TParkingNumber"}) as probe:
            out = tianzheng_runner.run_command(
                "TParkingNumber", ["-100,-100", "29000,5400", "", "15000,-1000"],
                verify_type="TCH_TEXT", retry_unaccepted=True,
            )
        self.assertTrue(out["success"])
        self.assertEqual(out["dispatch_rounds"], 2)
        self.assertEqual(com.call_count, 2)
        probe.assert_called_once_with(["TParkingNumber"])

    def test_retry_is_bounded_and_stops_when_the_probe_fails(self):
        failed = {"success": False, "dispatch_accepted": False}
        with mock.patch.object(tianzheng_runner, "_com", return_value=failed) as com, \
             mock.patch.object(tianzheng_runner, "resolve_command",
                               side_effect=[{"ok": True}, {"ok": False, "error": "未注册"}]) as probe:
            out = tianzheng_runner.run_command("TParkingNumber", retry_unaccepted=True)
        self.assertFalse(out["success"])
        self.assertEqual(com.call_count, 2)
        self.assertEqual(probe.call_count, 2)
        self.assertEqual(out["retry_probe"]["error"], "未注册")

    def test_default_mode_does_not_retry_or_probe(self):
        failed = {"success": False, "dispatch_accepted": False}
        with mock.patch.object(tianzheng_runner, "_com", return_value=failed) as com, \
             mock.patch.object(tianzheng_runner, "resolve_command") as probe:
            out = tianzheng_runner.run_command("TParkingNumber")
        self.assertFalse(out["success"])
        self.assertEqual(com.call_count, 1)
        probe.assert_not_called()


class NaturalLanguageWallWidthTests(unittest.TestCase):
    def test_explicit_handle_and_mm_thickness(self):
        plan = nl_parser.parse("把句柄 A1B2 的墙厚改为 300 mm")
        self.assertTrue(plan.ok, [i.to_dict() for i in plan.issues])
        self.assertEqual(plan.intent, "wall_width")
        self.assertEqual(plan.backend, "wall_width")
        self.assertEqual(plan.params, {"handle": "A1B2", "thickness": 300.0})
        self.assertIsNone(plan.command)
        self.assertIn("T30", plan.note)

    def test_lowercase_hex_prefix_and_metre_conversion(self):
        plan = nl_parser.parse("将 handle 0x1a2b 的墙厚设为 0.25 米")
        self.assertTrue(plan.ok, [i.to_dict() for i in plan.issues])
        self.assertEqual(plan.params, {"handle": "1A2B", "thickness": 250.0})

    def test_missing_handle_or_thickness_is_blocked_at_parse_stage(self):
        plan = nl_parser.parse("把墙厚改为 300")
        self.assertFalse(plan.ok)
        self.assertTrue(any(i.code == "MISSING_PARAMETER" and i.field == "handle" for i in plan.issues))
        plan = nl_parser.parse("改墙厚 句柄 A1B2")
        self.assertFalse(plan.ok)
        self.assertTrue(any(i.code == "MISSING_PARAMETER" and i.field == "thickness" for i in plan.issues))
        for text in ("把句柄 A1B2 的墙厚改为 0", "把句柄 A1B2 的墙厚改为 -5"):
            with self.subTest(text=text):
                plan = nl_parser.parse(text)
                self.assertFalse(plan.ok)
                self.assertTrue(any(i.code == "INVALID_NUMBER" for i in plan.issues))

    def test_dispatch_passes_same_thickness_and_summary_reports_readback(self):
        plan = nl_parser.parse("把句柄 A1B2 的墙厚改为 200")
        raw = {"ok": True, "changed": True, "verified": True, "total": 200.0,
               "after": {"LeftWidth": 100.0, "RightWidth": 100.0, "TotalWidth": 200.0}}
        with mock.patch("t20_arch_mcp.wall_width.set_wall_width", return_value=raw) as set_width:
            out = nl_dispatch.execute("把句柄 A1B2 的墙厚改为 200", auto_create_drawing=False)
        set_width.assert_called_once_with("A1B2", 200.0)
        self.assertTrue(out["ok"], out)
        self.assertIn("200", out["summary"])
        self.assertIn("读回校验", out["summary"])

    def test_failed_partial_wall_write_is_not_automatically_retried(self):
        raw = {"ok": False, "partial": True, "error": "RightWidth 写入或回读校验失败"}
        with mock.patch("t20_arch_mcp.wall_width.set_wall_width", return_value=raw) as set_width:
            out = nl_dispatch.execute("把句柄 A1B2 的墙厚改为 200", auto_create_drawing=False)
        self.assertFalse(out["ok"])
        self.assertEqual(set_width.call_count, 1)
        self.assertIn("失败", out["summary"])
        self.assertEqual(out["errors"][0]["message"], raw["error"])


if __name__ == "__main__":
    unittest.main()
