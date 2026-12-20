"""Choose the Tianzheng template for the product that is actually running."""
import unittest
from unittest import mock

from t20_arch_mcp import env_check


class TemplateSelectionTests(unittest.TestCase):
    def setUp(self):
        self.roots = [r"C:\\Tangent\\TArchT30V1", r"C:\\Tangent\\TArchT20V10"]
        self.products = {
            self.roots[0]: {"product": "T30天正建筑软件 T30-Arch V1.0"},
            self.roots[1]: {"product": "T20天正建筑软件 T20-Arch V10.0"},
        }

    def _pick(self, hint):
        with mock.patch.object(env_check, "find_tianzheng_roots", return_value=self.roots), \
             mock.patch.object(env_check, "folder_for_autocad", return_value="sys24x64"), \
             mock.patch.object(env_check, "read_product_info",
                               side_effect=lambda root: self.products[root]), \
             mock.patch("t20_arch_mcp.env_check.os.path.isfile", return_value=True):
            return env_check.template_for_autocad("24.1s (LMS Tech)", hint)

    def test_running_t20_caption_prefers_t20_template_over_first_root(self):
        path = self._pick("T20天正建筑软件 V10.0 For Autodesk AutoCAD 2022 - [x.dwg]")
        self.assertEqual(path, self.roots[1] + "\\sys24x64\\ACAD.DWT")

    def test_running_t30_caption_prefers_t30_template(self):
        path = self._pick("T30天正建筑软件 T30-Arch V1.0 For Autodesk AutoCAD 2022")
        self.assertEqual(path, self.roots[0] + "\\sys24x64\\ACAD.DWT")

    def test_unknown_hint_keeps_discovery_order_as_fallback(self):
        path = self._pick(None)
        self.assertEqual(path, self.roots[0] + "\\sys24x64\\ACAD.DWT")


if __name__ == "__main__":
    unittest.main()
