"""Guard the source entry point and both asset layouts across package moves."""
import ast
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deskpanel.agent import read_page
from deskpanel.resources import asset_root
from deskpanel.studio.branding import _launcher_files


class PackageLayoutTests(unittest.TestCase):
    def test_package_has_no_flat_module_imports(self):
        for source in (ROOT / "deskpanel").rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                self.assertFalse(any(name.startswith("deskpanel_") for name in names), source)

    def test_source_assets_ignore_caller_working_directory(self):
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                self.assertEqual(asset_root(), ROOT)
                self.assertEqual(read_page(None), (ROOT / "index.html").read_bytes())
                self.assertTrue(all(path.is_file() for path in _launcher_files()))
            finally:
                os.chdir(cwd)

    def test_frozen_bundle_paths_and_explicit_html_override(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, "_MEIPASS", tmp, create=True), patch.object(sys, "frozen", True, create=True):
            bundle = Path(tmp)
            (bundle / "index.html").write_bytes(b"bundled")
            override = bundle / "custom.html"
            override.write_bytes(b"custom")
            self.assertEqual(asset_root(), bundle)
            self.assertEqual(read_page(None), b"bundled")
            self.assertEqual(read_page(override), b"custom")
            self.assertEqual(_launcher_files(), (bundle / "brand" / "deskpanel_icon_foreground.xml", bundle / "brand" / "icon_colors.xml"))


if __name__ == "__main__":
    unittest.main()
