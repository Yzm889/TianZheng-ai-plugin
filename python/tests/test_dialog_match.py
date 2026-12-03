"""对话框按钮匹配回归：天正「确  定」的两个空格 + 隐藏按钮。

实测背景（2026-12-03，T30 V2 / AutoCAD 2022）：
  门窗参数对话框把按钮画成「确  定」「取  消」（中间两个空格），而且
  `IsWindowVisible` 对它们返回 False。旧实现用 `.strip()` 只去首尾空白、
  又强制要求 visible，于是 find_button 永远返回 None，每次 MC 都报
  「对话框没有关闭（确定未生效）」。
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from t20_arch_mcp import dialog  # noqa: E402


def _btn(hwnd, text, ctrl_id, visible=True, enabled=True):
    return {"hwnd": hwnd, "class": "Button", "text": text, "id": ctrl_id,
            "visible": visible, "enabled": enabled}


class TestNormCaption(unittest.TestCase):
    def test_strips_internal_ascii_spaces(self):
        self.assertEqual(dialog._norm_caption("确  定"), "确定")

    def test_strips_fullwidth_space(self):
        self.assertEqual(dialog._norm_caption("取　消"), "取消")

    def test_none_and_empty(self):
        self.assertEqual(dialog._norm_caption(None), "")
        self.assertEqual(dialog._norm_caption("  "), "")


class TestFindButton(unittest.TestCase):
    def _patch(self, controls):
        return mock.patch.object(dialog, "child_controls", return_value=controls)

    def test_matches_caption_with_two_spaces(self):
        with self._patch([_btn(1, "确  定", 1)]):
            ctrl = dialog.find_button(999, "确定")
        self.assertIsNotNone(ctrl)
        self.assertEqual(ctrl["id"], 1)

    def test_visible_button_preferred(self):
        with self._patch([_btn(1, "确  定", 1, visible=False),
                          _btn(2, "确定", 1, visible=True)]):
            ctrl = dialog.find_button(999, "确定")
        self.assertEqual(ctrl["hwnd"], 2)

    def test_hidden_but_enabled_button_accepted(self):
        # 实测：门窗对话框的确定按钮 IsWindowVisible=False，但 WM_COMMAND 仍可点
        with self._patch([_btn(1, "确  定", 1, visible=False)]):
            ctrl = dialog.find_button(999, "确定")
        self.assertIsNotNone(ctrl)
        self.assertEqual(ctrl["hwnd"], 1)

    def test_disabled_hidden_button_rejected(self):
        with self._patch([_btn(1, "确  定", 1, visible=False, enabled=False)]):
            self.assertIsNone(dialog.find_button(999, "确定"))

    def test_missing_caption_returns_none(self):
        with self._patch([_btn(1, "确  定", 1)]):
            self.assertIsNone(dialog.find_button(999, "插入"))


class TestFindButtonById(unittest.TestCase):
    def _patch(self, controls):
        return mock.patch.object(dialog, "child_controls", return_value=controls)

    def test_finds_idok_even_when_hidden(self):
        with self._patch([_btn(1, "确  定", 1, visible=False)]):
            ctrl = dialog.find_button_by_id(999, 1)
        self.assertIsNotNone(ctrl)
        self.assertEqual(ctrl["id"], 1)

    def test_unknown_id_returns_none(self):
        with self._patch([_btn(1, "确  定", 1)]):
            self.assertIsNone(dialog.find_button_by_id(999, 42))


class TestWaitClosed(unittest.TestCase):
    def test_returns_true_immediately_when_already_closed(self):
        with mock.patch.object(dialog, "dialog_visible", return_value=False):
            self.assertTrue(dialog._wait_closed(999, timeout=0.1))

    def test_times_out_when_still_visible(self):
        with mock.patch.object(dialog, "dialog_visible", return_value=True):
            self.assertFalse(dialog._wait_closed(999, timeout=0.2, poll=0.05))


if __name__ == "__main__":
    unittest.main()
