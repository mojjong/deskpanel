"""Dashboard paint invariants. Run directly, including on a clean Windows test VM."""
import os
import sys
import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deskpanel.studio.window import _configure_changed, _MetricStrip, ACCENT, build_dashboard


class DirtyPaint(unittest.TestCase):
    def test_label_writes_only_changes(self):
        widget = Mock()
        widget.cget.side_effect = {"text": "42%", "fg": ACCENT, "wraplength": "123"}.__getitem__
        _configure_changed(widget, text="42%", fg=ACCENT, wraplength=123)
        widget.configure.assert_not_called()
        _configure_changed(widget, text="43%", fg=ACCENT)
        widget.configure.assert_called_once_with(text="43%")

    def test_strip_keeps_items_and_changes_only_visible_pixels(self):
        canvas = Mock()
        canvas.create_rectangle.side_effect = [1, 2]
        canvas.winfo_width.return_value = 100
        strip = _MetricStrip(canvas)
        strip.paint(31.03, ACCENT)
        self.assertEqual(canvas.coords.call_count, 2)
        canvas.coords.reset_mock()
        strip.paint(31.04, ACCENT)
        canvas.coords.assert_not_called()
        canvas.itemconfigure.assert_not_called()
        strip.paint(31.04, "#ffd080")
        canvas.itemconfigure.assert_called_once_with(2, fill="#ffd080")
        canvas.coords.assert_not_called()
        resized = canvas.bind.call_args.args[1]
        resized(Mock(width=200))
        self.assertEqual(canvas.coords.call_args.args, (2, 0, 0, 62, 5))
        strip.paint(None, ACCENT, width=200)
        self.assertEqual(canvas.coords.call_args.args, (2, 0, 0, 0, 5))
        self.assertEqual(canvas.create_rectangle.call_count, 2)
        canvas.delete.assert_not_called()


def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "no graphical display")
class StudioNavigation(unittest.TestCase):
    def setUp(self):
        from deskpanel.control.service import ControlService
        from deskpanel.config.layout import LayoutStore
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        # Capture exceptions; Tk's default callback handler otherwise logs without failing tests.
        self.errors = []
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LayoutStore(self.tmp.name)
        self.control = ControlService(self.tmp.name, available=lambda: True)
        self.did = "dev-12345678"
        self.devices = Mock(return_value=[{"id": self.did, "name": "test", "live": True}])

    def start(self, static=False):
        unused = dict.fromkeys(("show_pair", "check_update", "toggle_auto", "toggle_startup",
            "setup_permission", "setup_driver", "remove_permission", "show_logs", "show_control",
            "quit_agent", "hide"), lambda: None)
        with patch.dict(os.environ, {"DESKPANEL_STUDIO_STATIC_NAV": str(int(static))}):
            self.update = build_dashboard(self.root, "test", tk.PhotoImage(master=self.root, width=16, height=16),
                layouts=self.store, control=self.control, devices=self.devices,
                can_update=True, can_startup=True, **unused)
        self.root.update()
        def find(text, cls):
            return next(w for w in walk(self.root) if isinstance(w, cls) and str(w.cget("text")) == text)
        self.edit = find("버튼 편집 · 프로필", ttk.Button)
        self.dash = find("대시보드", ttk.Button)
        self.page = find("메인보드", tk.Label).master.master
        self.strips = [w for w in walk(self.page) if isinstance(w, tk.Canvas)]
        self.assertEqual(len(self.strips), 3)
        self.tick(10)
        self.root.update()

    def tick(self, pct):
        self.update({"cpu": {"usage_pct": pct}, "memory": {"usage_pct": 24}},
                    connection="local", paired=1, auto=True, startup=False, sensor="ok", busy=False)

    def percentages(self):
        return [w.cget("text") for w in walk(self.page) if isinstance(w, tk.Label)]

    def test_live_coalesces_hidden_samples_and_preserves_editor(self):
        self.start()
        ids = [s.find_all() for s in self.strips]
        self.edit.invoke()
        self.dash.invoke()
        self.root.update()
        self.devices.assert_not_called()  # obsolete editor activation was cancelled
        self.edit.invoke()
        self.root.update()
        self.assertTrue(self.devices.called)
        # The same normalized revision and changes to an unrelated action must
        # not destroy the preview or shift the selected user profile.
        from deskpanel.config.layout import default_layout, normalize_layout
        layout = normalize_layout(default_layout())
        ok, saved = self.store.save(self.did, 0, layout)
        self.assertTrue(ok)
        self.dash.invoke(); self.root.update()
        self.edit.invoke(); self.root.update()
        cell = next(w for w in walk(self.root) if isinstance(w, tk.Label) and
                    hasattr(w, "_deskpanel_photo") and "볼륨 업" in w.cget("text"))
        # A remote client changes the profile and changes it back between two
        # visits. Saving an unchanged layout by itself does NOT advance CAS.
        alternate = normalize_layout(default_layout())
        alternate["pages"][0]["name"] = "another page"
        ok, changed = self.store.save(self.did, saved["revision"], alternate)
        self.assertTrue(ok)
        ok, restored = self.store.save(self.did, changed["revision"], layout)
        self.assertTrue(ok)
        self.assertGreater(restored["revision"], saved["revision"])
        self.control.add("example", "keys", "CTRL+ALT+K")
        self.dash.invoke(); self.root.update()
        self.edit.invoke(); self.root.update()
        self.assertTrue(cell.winfo_exists())
        self.tick(41); self.tick(52)
        self.assertIn("10%", self.percentages())
        self.dash.invoke()
        self.tick(63)  # a live tick races with the queued navigation
        self.assertIn("10%", self.percentages())
        self.root.update()
        self.assertIn("63%", self.percentages())
        self.assertEqual(ids, [s.find_all() for s in self.strips])
        self.assertFalse(self.errors, self.errors)

    def test_static_probe_freezes_only_automatic_data(self):
        self.start(static=True)
        self.edit.invoke(); self.root.update()
        self.devices.assert_called_once()
        self.dash.invoke(); self.root.update()
        self.tick(89)
        self.edit.invoke(); self.root.update()
        self.devices.assert_called_once()
        self.dash.invoke(); self.root.update()
        self.assertIn("10%", self.percentages())
        self.assertFalse(self.errors, self.errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
