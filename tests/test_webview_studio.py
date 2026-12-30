"""Opt-in Studio bridge regression tests (no live device, no browser required)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel_control import ControlService
from deskpanel_layout import LayoutStore,default_layout
from deskpanel_webview_studio import StudioBridge

class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=LayoutStore(self.tmp.name)
        self.control=ControlService(self.tmp.name)
        self.devices=[{"id":"dev-12345678","name":"테스트","live":True,"token_hash":"SENSITIVE","session":"PRIVATE"}]
        self.bridge=StudioBridge(self.store,self.control,lambda:self.devices)
    def msg(self,typ,**args):
        return self.bridge.handle({"type":typ,"device":"dev-12345678",**args})
    def test_only_exposed_fields(self):
        row=self.bridge.snapshot({"cpu":{"usage_pct":15}},{"paired":1})
        self.assertEqual(row["devices"],[{"id":"dev-12345678","name":"테스트","live":True}])
        data=self.msg("request")
        self.assertEqual(data["revision"],0)
        self.assertIn("volume_up",[a["id"] for a in data["actions"]])
        self.assertTrue(all("path" not in a and "keys" not in a for a in data["actions"]))
        self.assertEqual(self.msg("exec")["type"],"error")
        self.assertEqual(self.msg("request",url="file:///etc/passwd")["type"],"error")
    def test_save_reload_conflict_and_device_revocation(self):
        data=self.msg("request")
        layout=data["layout"]
        layout["pages"][0]["hybrid"]=[{"label":"예시 버튼","icon":"★","ids":["volume_up"],"color":"#aabbcc","icon_mode":"glyph"}]
        layout["hybrid_panel"]={"order":["touchpad","clock","monitor"],"hidden":["clock","monitor"],"side":"right","width":50,"sensitivity":1.5}
        layout["pages"].append({"name":"편집","profile":"editor.exe","buttons":[],"hybrid":[]})
        layout["default_page"]=1;layout["auto_profile"]=False
        saved=self.msg("save",revision=0,layout=layout)
        self.assertEqual(saved["type"],"saved")
        self.assertEqual(saved["revision"],1)
        self.bridge=StudioBridge(LayoutStore(self.tmp.name),self.control,lambda:self.devices)
        again=self.msg("request")
        self.assertEqual(again["layout"],saved["layout"])
        self.assertEqual(self.msg("save",revision=0,layout=default_layout())["type"],"error")
        self.assertEqual(self.msg("save",revision=1,layout={"pages":[]})["type"],"error")
        self.devices.clear()
        self.assertEqual(self.msg("request")["type"],"error")
        self.assertEqual(self.msg("save",revision=1,layout=layout)["type"],"error")
        self.assertEqual(self.store.get("dev-12345678")["revision"],1)
    def test_noop_save_and_unpaired(self):
        self.assertEqual(self.bridge.handle({"type":"save","device":"dev-00000000","revision":0,"layout":default_layout()})["type"],"error")
        result=self.msg("save",revision=0,layout=default_layout())
        self.assertEqual(result["revision"],1)
        self.assertEqual(self.msg("save",revision=1,layout=result["layout"])["revision"],1)

    def test_asset_bounds_and_no_path(self):
        import base64,io
        from PIL import Image
        def encoded(size):
            buf=io.BytesIO();Image.new("RGBA",size).save(buf,format="PNG")
            return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()
        png=encoded((32,32))
        self.assertEqual(self.msg("asset_validate",image=png)["image"],png)
        self.assertEqual(self.msg("asset_validate",image=encoded((161,1)))["type"],"error")
        self.assertEqual(self.msg("asset_validate",image="file:///C:/secret.png")["type"],"error")
        self.assertEqual(self.msg("asset_validate",image=png,path="C:/secret.png")["type"],"error")

    def test_preset_curated_user_recipe_and_limits(self):
        row=self.msg("request")
        result=self.msg("presets");self.assertEqual(result["type"],"presets")
        self.assertIn("media",[r["id"] for r in result["items"]])
        self.assertEqual(self.msg("preset_add",kind="builtin",id="browser",process="notepad.exe",layout=row["layout"])["type"],"error")
        result=self.msg("preset_add",kind="builtin",id="excel",process="excel.exe",layout=row["layout"])
        self.assertEqual(result["page"]["profile"],"excel.exe")
        self.assertTrue(any(a.get("target_process")=="excel.exe" for a in self.control.actions().values()))
        self.assertEqual(self.msg("preset_save",name="예시",page=result["page"])["type"],"notice")
        self.assertEqual(self.msg("preset_save",name="프로그램",process="editor.exe",buttons=[{"label":"저장","shortcut":"CTRL+S"}],id="")["type"],"notice")
        presets=self.msg("presets")["items"]
        key=next(r["id"] for r in presets if r["name"]=="프로그램")
        self.assertEqual(self.msg("preset_save",name="프로그램",process="editor.exe",buttons=[{"label":"찾기","shortcut":"CTRL+F"}],id=key)["type"],"notice")
        result=self.msg("preset_add",kind="user",id=key,process="",layout=row["layout"])
        self.assertEqual(result["page"]["profile"],"editor.exe")
        self.assertEqual(result["page"]["buttons"][0]["label"],"찾기")
        self.assertEqual(self.msg("preset_delete",id=key)["type"],"notice")
        self.assertEqual(self.msg("preset_add",kind="user",id=key,process="",layout=row["layout"])["type"],"error")
        self.assertFalse(self.control.config["approved"])

    def test_backup_restore_dialog_cancel_and_no_path_in_messages(self):
        from unittest.mock import Mock,patch
        from deskpanel_profiles import read_json
        self.bridge.root=Mock()
        path=Path(self.tmp.name)/"selected.json"
        layout=default_layout()
        self.assertEqual(self.msg("backup",path=str(path),layout=layout)["type"],"error")
        self.assertFalse(path.exists())
        from tkinter import TclError
        with patch("tkinter.filedialog.asksaveasfilename",side_effect=TclError("dialog aborted")):
            self.assertEqual(self.msg("backup",layout=layout)["type"],"error")
        control_path=self.control.path
        with patch("tkinter.filedialog.asksaveasfilename",return_value=str(control_path)):
            self.assertEqual(self.msg("backup",layout=layout)["type"],"error")
        with patch("tkinter.filedialog.asksaveasfilename",return_value=str(path)):
            self.assertEqual(self.msg("backup",layout=layout)["type"],"notice")
        backup=read_json(path);self.assertEqual(set(backup),{"format","version","layout","actions"})
        with patch("tkinter.filedialog.askopenfilename",return_value=str(path)),patch("deskpanel_studio.review_import",return_value=False):
            self.assertEqual(self.msg("restore",revision=0)["type"],"notice")
        self.assertEqual(self.store.get("dev-12345678")["revision"],0)
        with patch("tkinter.filedialog.askopenfilename",return_value=str(path)),patch("deskpanel_studio.review_import",return_value=True):
            result=self.msg("restore",revision=0)
        self.assertEqual(result["type"],"restored")
        self.assertEqual(self.store.get("dev-12345678")["revision"],0)
        # The restored layout is a draft until normal CAS save.
        self.assertEqual(self.msg("save",revision=0,layout=result["layout"])["revision"],1)
        self.assertEqual(self.msg("restore",revision=0)["type"],"error")
        self.assertFalse(self.control.config["approved"])


    def test_selected_revision_hint_tracks_remote_layout_without_sending_data(self):
        row=self.msg("request")
        self.assertEqual(self.bridge.snapshot({}, {})["layout_revision"],{"device":"dev-12345678","revision":0})
        layout=row["layout"]
        layout["pages"][0]["name"]="tablet version"
        ok,record=self.store.save("dev-12345678",0,layout)
        self.assertTrue(ok)
        snap=self.bridge.snapshot({}, {})
        self.assertEqual(snap["layout_revision"],{"device":"dev-12345678","revision":record["revision"]})
        self.assertNotIn("layout",snap)
        self.assertEqual(self.msg("request")["layout"],record["layout"])
        self.assertEqual(self.msg("save",revision=0,layout=default_layout())["type"],"error")
        self.devices.clear()
        self.assertIsNone(self.bridge.snapshot({}, {})["layout_revision"])

    def test_renderer_launch_uses_legacy_client_size(self):
        from unittest.mock import Mock,patch
        from deskpanel_webview_studio import PreviewHost
        root=Mock()
        root.minsize.return_value=(1445,680)
        root.state.return_value="withdrawn"
        root.winfo_viewable.return_value=False
        with patch("deskpanel_webview_studio.subprocess.Popen") as spawn,patch("deskpanel_webview_studio.threading.Thread"):
            host=PreviewHost(root,self.tmp.name,self.bridge,Mock())
        args=spawn.call_args.args[0]
        self.assertEqual(args[args.index("--client-size")+1],"1445x721")
        self.assertEqual(args[args.index("--minimum-client-size")+1],"1445x680")
        self.assertIn("--owner-pid",args)
        self.assertIsNotNone(host.tick)

    def test_default_execution_rows_and_single_add_control(self):
        from html.parser import HTMLParser
        class Elements(HTMLParser):
            def __init__(self):super().__init__();self.ids={}
            def handle_starttag(self,tag,attrs):
                row=dict(attrs)
                if "id" in row:self.ids.setdefault(row["id"],[]).append((tag,row))
        html=Path(__file__).resolve().parents[1]/"studio_webview"/"assets"/"index.html"
        parser=Elements();parser.feed(html.read_text(encoding="utf-8"))
        self.assertEqual(len(parser.ids["add-action"]),1)
        for i in range(5):
            self.assertEqual(len(parser.ids[f"action-row{i}"]),1)
            attrs=parser.ids[f"action-row{i}"][0][1]
            self.assertEqual("hidden" in attrs,i>0)
        self.assertNotIn("slot-prev",parser.ids)
        self.assertNotIn("slot-next",parser.ids)
        self.assertIn("profile-default",parser.ids)

if __name__=="__main__":unittest.main(verbosity=2)
