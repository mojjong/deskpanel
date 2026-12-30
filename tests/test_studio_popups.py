"""Actual Chromium UI with local synthetic bridge/store; never runs PC actions."""
import copy
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deskpanel.studio.button_icons import CATALOG, MASKS, BUILTINS, RULES
from deskpanel.control.service import ControlService
from deskpanel.config.layout import LayoutStore
from deskpanel.config.presets import UserPresetStore
from deskpanel.studio.webview import StudioBridge
from PIL import Image

A,B="dev-12345678","dev-87654321"
def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        data=Path(temp)/"data";data.mkdir()
        assets=Path(temp)/"assets";shutil.copytree(ROOT/"studio_webview/assets",assets)
        catalog={k:{"name":v[0],"group":v[1],"mask":MASKS[k],"aliases":" ".join(word for key,words in RULES if key==k for word in words)} for k,v in CATALOG.items()}
        (assets/"icons.js").write_text("window.STUDIO_ICONS="+json.dumps(catalog)+";window.STUDIO_BUILTINS="+json.dumps(BUILTINS)+";",encoding="utf-8")
        control=ControlService(data);layouts=LayoutStore(data);presets=UserPresetStore(data)
        records=[{"id":A,"name":"테스트 A","live":True,"ack":-1},{"id":B,"name":"테스트 B","live":False,"ack":-1}]
        backend=StudioBridge(layouts,control,lambda:records,root=Mock())
        keyA=presets.save_program("A 원본","sample.exe",[{"label":"저장","shortcut":"CTRL+S"}])
        browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"),args=["--no-sandbox"])
        try:
            page=browser.new_page(viewport={"width":1458,"height":800});errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.add_init_script("""window.__messages=[];window.chrome=window.chrome||{};Object.defineProperty(window.chrome,"webview",{value:{postMessage:m=>window.__messages.push(JSON.parse(JSON.stringify(m))),addEventListener:(n,f)=>window.__receive=m=>f({data:m})}});""")
            page.goto((assets/"index.html").as_uri());page.click("#nav-editor")
            def deliver(msg):page.evaluate("(m)=>window.__receive(m)",msg)
            def take(typ):
                # Real clicks and FileReader may enqueue asynchronously; poll via
                # Playwright evaluation, not a CSP-sensitive wait_for_function.
                for _ in range(80):
                    req=page.evaluate("(t)=>{const i=window.__messages.findIndex(m=>m.type===t);return i<0?null:window.__messages.splice(i,1)[0]}",typ)
                    if req:return req
                    page.wait_for_timeout(25)
                raise AssertionError((typ,page.evaluate("window.__messages")))
            def handle(typ):
                req=take(typ);result=backend.handle(req);deliver(result);return req,result
            def snapshot(revision=None):
                msg=backend.snapshot({"cpu":{"usage_pct":7}},{"paired":len(records)})
                # The private bridge's production ack field is independently
                # covered by backend tests; feed exact isolated device records.
                msg["devices"]=[{k:r[k] for k in ("id","name","live","ack")} for r in records]
                if revision is not None:msg["layout_revision"]={"device":A,"revision":revision}
                deliver(msg)
            def draft():return page.evaluate("JSON.parse(JSON.stringify(state().layout))")
            def value():return page.evaluate("valueAt(slot)")
            def assert_modal(id):
                dialog=page.locator("#"+id);expect(dialog).to_be_visible()
                dest=os.environ.get("DESKPANEL_TEST_POPUP_SCREENSHOTS")
                if dest:
                    Path(dest).mkdir(parents=True,exist_ok=True);dialog.screenshot(path=str(Path(dest)/(id+".png")))
            def close(id):page.click("#"+id)
            def select_preset(k):
                index=page.evaluate("(key)=>presetItems.findIndex(p=>p.id===key)",k)
                assert index>=0,k
                page.select_option("#preset-list",str(index))
            def enter_recipe(name,process,recipe):
                page.fill("#preset-name",name);page.fill("#program-name",process);page.fill("#program-recipe",recipe);page.click("#program-save")
            def save():
                page.click("#save");req,res=handle("save");assert res["type"]=="saved",res;return res["revision"]
            snapshot();handle("request")
            expect(page.locator("#profile-add")).to_be_enabled()
            expect(page.locator("#sync-state")).to_have_text("연결됨 · 앱 적용 대기")
            # Profile add/edit/default/delete are real local-modal transactions.
            before=draft();page.click("#profile-add");assert_modal("profile-dialog");page.fill("#profile-name","취소 테스트");close("profile-cancel");assert draft()==before
            page.click("#profile-add");page.fill("#profile-name","작업");page.fill("#profile-app","Sample.EXE");page.click("#profile-apply")
            assert draft()["pages"][-1]["profile"]=="sample.exe"
            page.click("#profile-edit");page.fill("#profile-name","업무");page.click("#profile-apply")
            page.click("#profile-default");assert_modal("message-dialog");page.click("#message-cancel");assert draft().get("default_page",0)==0
            page.click("#profile-default");page.click("#message-apply");assert draft()["default_page"]==1
            page.click("#profile-delete");page.keyboard.press("Escape");assert len(draft()["pages"])==2
            page.click("#profile-delete");page.click("#message-apply");assert len(draft()["pages"])==1
            assert draft().get("default_page",0)==0
            # ACK follows server revision, not click or mere live connection.
            revision=save();records[0]["ack"]=revision-1;snapshot(revision)
            expect(page.locator("#sync-state")).to_have_text("연결됨 · 앱 적용 대기")
            records[0]["ack"]=revision;snapshot(revision)
            expect(page.locator("#sync-state")).to_have_text("연결됨 · 동기화 완료")
            expect(page.locator("#status")).to_have_text("저장 완료 · 기기 동기화 완료")
            records[0]["live"]=False;snapshot(revision)
            expect(page.locator("#sync-state")).to_have_text("연결 대기 · 마지막 설정 적용됨")
            records[0]["ack"]=-1;snapshot(revision)
            expect(page.locator("#sync-state")).to_have_text("연결 대기 · 연결 시 자동 적용")
            records[0]["live"]=True;snapshot(revision)
            # Icon color, scale, cancel/apply. Full real project catalog.
            page.click('[data-slot="0"]');page.click("#tab-design");old=value()
            page.click("#gallery");assert_modal("icon-dialog");page.fill("#icon-search","저장")
            page.locator('[data-icon="save"]').click();page.fill("#icon-tint-hex","oops")
            expect(page.locator("#icon-apply")).to_be_disabled()
            page.fill("#icon-tint-hex","#118877");page.select_option("#icon-scale","large")
            page.click("#icon-cancel");assert value()==old
            page.click("#gallery");page.fill("#icon-search","저장");page.locator('[data-icon="save"]').click();page.fill("#icon-tint-hex","#118877");page.select_option("#icon-scale","large");assert_modal("icon-dialog");page.click("#icon-apply")
            assert value()["icon_mode"]=="library" and value()["icon_tint"]=="#118877" and value()["icon_scale"]=="large"
            def file(size):
                b=io.BytesIO();Image.new("RGBA",size,(31,140,131,255)).save(b,format="PNG");return {"name":"fixture.png","mimeType":"image/png","buffer":b.getvalue()}
            old=value();page.click("#image-picker");page.locator("#image-upload").set_input_files(file((161,1)));handle("asset_validate")
            expect(page.locator("#image-apply")).to_be_disabled();assert value()==old;page.click("#image-cancel")
            page.click("#image-picker");page.locator("#image-upload").set_input_files(file((32,32)));handle("asset_validate");expect(page.locator("#image-state")).to_have_text("검증 완료");assert value()==old
            page.click("#image-cancel");assert value()==old
            # Delayed validation result after explicit cancel must not apply to
            # another selected slot or leave a pending validation lock behind.
            page.click("#image-picker");page.locator("#image-upload").set_input_files(file((32,32)));req=take("asset_validate")
            page.click("#image-cancel");page.click('[data-slot="1"]');other=value()
            deliver(backend.handle(req));assert value()==other and page.evaluate("pendingImage===null")
            page.click('[data-slot="0"]');assert value()==old
            page.click("#image-picker");page.locator("#image-upload").set_input_files(file((32,32)));handle("asset_validate");assert_modal("image-dialog");page.click("#image-apply");assert value()["image"].startswith("data:image/png;base64,")
            # Preset A cancel -> B creates a new record; edit errors retry A.
            page.click("#presets");handle("presets");assert_modal("preset-dialog");select_preset(keyA);page.click("#preset-edit");assert_modal("preset-form-dialog")
            page.fill("#preset-name","저장하면 안 됨");page.keyboard.press("Escape")
            page.click("#program-new");expect(page.locator("#preset-name")).to_have_value("");expect(page.locator("#program-recipe")).to_have_value("")
            enter_recipe("B 신규","other.exe","찾기|CTRL+F");req,res=handle("preset_save");assert req["id"]=="" and res["type"]=="notice"
            handle("presets");rows=presets.list();assert rows[keyA]["name"]=="A 원본" and len(rows)==2
            keyB=next(k for k in rows if k!=keyA);assert rows[keyB]["name"]=="B 신규"
            select_preset(keyA);page.click("#preset-edit");enter_recipe("A 변경","sample.exe","금지|WIN+X")
            req,res=handle("preset_save");assert req["id"]==keyA and res["type"]=="error"
            assert_modal("preset-form-dialog");expect(page.locator("#preset-name")).to_have_value("A 변경")
            page.fill("#program-recipe","복사|CTRL+C");page.click("#program-save");req,res=handle("preset_save");assert req["id"]==keyA and res["type"]=="notice"
            handle("presets");assert presets.list()[keyA]["name"]=="A 변경" and presets.list()[keyB]["name"]=="B 신규"
            select_preset(keyB);page.click("#preset-rename");page.fill("#preset-name","B 이름");page.click("#program-save");req,res=handle("preset_save");assert req["id"]==keyB and set(req)=={"type","device","name","id"}
            handle("presets");select_preset(keyB);page.click("#preset-delete");page.click("#message-cancel");assert keyB in presets.list()
            page.click("#preset-delete");page.click("#message-apply");handle("preset_delete");handle("presets");assert keyB not in presets.list()
            select_preset(keyA);page.click("#preset-add");handle("preset_add");assert len(draft()["pages"])==2
            # Direct native register response is mocked only at the native
            # selection boundary; actual isolated ControlService creates the ID.
            page.click("#tab-action");page.click('[data-slot="7"]');page.click("#empty");old=value();page.click("#register-action");assert_modal("register-dialog");page.click("#register-shortcut")
            req=take("register_action");assert set(req)=={"type","kind","device","revision","request_id"} and req["kind"]=="shortcut"
            response={"type":"action_registered","device":req["device"],"revision":req["revision"],"request_id":req["request_id"],"status":"cancelled","message":"취소"}
            deliver(dict(response,request_id="incorrect"));assert page.evaluate("auxBusy")
            deliver(response);assert value()==old and not page.evaluate("auxBusy")
            page.click("#register-action");page.click("#register-shortcut");req=take("register_action")
            aid=control.add("테스트 단축키","keys","CTRL+S")
            response={"type":"action_registered","device":A,"revision":req["revision"],"request_id":req["request_id"],"status":"ok","id":aid,"actions":backend.actions()}
            deliver(response);assert value()["ids"]==[aid] and page.evaluate("state().dirty")
            assert not control.config["approved"] and layouts.get(A)["revision"]==revision
            # A nonempty button retains its existing binding, label and design.
            page.click("#register-action");page.click("#register-shortcut");req=take("register_action")
            aid_append=control.add("두 번째 테스트","keys","CTRL+C");saved_first=value()
            deliver(dict(response,id=aid_append,actions=backend.actions(),request_id=req["request_id"],revision=req["revision"]))
            assert value()["ids"]==[aid,aid_append] and value()["label"]==saved_first["label"]
            # Simulate a device/context change despite the disabled UI: never
            # stage the returned ID into the other device/profile/slot.
            page.click("#register-action");page.click("#register-shortcut");req=take("register_action")
            before_a=page.evaluate("(d)=>JSON.stringify(states.get(d).layout)",A)
            page.evaluate("(d)=>chooseDevice(d)",B);req_b=take("request")
            aid_cross=control.add("다른 기기 테스트","keys","CTRL+Z")
            deliver(dict(response,id=aid_cross,actions=backend.actions(),request_id=req["request_id"],revision=req["revision"]))
            assert page.evaluate("(d)=>JSON.stringify(states.get(d).layout)",A)==before_a
            deliver(backend.handle(req_b));assert page.evaluate("current") == B and aid_cross not in json.dumps(draft())
            page.select_option("#device",A);handle("request");page.select_option("#profile","1");page.click('[data-slot="7"]')
            # Cross-target/revision guards cannot silently apply a returned ID.
            page.click("#register-action");page.click("#register-shortcut");req=take("register_action");old=value()
            aid2=control.add("다른 테스트","keys","CTRL+F");snapshot(revision+1)
            deliver(dict(response,id=aid2,actions=backend.actions(),request_id=req["request_id"],revision=req["revision"]));assert value()==old
            # Real CAS failure keeps draft and displays explicit conflict.
            server=layouts.get(A);layout=copy.deepcopy(server["layout"]);layout["pages"][0]["name"]="원격 저장본";assert layouts.save(A,revision,layout)[0]
            page.click("#save");req,res=handle("save");assert res["type"]=="error";assert_modal("message-dialog");assert value()==old
            page.click("#message-apply");page.click("#reload");page.click("#message-cancel");assert value()==old
            page.click("#reload");page.click("#message-apply");handle("request");assert draft()["pages"][0]["name"]=="원격 저장본"
            # Real backup/restore with local file chooser and review stub;
            # approval UI and owner chains are verified in packaged native QA.
            backup=data/"fixture.json"
            page.click("#backup")
            with patch("tkinter.filedialog.asksaveasfilename",return_value=str(backup)):
                handle("backup")
            assert backup.exists();assert_modal("message-dialog");page.click("#message-apply")
            before=draft();page.click("#restore")
            with patch("tkinter.filedialog.askopenfilename",return_value=str(backup)),patch("deskpanel.studio.editor.review_import",return_value=False):
                handle("restore")
            assert draft()==before
            page.click("#restore")
            with patch("tkinter.filedialog.askopenfilename",return_value=str(backup)),patch("deskpanel.studio.editor.review_import",return_value=True):
                handle("restore")
            assert_modal("message-dialog");page.click("#message-apply");assert page.evaluate("state().dirty")
            # Narrow viewport + forced colors. No modal horizontally overflows,
            # Escape closes topmost, focus is restored to the originating control.
            page.set_viewport_size({"width":560,"height":480});page.emulate_media(forced_colors="active")
            page.click("#profile-edit");assert_modal("profile-dialog")
            assert page.locator("#profile-dialog").evaluate("(d)=>d.scrollWidth<=d.clientWidth+2&&d.querySelector('.popup-body').scrollWidth<=d.querySelector('.popup-body').clientWidth+2")
            page.keyboard.press("Escape");expect(page.locator("#profile-dialog")).not_to_be_visible()
            page.click("#tab-design");page.click('[data-slot="0"]');page.click("#gallery")
            assert page.locator("#icon-dialog").evaluate("(d)=>d.scrollWidth<=d.clientWidth+2")
            page.keyboard.press("Escape")
            assert not errors,errors
            print("PASS actual Chromium: profile/modal cancellation, ack states, gallery/image validation, preset identity/error retry, direct action response target guard, CAS/backup/restore, forced colors/resize")
        finally:browser.close()
if __name__=="__main__":main()
