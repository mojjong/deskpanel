"""Profile backup roundtrip, safe ID merge, degraded paths and local migration."""
import copy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.control.app_icon import png_data, digest
from deskpanel.control.service import ControlService
from deskpanel.config.layout import LayoutStore, default_layout
from deskpanel.config.profiles import (MARKER, commit_actions, make_backup, migrate_legacy, plan_restore,
                               read_json, write_json, referenced)

A="custom_0000000000000001"
B="custom_0000000000000002"
DID="dev-12345678"
OLD="dev-87654321"

class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.app=self.root/"한글 앱.exe";self.app.write_bytes(b"MZ")
        self.other=self.root/"other.exe";self.other.write_bytes(b"MZ")
        self.image=png_data(Image.new("RGBA",(24,24),(120,250,150,255)))
        self.app_action={"id":A,"kind":"app","label":"웨일","icon":"◇","path":str(self.app),"arguments":"","cwd":str(self.root),"icon_data":self.image,"icon_digest":"wrong"}
        self.key_action={"id":B,"kind":"keys","label":"저장","icon":"★","keys":[0x11,0x53]}
        self.layout=default_layout()
        self.layout["pages"][0]["hybrid"]=[{"label":"앱","ids":[A],"icon_mode":"auto"},{"label":"저장","ids":[B],"image":self.image}]
        self.layout["pages"][0]["buttons"]=[{"ids":[A,B],"color":"#123456"}]
        self.runs=[]
        self.control=ControlService(self.root/"new",runner=self.runs.append,available=lambda:True)
    def tearDown(self):
        self.tmp.cleanup()
    def test_roundtrip_and_no_permissions(self):
        backup=make_backup(self.layout,[self.app_action,self.key_action])
        self.assertEqual({a["id"] for a in backup["actions"]},{A,B})
        self.assertNotIn("approved",backup)
        self.assertNotIn("token",json.dumps(backup))
        self.assertEqual(backup["actions"][0]["icon_digest"],digest(self.image))
        write_json(self.root/"backup.json",backup)
        plan=plan_restore(read_json(self.root/"backup.json"),self.control)
        self.assertEqual(len(plan.additions),2)
        self.assertFalse(plan.warnings)
        self.assertEqual(self.runs,[])
        self.assertFalse(self.control.approved({"id":DID}))
        commit_actions(self.control,plan.additions)
        self.assertFalse(self.control.approved({"id":DID}))
        self.assertEqual(plan_restore(backup,self.control).additions,[])
        self.control.set_approved([DID],False)
        status=self.control.status({"id":DID})
        self.assertTrue(status["allowed"])
        self.assertIn(A,[x["id"] for x in status["actions"]])
        self.assertEqual(self.control.app_icon({"id":DID},A,digest(self.image))[0],200)
        self.assertEqual(self.control.run({"id":DID},{"id":"test_restore","actions":[A]})[0],200)
        self.assertEqual(self.runs[0]["path"],str(self.app.resolve()))
        self.assertEqual(plan.layout["pages"][0]["hybrid"][1]["image"],self.image)
    def test_collision_remaps_all_slots_without_changing_existing(self):
        different=copy.deepcopy(self.app_action);different["path"]=str(self.other);different["icon_data"]=""
        self.control.config["actions"]=[different]
        backup=make_backup(self.layout,[self.app_action,self.key_action])
        plan=plan_restore(backup,self.control)
        new=plan.layout["pages"][0]["hybrid"][0]["ids"][0]
        self.assertNotEqual(A,new)
        self.assertEqual(plan.layout["pages"][0]["buttons"][0]["ids"],[new,B])
        commit_actions(self.control,plan.additions)
        self.assertEqual(self.control.actions()[A]["path"],str(self.other))
        self.assertEqual(self.control.actions()[new]["path"],str(self.app.resolve()))
        self.assertFalse(plan_restore(backup,self.control).additions)
    def test_missing_and_unsafe_actions(self):
        backup=make_backup(self.layout,[self.app_action,self.key_action])
        self.app.unlink()
        backup["actions"][1]["keys"]=[0x5B,0x52]
        plan=plan_restore(backup,self.control)
        self.assertFalse(plan.additions)
        self.assertTrue(plan.warnings)
        self.assertEqual(self.runs,[])
        self.assertEqual(referenced(plan.layout),{A,B})
        backup["actions"][0]["path"]=r"\\server\share\evil.exe"
        self.assertFalse(plan_restore(backup,self.control).additions)
        # Local existing path with a different meaning must not be executed for an invalid import.
        different=copy.deepcopy(self.app_action);different["path"]=str(self.other)
        self.control.config["actions"]=[different]
        plan=plan_restore(backup,self.control)
        self.assertNotIn(A,referenced(plan.layout))
    def test_legacy_layout_backup_compatibility(self):
        self.assertTrue(plan_restore(self.layout,self.control).warnings)
        self.control.config["actions"]=[self.app_action,self.key_action]
        plan=plan_restore(self.layout,self.control)
        self.assertFalse(plan.warnings)
        self.assertFalse(plan.additions)
    def test_migration_preserves_new_config_and_grants(self):
        old=self.root/"DeskPetAgent";new=self.root/"new"
        write_json(old/"control.json",{"approved":[OLD],"foreground":True,"actions":[self.app_action,self.key_action]})
        write_json(old/"devices.json",{"devices":[{"token_hash":"never_copy"}]})
        write_json(old/"agent-settings.json",{"auto_update":False})
        write_json(old/"layouts"/(OLD+".json"),{"revision":4,"layout":self.layout})
        self.control.set_approved([DID],False)
        LayoutStore(new).save(DID,0,default_layout())
        report=migrate_legacy(new,old,self.control,logger=lambda _:None)
        self.assertEqual(report["added"],2)
        self.assertEqual(report["profiles"],1)
        self.assertEqual(self.control.config["approved"],[DID])
        self.assertFalse(self.control.config["foreground"])
        self.assertFalse((new/"devices.json").exists())
        self.assertFalse((new/"layouts"/(OLD+".json")).exists())
        self.assertEqual(LayoutStore(new).get(DID)["layout"],default_layout())
        bundle=read_json(new/"legacy-profiles"/(OLD+".json"))
        self.assertEqual({r["id"] for r in bundle["actions"]},{A,B})
        self.assertFalse(plan_restore(bundle,self.control).warnings)
        self.assertEqual(read_json(new/"agent-settings.json"),{"auto_update":False})
        self.assertTrue((old/"control.json").is_file())
        self.assertTrue((new/MARKER).is_file())
        self.assertIsNone(migrate_legacy(new,old,self.control))
        self.assertEqual(len(self.control.config["actions"]),2)
    def test_migration_skips_conflict_and_preserves_current_setting(self):
        old=self.root/"DeskPetAgent";new=self.root/"new"
        different=copy.deepcopy(self.app_action);different["path"]=str(self.other)
        self.control.config["actions"]=[different]
        write_json(old/"control.json",{"actions":[self.app_action,self.key_action]})
        write_json(old/"agent-settings.json",{"auto_update":False})
        write_json(new/"agent-settings.json",{"auto_update":True})
        report=migrate_legacy(new,old,self.control,logger=lambda _:None)
        self.assertEqual(report["conflicts"],1)
        self.assertEqual(self.control.actions()[A]["path"],str(self.other))
        self.assertEqual(read_json(new/"agent-settings.json"),{"auto_update":True})
    def test_save_failure_rolls_back_actions(self):
        self.control.config["approved"]=[DID]
        plan=plan_restore(make_backup(self.layout,[self.app_action,self.key_action]),self.control)
        with patch.object(self.control,"save",side_effect=OSError("blocked")):
            with self.assertRaises(OSError):commit_actions(self.control,plan.additions)
        self.assertEqual(self.control.config["actions"],[])
        self.assertEqual(self.control.config["approved"],[DID])

if __name__=="__main__":unittest.main()
