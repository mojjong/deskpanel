"""Guard the public identity across Android, Windows, QR and release packaging."""
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deskpanel.studio.tray import app_pair_link
from deskpanel.windows.startup import VALUE
from deskpanel.windows.update import REPO, select_release

class BrandingTest(unittest.TestCase):
    def test_android_identity(self):
        app = ROOT / "android/app"
        manifest = ET.parse(app / "src/main/AndroidManifest.xml")
        ns = "{http://schemas.android.com/apk/res/android}"
        self.assertEqual(manifest.find("application").attrib[ns+"label"], "DeskPanel")
        self.assertTrue(any(d.attrib.get(ns+"scheme") == "deskpanel"
                            and d.attrib.get(ns+"host") == "pair"
                            for d in manifest.findall(".//data")))
        gradle = (app / "build.gradle.kts").read_text()
        self.assertIn('applicationId = "com.mojjong.deskpanel"', gradle)
        self.assertIn('namespace = "com.mojjong.deskpanel"', gradle)
        for src in ("main", "test"):
            folder = app / ("src/"+src+"/java/com/mojjong")
            self.assertFalse((folder/"deskpet").exists())
            for file in (folder/"deskpanel").glob("*.kt"):
                self.assertTrue(file.read_text().startswith("package com.mojjong.deskpanel"))
        self.assertIn('private const val REPO = "mojjong/deskpanel"',
                      (app/"src/main/java/com/mojjong/deskpanel/AppUpdater.kt").read_text())
        self.assertTrue(app_pair_link("http://10.1.2.3:8765/#pair=AB12CD34").startswith("deskpanel://pair?"))

    def test_release_identity(self):
        self.assertEqual(REPO, "mojjong/deskpanel")
        self.assertEqual(VALUE, "DeskPanelStudio")
        win = (ROOT/".github/workflows/build-windows.yml").read_text()
        both = (ROOT/".github/workflows/build-android.yml").read_text()
        for value in ("--name DeskPanelStudio", "dist/DeskPanelStudio.exe", "deskpanel_agent.py"):
            self.assertIn(value, win)
        for value in ("release/DeskPanelStudio.exe", "release/DeskPanelStudio.update.json", "release/DeskPanel.apk"):
            self.assertIn(value, both)
        self.assertNotIn("DeskPetAgent.exe", win+both)
        self.assertNotIn("DeskPet.apk", both)
        base = "https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.31/"
        rel = {"tag_name":"v0.5.0-beta.31", "assets":[{"name":n,"state":"uploaded","browser_download_url":base+n} for n in ("DeskPanelStudio.exe","DeskPanelStudio.update.json")]}
        self.assertIsNotNone(select_release([rel], "0.5.0-beta.30"))
        rel["assets"][0]["name"] = "DeskPetAgent.exe"
        self.assertIsNone(select_release([rel], "0.5.0-beta.30"))

    def test_windows_icon_uses_android_launcher(self):
        from deskpanel.studio.branding import make_icon,_launcher_files
        from PIL import ImageColor
        ns="{http://schemas.android.com/apk/res/android}"
        fg,bg=_launcher_files()
        vector=ET.parse(fg).getroot()
        colors={ImageColor.getcolor(p.attrib[ns+"fillColor"],"RGBA") for p in vector}
        colors.add(ImageColor.getcolor(ET.parse(bg).find("color[@name='deskpanel_icon_background']").text,"RGBA"))
        raw=make_icon(108,adaptive=True)
        self.assertTrue(colors <= set(raw.getdata()))
        regular=make_icon(256)
        self.assertEqual(regular.getpixel((0,0))[3],0)
        for size in (16,44,64):
            self.assertEqual(make_icon(size).size,(size,size))
        windows=(ROOT/".github/workflows/build-windows.yml").read_text()
        build=(ROOT/"scripts/build-studio-webview.ps1").read_text()
        host=(ROOT/"studio_webview/StudioHost.cs").read_text()
        self.assertIn("deskpanel_icon_foreground.xml:brand",windows)
        self.assertIn("icon_colors.xml:brand",windows)
        self.assertIn("/win32icon:",build)
        self.assertIn("ExtractAssociatedIcon(Application.ExecutablePath)",host)
        self.assertIn('src="brand.png"',(ROOT/"studio_webview/assets/index.html").read_text())

if __name__ == "__main__":
    unittest.main()
