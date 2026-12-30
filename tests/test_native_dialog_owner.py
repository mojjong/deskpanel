"""Native dialog ownership invariants. Real Windows HWND checks are separate."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import deskpanel.studio.dialog_owner as native

class User32:
    def __init__(self):
        self.pids={100:10,200:20,201:20}
        self.owners={}
        self.enabled={100:True,200:True,201:True}
        self.foreground=100
        self.positions=[]
    def IsWindow(self,hwnd):return hwnd in self.pids
    def IsWindowVisible(self,hwnd):return hwnd in self.pids
    def IsWindowEnabled(self,hwnd):return self.enabled[hwnd]
    def GetWindowThreadProcessId(self,hwnd,result):result._obj.value=self.pids[hwnd];return 1
    def GetAncestor(self,hwnd,_):return hwnd
    def GetWindow(self,hwnd,_):return self.owners.get(hwnd)
    def GetForegroundWindow(self):return self.foreground
    def set_owner(self,hwnd,index,owner):
        assert index==-8;self.owners[hwnd]=owner
    def SetWindowPos(self,hwnd,insert_after,*args):
        self.positions.append((hwnd,insert_after,args[-1]));return True
    def SetForegroundWindow(self,hwnd):self.foreground=hwnd;return True
    def EnableWindow(self,hwnd,yes):self.enabled[hwnd]=yes

class Root:
    def _root(self):return self
    def winfo_toplevel(self):return self
    def winfo_viewable(self):return False
    def winfo_id(self):return 199

class Window:
    def __init__(self,root,hwnd,master):self.root=root;self.hwnd=hwnd;self.master=master;self.destroyed=False
    def _root(self):return self.root
    def winfo_toplevel(self):return self
    def winfo_viewable(self):return not self.destroyed
    def winfo_exists(self):return not self.destroyed
    def winfo_id(self):return self.hwnd
    def destroy(self):
        native.unlock_modal(self);self.destroyed=True

class PopupOwnership(unittest.TestCase):
    def setUp(self):
        self.u=User32();self.root=Root()
        mock=patch.object(native,"_user",return_value=self.u)
        mock.start();self.addCleanup(mock.stop)
    def test_only_owned_renderer_and_owned_z_order(self):
        self.assertFalse(native.register_owner(self.root,100,999))
        self.assertTrue(native.register_owner(self.root,100,10))
        popup=Window(self.root,200,self.root)
        self.assertTrue(native.present_popup(popup,self.root))
        self.assertEqual(self.u.owners[200],100)
        self.assertEqual(self.u.foreground,200)
        # No HWND_TOPMOST, and the unrelated foreground isn't stolen.
        self.u.foreground=1234
        native.present_popup(popup,self.root)
        self.assertEqual(self.u.foreground,1234)
        self.assertTrue(all(pos[1] is None for pos in self.u.positions))
    def test_nested_modal_restores_when_last_closes(self):
        native.register_owner(self.root,100,10)
        a=Window(self.root,200,self.root);b=Window(self.root,201,a)
        native.present_popup(a,self.root);native.lock_modal(a)
        self.assertFalse(self.u.enabled[100])
        native.present_popup(b,a);native.lock_modal(b)
        self.assertEqual(self.u.owners[201],200)
        native.unlock_modal(b);self.assertFalse(self.u.enabled[100])
        native.unlock_modal(a);self.assertTrue(self.u.enabled[100])
    def test_hide_dismisses_own_dialogs_but_keeps_owner_for_reopen(self):
        native.register_owner(self.root,100,10)
        a=Window(self.root,200,self.root)
        native.present_popup(a,self.root);native.lock_modal(a)
        native.dismiss_popups(self.root)
        self.assertTrue(a.destroyed);self.assertTrue(self.u.enabled[100])
        self.assertEqual(native.external_owner(self.root),(100,10))
        native.clear_owner(self.root);self.assertIsNone(native.external_owner(self.root))
    def test_legacy_has_no_external_owner(self):
        a=Window(self.root,200,self.root)
        self.assertFalse(native.present_popup(a,self.root))
        native.lock_modal(a);native.unlock_modal(a)
        self.assertTrue(self.u.enabled[100])

    def test_active_file_picker_owner_cannot_be_dismissed_early(self):
        native.register_owner(self.root,100,10)
        a=Window(self.root,200,self.root)
        a._deskpanel_file_dialog_active=True
        self.root._deskpanel_file_dialog_depth=1
        native.present_popup(a,self.root);native.lock_modal(a)
        native.dismiss_popups(self.root)
        self.assertFalse(a.destroyed);self.assertFalse(self.u.enabled[100])
        self.assertTrue(native.file_dialog_active(self.root))
        # The real chooser returned; the helper and modal now close normally.
        a.destroy();self.root._deskpanel_file_dialog_depth=0
        self.assertTrue(self.u.enabled[100]);self.assertFalse(native.file_dialog_active(self.root))

if __name__=="__main__":unittest.main(verbosity=2)
