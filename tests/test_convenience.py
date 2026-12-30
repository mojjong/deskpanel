import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.control.service import ControlService, execute
from deskpanel.config.layout import normalize_button,normalize_layout
from deskpanel.config.presets import create_preset,PRESETS
from deskpanel.config.profiles import make_backup,plan_restore,commit_actions,referenced
from deskpanel.control.local_targets import target_fields,open_local

class ConvenienceTests(unittest.TestCase):
    def test_presets_and_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[];s=ControlService(tmp,runner=calls.append,available=lambda:True)
            p=create_preset(s,"excel","excel.exe")
            self.assertEqual(p["profile"],"excel.exe")
            self.assertEqual(len(p["buttons"]),15)
            self.assertEqual(len(p["hybrid"]),9)
            self.assertEqual(p,create_preset(s,"excel","excel.exe"))
            aid=p["buttons"][0]["ids"][0];d={"id":"approved"}
            s.set_approved([d["id"]],True)
            with patch("deskpanel.control.service.foreground",return_value="chrome.exe"):
                self.assertEqual(s.run(d,{"id":"wrong","actions":[aid]}),(409,{"error":"wrong_program"}))
            with patch("deskpanel.control.service.foreground",return_value="excel.exe"):
                self.assertEqual(s.run(d,{"id":"right","actions":[aid]})[0],200)
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0]["target_process"],"excel.exe")
            desktop=create_preset(s,"desktops")
            expected=["desktop_left","desktop_right","desktop_create","desktop_close","desktop_view"]
            assert [button["ids"][0] for button in desktop["hybrid"] if not button.get("empty")]==expected
            for key,(_,targets,_) in PRESETS.items():
                svc=ControlService(Path(tmp)/key)
                normalize_layout({"pages":[create_preset(svc,key,targets[0] if targets else "")]})
    def test_targets_and_hold_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);document=root/"가계부.xlsx";document.touch()
            exe=root/"program.exe";exe.write_bytes(b"MZ")
            bad=root/"bad.bat";bad.touch()
            with self.assertRaises(ValueError):target_fields("file",str(bad))
            s=ControlService(root/"one",available=lambda:True,icon_extractor=lambda _: "")
            fid=s.add("가계부","file",str(document));did=s.add("폴더","folder",str(root))
            aid=s.add("프로그램","app",str(exe));cid=s.add("닫기","app_close",str(exe))
            self.assertTrue(s.actions()[fid]["icon_digest"])
            device={"id":"dev-12345678"}
            s.set_approved([device["id"]],False)
            self.assertEqual(s.app_icon(device,fid,s.actions()[fid]["icon_digest"])[0],200)
            self.assertNotIn("path",next(a for a in s.status(device)["actions"] if a["id"]==fid))
            layout=normalize_layout({"pages":[{"name":"test","buttons":[{"ids":[aid],"hold_id":cid},{"ids":[fid]},{"ids":[did]}]}]})
            self.assertIn(cid,referenced(layout))
            bundle=make_backup(layout,s.actions().values())
            dest=ControlService(root/"two")
            plan=plan_restore(bundle,dest);self.assertFalse(plan.warnings);commit_actions(dest,plan.additions)
            self.assertEqual(dest.actions()[cid]["path"],str(exe.resolve()))
            self.assertEqual(plan.layout["pages"][0]["buttons"][0]["hold_id"],cid)
            with self.assertRaises(ValueError):normalize_button({"ids":[aid],"hold_id":"power_shutdown"})
            with self.assertRaises(ValueError):normalize_button({"ids":["power_sleep"],"hold_id":cid})
            with patch("deskpanel.control.local_targets.os.startfile",create=True) as start:
                open_local(s.actions()[fid]);start.assert_called_once_with(str(document.resolve()))
            with patch("deskpanel.control.service.normal_windows",return_value=True),patch("deskpanel.control.service.close_program") as close:
                execute(s.actions()[cid]);close.assert_called_once_with(str(exe.resolve()))
if __name__=="__main__":unittest.main()
