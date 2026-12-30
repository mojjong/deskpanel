"""Focused shortcut capture, icon selection and live PC color preview."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.studio.editor import shortcut_from_key,choose_program,build_editor,display_names,sync_status,preview_metric_rows
from deskpanel.config.layout import LayoutStore,normalize_button
from deskpanel.control.service import ControlService

rows=[{"id":"dev-a","name":"폰"},{"id":"dev-b","name":"폰"},{"id":"dev-c","name":"폰 (2)"}]
names=display_names(rows)
assert len(set(names.values()))==3 and names==display_names(list(reversed(rows)))
assert not any("dev-" in n for n in names.values())
assert sync_status({"live":True,"ack":2},2,True)=="연결됨 · 동기화 완료 · 제어 허용"
assert "앱 적용 대기" in sync_status({"live":True,"ack":1},2,False)
assert "연결 시 자동 적용" in sync_status({"live":False,"ack":1},2,False)
assert "마지막 설정 적용됨" in sync_status({"live":False,"ack":2},2,True)
assert shortcut_from_key("s",{"SHIFT","CTRL"})=="CTRL+SHIFT+S"
assert shortcut_from_key("F8",{"ALT"})=="ALT+F8"
assert shortcut_from_key("Control_L",{"CTRL"}) is None
assert shortcut_from_key("KP_3",{"CTRL"})=="CTRL+NUM3"
for k,mods in [("F4",{"ALT"}),("r",{"WIN"}),("Delete",{"CTRL","ALT"}),("Escape",{"CTRL","SHIFT"})]:
    try:shortcut_from_key(k,mods)
    except ValueError:pass
    else:raise AssertionError((k,mods))
for k,mods,expected in [("1",{"ALT"},"ALT+1"),("F5",set(),"F5"),("Left",set(),"LEFT"),("space",set(),"SPACE"),("Return",set(),"ENTER"),("Escape",set(),"ESC"),("Tab",set(),"TAB"),("z",set(),"Z"),("KP_1",set(),"NUM1")]:
    assert shortcut_from_key(k,mods)==expected
snapshot={"cpu":{"usage_pct":24,"temp_c":68},"memory":{"usage_pct":63},"gpus":[
    {"id":"amd","name":"AMD Radeon","vendor":"amd","usage_pct":17,"temp_c":None},
    {"id":"nv","name":"NVIDIA GeForce MX","vendor":"nvidia","usage_pct":0,"temp_c":55}]}
assert preview_metric_rows(snapshot)==[("CPU",24,68,True),("GPU 0 · AMD",17,None,True),("GPU 1 · NVIDIA",0,55,True),("RAM",63,None,False)]
assert preview_metric_rows({**snapshot,"gpu_display_ids":["nv"]})[1]==("GPU 1 · NVIDIA",0,55,True)
assert len(preview_metric_rows({**snapshot,"gpu_display_ids":["missing"]}))==4
assert preview_metric_rows(None)==[("CPU",None,None,True),("GPU",None,None,True),("RAM",None,None,False)]
if os.name=="nt":
    with patch("deskpanel.studio.editor.windows_choose_file",return_value="selected.lnk") as picker:
        assert choose_program(None,"C:/Program Files")=="selected.lnk"
        assert picker.call_args.args[1]=="C:/Program Files"
else:
    with patch("deskpanel.studio.editor.filedialog.askopenfilename",return_value="selected.lnk") as picker:
        assert choose_program(None,"C:/Program Files")=="selected.lnk"
        assert picker.call_args.kwargs["initialdir"]=="C:/Program Files"
        assert "*.lnk" in str(picker.call_args.kwargs["filetypes"])
assert normalize_button({"ids":["mute"],"color":"#AABBCC","icon_mode":"glyph"})["color"]=="#aabbcc"
assert normalize_button({"ids":["mute"]})["icon_mode"]=="auto"
try:normalize_button({"ids":["mute"],"icon_mode":"bad"})
except ValueError:pass
else:raise AssertionError("invalid icon mode")
print("PASS shortcut allowlist, direct file chooser and layout color/icon validation")

# Persistent, independent page snapshots preserve both layouts and only use
# registered local actions. Reopening the store simulates a Studio restart.
from deskpanel.config.presets import UserPresetStore
with TemporaryDirectory() as tmp:
    ctl=ControlService(tmp)
    aid=ctl.add("단축키","keys","CTRL+S")
    page={"name":"작업","profile":"code.exe","buttons":[{"ids":[aid],"label":"저장","color":"#123456","hold_id":"mute"}],
          "hybrid":[{"ids":["volume_up"],"label":"볼륨","icon_mode":"library","icon_key":"download"}]}
    store=UserPresetStore(tmp)
    key=store.save("개발",page)
    page["buttons"][0]["label"]="변경"
    store=UserPresetStore(tmp)
    restored=store.create_page(key,ctl)
    assert restored["name"]=="개발" and restored["profile"]=="code.exe"
    assert restored["buttons"][0]["label"]=="저장" and restored["buttons"][0]["hold_id"]=="mute"
    assert restored["hybrid"][0]["icon_key"]=="download"
    restored["buttons"][0]["label"]="복제본"
    assert store.create_page(key,ctl)["buttons"][0]["label"]=="저장"
    try:store.save("개발",page)
    except ValueError:pass
    else:raise AssertionError("duplicate preset")
    store.save("개발 2",page,key)
    assert store.create_page(key,ctl)["buttons"][0]["label"]=="변경"
    ctl.remove(aid)
    try:store.create_page(key,ctl)
    except ValueError:pass
    else:raise AssertionError("deleted action silently accepted")
    store.delete(key)
    assert not UserPresetStore(tmp).list()
    assert restored["buttons"][0]["ids"]==[aid]
    assert not ctl.config["approved"]
print("PASS user presets: persistent snapshots, independent copies, update, delete and missing-action check")

# Program recipes do not depend on an existing page or action ID. They
# materialize foreground-guarded actions only when applied to a page.
with TemporaryDirectory() as tmp:
    ctl=ControlService(tmp);store=UserPresetStore(tmp)
    key=store.save_program("Photo editor","PHOTO.EXE",[{"label":"저장","shortcut":"shift+ctrl+s"},{"label":"찾기","shortcut":"CTRL+F"}])
    assert not ctl.config["actions"]
    row=UserPresetStore(tmp).list()[key]
    assert row["process"]=="photo.exe" and row["buttons"][0]["shortcut"]=="CTRL+SHIFT+S"
    page=UserPresetStore(tmp).create_page(key,ctl)
    assert page["profile"]=="photo.exe" and len(page["buttons"])==15 and len(page["hybrid"])==9
    assert page["buttons"][2]=={"empty":True} and page["hybrid"][2]=={"empty":True}
    aid=page["buttons"][0]["ids"][0]
    assert ctl.actions()[aid]["target_process"]=="photo.exe"
    assert store.create_page(key,ctl)==page and len(ctl.config["actions"])==2
    ctl.remove(aid)
    assert store.create_page(key,ctl)["buttons"][0]["ids"][0]!=aid
    store.save_program("Photo editor","photo.exe",[{"label":"찾기","shortcut":"CTRL+F"}],key)
    assert len(store.list()[key]["buttons"])==1 and page["buttons"][0]["label"]=="저장"
    for exe,values in (("bad/path.exe",row["buttons"]),("photo.exe",[{"label":"차단","shortcut":"ALT+F4"}]),("photo.exe",[]),("photo.exe",row["buttons"]*8)):
        try:store.save_program("invalid",exe,values)
        except ValueError:pass
        else:raise AssertionError("invalid program preset")
    legacy=store.save("이전 저장 페이지",page)
    assert "page" in UserPresetStore(tmp).list()[legacy]
    store.delete(key)
    assert legacy in store.list() and not ctl.config["approved"]
print("PASS program presets: local recipes, foreground guard, independent pages, legacy compatibility")

if os.name=="nt":
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk();root.geometry("1100x650")
    def children(w):
        return [c for x in w.winfo_children() for c in [x,*children(x)]]
    try:
        with TemporaryDirectory() as tmp:
            layouts=LayoutStore(tmp);control=ControlService(tmp,available=lambda:True)
            did="dev-12345678"
            outer,refresh=build_editor(root,layouts,control,lambda:[{"id":did,"name":"test","live":True}],lambda:None,metrics=lambda:snapshot)
            outer.pack(fill="both",expand=True);refresh();root.update()
            def b(text):return next(w for w in children(outer) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")==text)
            def preview_labels():return [w.cget("text") for w in children(outer) if isinstance(w,tk.Label)]
            assert all(t in preview_labels() for t in ("GPU 0 · AMD","GPU 1 · NVIDIA","17%  —","0%  55°C","63%"))
            name_entry=next(w for w in children(outer) if isinstance(w,ttk.Entry) and not isinstance(w,ttk.Combobox))
            # A menu return with unchanged layout revision must preserve the
            # actual preview widgets (including decoded images) and selection.
            preview_cell=next(w for w in children(outer) if isinstance(w,tk.Label) and hasattr(w,"_deskpanel_photo") and "볼륨 업" in w.cget("text"))
            refresh();root.update()
            assert preview_cell.winfo_exists()
            original=name_entry.get();name_entry.delete(0,"end");name_entry.insert(0,"편집 중")
            refresh();root.update()
            assert name_entry.get()=="편집 중" and preview_cell.winfo_exists()
            snapshot["gpus"][0]["usage_pct"]=25;snapshot["gpu_display_ids"]=["amd"]
            root.after(3200,root.quit);root.mainloop();root.update()
            assert "GPU 0 · AMD" in preview_labels() and "GPU 1 · NVIDIA" not in preview_labels()
            assert "25%  —" in preview_labels() and name_entry.get()=="편집 중"
            snapshot.pop("gpu_display_ids");name_entry.delete(0,"end");name_entry.insert(0,original)
            root.after(3200,root.quit);root.mainloop();root.update()
            assert all(t in preview_labels() for t in ("GPU 0 · AMD","GPU 1 · NVIDIA"))
            print("PASS live multi-GPU preview, display selection and preservation of unsaved editor values")
            # Closed combo boxes never change value; wheel over any inspector
            # child scrolls the editor instead. Opening the list remains normal.
            combo_rows=[w for w in children(outer) if isinstance(w,ttk.Combobox) and "볼륨 업" in w["values"] and "자동 닫기" not in w["values"]]
            assert len(combo_rows)==5
            def visible_actions():return [w for w in combo_rows if w.winfo_ismapped()]
            assert len(visible_actions())==1
            plus=b("+ 실행 동작 추가")
            for n in range(2,6):
                plus.invoke();root.update()
                assert len(visible_actions())==n
            assert str(plus.cget("state"))=="disabled"
            for w,value in zip(combo_rows,("볼륨 업","음소거","다음 곡","볼륨 다운","재생 / 정지")):w.set(value)
            # Tab switching must not clear edits or pending action rows.
            b("디자인").invoke();root.update()
            assert not visible_actions() and b("아이콘 모음").winfo_ismapped()
            assert b("적용").winfo_ismapped()
            b("동작").invoke();root.update()
            assert len(visible_actions())==5 and [w.get() for w in combo_rows]==["볼륨 업","음소거","다음 곡","볼륨 다운","재생 / 정지"]
            root.geometry("1100x420");root.update()
            assert b("적용").winfo_ismapped()
            assert b("적용").winfo_rooty()+b("적용").winfo_height()<=root.winfo_rooty()+root.winfo_height()
            canvas=next(w for w in children(outer) if isinstance(w,tk.Canvas))
            canvas.yview_moveto(0);root.update()
            assert canvas.yview()[1]<1
            before=canvas.yview()[0]
            combo_rows[0].event_generate("<MouseWheel>",delta=-120);root.update()
            assert canvas.yview()[0]>before and combo_rows[0].get()=="볼륨 업"
            before=canvas.yview()[0]
            plus.event_generate("<MouseWheel>",delta=120);root.update()
            assert canvas.yview()[0]<before
            canvas.yview_moveto(1);root.update()
            assert canvas.yview()[1]>.99
            # A selection outside the editor must not change on wheel either.
            device_combo=next(w for w in children(outer) if isinstance(w,ttk.Combobox) and w not in combo_rows and "test" in w.get())
            previous=device_combo.get()
            device_combo.event_generate("<MouseWheel>",delta=-120);root.update()
            assert device_combo.get()==previous
            # Actual custom dropdown opens without system selection and closes via Escape.
            from deskpanel.studio.dialog import RoundedCombobox, RoundedButton, PopupWindow
            assert isinstance(device_combo,RoundedCombobox) and isinstance(plus,RoundedButton)
            active=device_combo.get();device_combo._open();root.update()
            assert device_combo._dropdown is not None and device_combo._dropdown.overrideredirect()
            device_combo._dropdown.event_generate("<Escape>");root.update()
            assert device_combo._dropdown is None and device_combo.get()==active
            # Removing the second row compacts later actions and restores the
            # add button; stored multi-action buttons reopen with their rows.
            minus=next(w for w in combo_rows[1].master.winfo_children() if isinstance(w,(tk.Button,ttk.Button)))
            minus.invoke();root.update()
            assert len(visible_actions())==4 and str(plus.cget("state"))=="normal", (len(visible_actions()),str(plus.cget("state")))
            assert [w.get() for w in visible_actions()]==["볼륨 업","다음 곡","볼륨 다운","재생 / 정지"]
            b("저장 및 동기화").invoke();root.update()
            assert layouts.get(did)["layout"]["pages"][0]["hybrid"][0]["ids"]==["volume_up","next","volume_down","play_pause"]
            assert len(visible_actions())==4
            b("초기화").invoke();b("저장 및 동기화").invoke();root.update()
            assert len(visible_actions())==1
            root.geometry("1100x650");root.update()
            print("PASS closed combo wheel guard, inspector scrolling, expandable ordered actions and reset")
            b("디자인").invoke();root.update()
            with patch("deskpanel.studio.editor.colorchooser.askcolor",return_value=((51,102,153),"#336699")):b("배경색").invoke()
            root.update()
            assert any(isinstance(w,tk.Label) and "볼륨 업" in w.cget("text") and w.cget("bg")=="#336699" for w in children(outer))
            assert not any(isinstance(w,ttk.Combobox) and any(str(v).startswith("기본 / 프로그램 자동") for v in w["values"]) for w in children(outer))
            with patch("deskpanel.studio.editor.choose_button_icon",return_value=("glyph","★","","normal")):
                b("아이콘 모음").invoke();root.update()
            assert any(isinstance(w,tk.Label) and "★" in w.cget("text") and "볼륨 업" in w.cget("text") for w in children(outer))
            b("저장 및 동기화").invoke();root.update()
            row=layouts.get(did)["layout"]["pages"][0]["hybrid"][0]
            assert row["color"]=="#336699" and row["icon"]=="★" and row["icon_mode"]=="glyph",row
            # Clear color without losing glyph selection.
            b("기본").invoke();b("저장 및 동기화").invoke()
            row=layouts.get(did)["layout"]["pages"][0]["hybrid"][0]
            assert row["color"]=="" and row["icon"]=="★"
            with patch("deskpanel.studio.editor.choose_button_icon",return_value=("glyph","⏻","","normal")) as picker:
                b("아이콘 모음").invoke();root.update()
                assert picker.call_args.kwargs["initial_glyph"]=="★"
            assert any(isinstance(w,tk.Label) and w.cget("text")=="볼륨 업" and w.cget("image") for w in children(outer))
            b("저장 및 동기화").invoke()
            assert layouts.get(did)["layout"]["pages"][0]["hybrid"][0]["icon"]=="⏻"
            with patch("deskpanel.studio.editor.choose_button_icon",return_value=("library","star","#f87171","large")):
                b("아이콘 모음").invoke();root.update()
            b("저장 및 동기화").invoke();root.update()
            icon_row=layouts.get(did)["layout"]["pages"][0]["hybrid"][0]
            assert icon_row["icon_mode"]=="library" and icon_row["icon_key"]=="star",icon_row
            assert icon_row["icon_tint"]=="#f87171" and icon_row["icon_scale"]=="large",icon_row
            b("작게").invoke();root.update()
            b("저장 및 동기화").invoke();root.update()
            assert layouts.get(did)["layout"]["pages"][0]["hybrid"][0]["icon_scale"]=="small"
            b("동작").invoke();root.update()
            auto=next(w for w in children(outer) if isinstance(w,ttk.Checkbutton) and w.cget("text")=="자동 프로필 전환")
            assert auto.instate(["selected"])
            auto.focus_force();root.update()
            auto.event_generate("<KeyPress-space>");auto.event_generate("<KeyRelease-space>")
            assert not auto.instate(["selected"])
            b("저장 및 동기화").invoke();root.update()
            assert layouts.get(did)["layout"]["auto_profile"] is False
            auto.invoke();b("저장 및 동기화").invoke();root.update()
            assert layouts.get(did)["layout"]["auto_profile"] is True
            # Real Tk manual registration handles Alt+1 even when WM_SYSKEYDOWN
            # is swallowed by Windows. No key events are sent to other programs.
            from deskpanel.studio.editor import capture_shortcut
            capture_errors=[]
            def manual_alt():
                win=next((w for w in children(outer) if isinstance(w,tk.Toplevel) and w.title()=="단축키 등록"),None)
                try:
                    assert win is not None
                    next(w for w in children(win) if isinstance(w,ttk.Radiobutton) and w.cget("text")=="수동 지정").invoke()
                    checks={w.cget("text"):w for w in children(win) if isinstance(w,ttk.Checkbutton)}
                    assert set(checks)=={"CTRL","ALT","SHIFT"}
                    for key in ("CTRL","ALT","SHIFT"):
                        check=checks[key];assert not check.instate(["selected"])
                        check.invoke();assert check.instate(["selected"])
                        if key!="ALT":check.invoke();assert not check.instate(["selected"])
                    combo=next(w for w in children(win) if isinstance(w,ttk.Combobox));combo.set("1");combo.event_generate("<<ComboboxSelected>>")
                    next(w for w in children(win) if isinstance(w,ttk.Button) and w.cget("text")=="등록").invoke()
                except BaseException as exc:
                    capture_errors.append(exc)
                    if win and win.winfo_exists():win.destroy()
            root.after(250,manual_alt)
            assert capture_shortcut(outer)=="ALT+1" and not capture_errors,capture_errors
            # Exercise the actual gallery and confirmation dialog, not just mocked editor callbacks.
            from deskpanel.studio.editor import choose_button_icon
            from deskpanel.studio.dialog import work_area, messagebox
            errors=[]
            def interact_gallery():
                win=next((w for w in children(outer) if isinstance(w,tk.Toplevel) and w.title()=="아이콘 모음"),None)
                try:
                    assert win is not None
                    l,t,r,bounds=work_area(outer)
                    assert abs(win.winfo_rootx()+win.winfo_width()/2-(l+r)/2)<40
                    assert abs(win.winfo_rooty()+win.winfo_height()/2-(t+bounds)/2)<50
                    assert not any(isinstance(w,tk.Label) and "192종" in w.cget("text") for w in children(win))
                    search=next(w for w in children(win) if type(w)==tk.Entry)
                    search.insert(0,"다운로드")
                    next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="다운로드").invoke()
                    next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="선택 적용").invoke()
                except BaseException as exc:
                    errors.append(exc)
                    if win and win.winfo_exists():win.destroy()
            root.after(220,interact_gallery)
            picked=choose_button_icon(outer,tmp,preview_name="다운로드")
            assert not errors,errors
            assert picked and picked[:2]==("library","download"),picked
            def interact_glyph_gallery():
                win=next((w for w in children(outer) if isinstance(w,tk.Toplevel) and w.title()=="아이콘 모음"),None)
                try:
                    assert win is not None
                    next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="문자").invoke()
                    search=next(w for w in children(win) if type(w)==tk.Entry)
                    search.insert(0,"별")
                    next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="★\n별").invoke()
                    next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="선택 적용").invoke()
                except BaseException as exc:
                    errors.append(exc)
                    if win and win.winfo_exists():win.destroy()
            root.after(220,interact_glyph_gallery)
            picked=choose_button_icon(outer,tmp,preview_name="별")
            assert not errors,errors
            assert picked==("glyph","★","","normal"),picked
            def cancel_dialog():
                win=next(w for w in children(root) if isinstance(w,tk.Toplevel) and w.title()=="테스트 확인")
                next(w for w in children(win) if isinstance(w,(tk.Button,ttk.Button)) and w.cget("text")=="취소").invoke()
            root.after(120,cancel_dialog)
            assert not messagebox.askyesno("테스트 확인","실행할까요?",parent=outer)
            # Restore a portable profile via actual PC editor callbacks. Review is
            # mocked to avoid a blocking interactive prompt on CI; no app executes.
            from deskpanel.config.profiles import make_backup,write_json,read_json
            from deskpanel.control.app_icon import png_data,digest
            from PIL import Image
            aid="custom_0000000000000042"
            path=Path(tmp)/"restore-test.exe";path.write_bytes(b"MZ")
            icon=png_data(Image.new("RGBA",(32,32),(100,200,150,255)))
            action={"id":aid,"kind":"app","label":"복원 프로그램","icon":"◇","path":str(path),"icon_data":icon,"icon_digest":digest(icon)}
            layout={"pages":[{"name":"복원","profile":"","buttons":[],"hybrid":[{"label":"복원 프로그램","ids":[aid]}]}]}
            bundle=Path(tmp)/"profile.json";write_json(bundle,make_backup(layout,[action]))
            with patch("deskpanel.studio.editor.filedialog.askopenfilename",return_value=str(bundle)),patch("deskpanel.studio.editor.review_import",return_value=True),patch("deskpanel.studio.editor.messagebox.showinfo"),patch("deskpanel.studio.editor.messagebox.showwarning"):
                b("복원").invoke();root.update()
            b("저장 및 동기화").invoke();root.update()
            assert layouts.get(did)["layout"]["pages"][0]["hybrid"][0]["ids"]==[aid]
            assert control.actions()[aid]["icon_data"]==icon
            assert not control.approved({"id":did})
            output=Path(tmp)/"roundtrip.json"
            with patch("deskpanel.studio.editor.filedialog.asksaveasfilename",return_value=str(output)),patch("deskpanel.studio.editor.messagebox.showinfo"):
                b("백업").invoke()
            assert read_json(output)["actions"][0]["id"]==aid
            # Register website on the real editor and persist the selected browser/mode.
            control.favicon_extractor=lambda _:icon
            with patch("deskpanel.studio.editor.choose_website",return_value=("유튜브",{"url":"https://youtube.com","browser":"whale","open_mode":"window"})):
                menu=next(w for w in children(outer) if isinstance(w,tk.Menu) and w.index("end") is not None and any(w.type(i)=="command" and w.entrycget(i,"label")=="웹사이트 등록" for i in range(w.index("end")+1)))
                menu.invoke(next(i for i in range(menu.index("end")+1) if menu.type(i)=="command" and menu.entrycget(i,"label")=="웹사이트 등록"))
            control.fill_icons(wait=True)
            b("저장 및 동기화").invoke();root.update()
            webid=layouts.get(did)["layout"]["pages"][0]["hybrid"][0]["ids"][0]
            webaction=control.actions()[webid]
            assert webaction["kind"]=="website" and webaction["browser"]=="whale" and webaction["open_mode"]=="window"
            assert webaction["icon_data"]==icon
            assert not control.approved({"id":did})
            # Create a custom program from scratch in the actual popup,
            # without copying the currently selected page.
            b("프리셋 추가").invoke();root.update()
            win=next(w for w in children(outer) if isinstance(w,tk.Toplevel) and w.title()=="버튼 프리셋")
            assert isinstance(win,PopupWindow) and win.overrideredirect()
            def preset_button(text):return next(w for w in children(win) if isinstance(w,ttk.Button) and w.cget("text")==text)
            def fit(window,button):
                window.update_idletasks()
                assert button.winfo_ismapped() and button.winfo_height()>=button.winfo_reqheight()
                assert button.winfo_rooty()+button.winfo_height()<=window.winfo_rooty()+window.winfo_height()
            fit(win,preset_button("새 페이지 추가"));fit(win,preset_button("취소"))
            editor_errors=[]
            def interact_recipe():
                dialog=next((w for w in children(win) if isinstance(w,tk.Toplevel) and w.title()=="사용자 프로그램 프리셋"),None)
                try:
                    assert dialog is not None
                    def recipe_btn(t):return next(w for w in children(dialog) if isinstance(w,ttk.Button) and w.cget("text")==t)
                    fields=[w for w in children(dialog) if type(w)==ttk.Entry]
                    assert len(fields)==4
                    for f,v in zip(fields,("내 프로그램","myprogram.exe","저장","CTRL+S")):f.insert(0,v)
                    recipe_btn("버튼 추가").invoke()
                    fields[2].insert(0,"검색");fields[3].insert(0,"CTRL+F");recipe_btn("버튼 추가").invoke()
                    fit(dialog,recipe_btn("프리셋 저장"));fit(dialog,recipe_btn("취소"))
                    recipe_btn("프리셋 저장").invoke()
                except BaseException as exc:
                    editor_errors.append(exc)
                    if dialog and dialog.winfo_exists():dialog.destroy()
            root.after(250,interact_recipe)
            preset_button("+ 프로그램 추가").invoke();root.update()
            assert not editor_errors,editor_errors
            pp=next(w for w in children(win) if isinstance(w,ttk.Combobox) and "사용자 · 내 프로그램" in w["values"])
            assert pp.get()=="사용자 · 내 프로그램"
            assert str(preset_button("프리셋 편집").cget("state"))=="normal"
            with patch("deskpanel.studio.editor.messagebox.askyesno",return_value=False):
                preset_button("새 페이지 추가").invoke();root.update()
            b("저장 및 동기화").invoke();root.update()
            pages=layouts.get(did)["layout"]["pages"]
            assert len(pages)==2 and pages[1]["name"]=="내 프로그램" and pages[1]["profile"]=="myprogram.exe"
            assert pages[1]["hybrid"][0]["label"]=="저장" and pages[1]["hybrid"][1]["label"]=="검색"
            assert control.actions()[pages[1]["hybrid"][0]["ids"][0]]["target_process"]=="myprogram.exe"
            assert pages[0]["hybrid"][0]["ids"]==[webid]
            # Verify choosing a desktop action replaces an old auto glyph and
            # the PC preview paints the dedicated image, not a fallback symbol.
            action_combo=next(w for w in children(outer) if isinstance(w,ttk.Combobox) and "이전 데스크톱" in w["values"] and "자동 닫기" not in w["values"])
            action_combo.set("이전 데스크톱");action_combo.event_generate("<<ComboboxSelected>>");root.update()
            name_field=next(w for w in children(outer) if type(w)==ttk.Entry)
            name_field.delete(0,"end");name_field.insert(0,"이전 데스크톱")
            b("저장 및 동기화").invoke();root.update()
            stored=layouts.get(did)["layout"]["pages"][1]["hybrid"][0]
            assert stored["ids"]==["desktop_left"] and stored["icon"]=="←"
            assert any(isinstance(w,tk.Label) and w.cget("text")=="이전 데스크톱" and w.cget("image") for w in children(outer))
            outer.destroy()
        print("PASS actual Tk color preview, preset selection, persistent save and integrated profile backup/restore")
    finally:root.destroy()

# Verify navigation through the real Studio shell, not just editor refresh.
if os.name=="nt":
    from deskpanel.studio.window import build_dashboard
    root=tk.Tk()
    try:
        with TemporaryDirectory() as tmp:
            layouts=LayoutStore(tmp);control=ControlService(tmp,available=lambda:True)
            did="dev-12345678";calls=[]
            def devices():
                calls.append(True)
                return [{"id":did,"name":"test","live":True}]
            noop=lambda:None
            toggled=[]
            image=tk.PhotoImage(master=root,width=16,height=16)
            update=build_dashboard(root,"test",image,show_pair=noop,check_update=noop,
                toggle_auto=lambda:toggled.append("auto"),toggle_startup=lambda:toggled.append("startup"),
                setup_permission=noop,setup_driver=noop,remove_permission=noop,show_logs=noop,show_control=noop,
                quit_agent=noop,hide=noop,can_update=True,can_startup=False,layouts=layouts,control=control,devices=devices)
            root.update()
            def find(text,kind):
                return next(w for w in children(root) if isinstance(w,kind) and w.cget("text")==text)
            auto=find("자동 업데이트",ttk.Checkbutton)
            startup=find("Windows 자동 실행",ttk.Checkbutton)
            assert auto.cget("style")==startup.cget("style")=="Panel.TCheckbutton"
            update({},connection="test",paired=1,auto=True,startup=True,sensor="test",busy=False)
            root.update()
            assert auto.instate(["selected"]) and startup.instate(["selected","disabled"])
            auto.focus_force();root.update()
            auto.event_generate("<KeyPress-space>");auto.event_generate("<KeyRelease-space>")
            startup.invoke()
            assert not auto.instate(["selected"]) and startup.instate(["selected","disabled"])
            assert toggled==["auto"],toggled
            dashboard=find("메인보드",tk.Label)
            heading=find("기기별 버튼 편집",tk.Label)
            editor=heading.master.master
            edit_button=find("버튼 편집 · 프로필",ttk.Button)
            dash_button=find("대시보드",ttk.Button)
            dashboard_page=dashboard.master.master
            host=editor.master
            def current_page():
                return host.winfo_children()[-1]
            assert dashboard.winfo_viewable() and heading.winfo_viewable()
            assert current_page()==dashboard_page
            # Page transitions must never unmap either subtree.
            map_events=[]
            for page in (dashboard_page,editor):
                for event in ("<Map>","<Unmap>"):
                    page.bind(event,lambda e:map_events.append(e.type),add="+")
            edit_button.invoke();root.update()
            assert current_page()==editor and calls
            cell=next(w for w in children(editor) if isinstance(w,tk.Label) and hasattr(w,"_deskpanel_photo") and "볼륨 업" in w.cget("text"))
            field=next(w for w in children(editor) if type(w)==ttk.Entry)
            field.delete(0,"end");field.insert(0,"편집 유지")
            dash_button.invoke();root.update()
            assert current_page()==dashboard_page
            old_calls=len(calls)
            root.after(3200,root.quit);root.mainloop()
            assert len(calls)==old_calls, "hidden editor still polls devices"
            edit_button.invoke();root.update()
            assert current_page()==editor
            assert cell.winfo_exists() and field.get()=="편집 유지"
            assert not map_events, "menu transition remapped a page"
            assert dashboard.winfo_viewable() and heading.winfo_viewable()
            print("PASS Studio navigation stacks mapped pages without remapping, skips inactive polling and retains preview/form")
    finally:root.destroy()

# Run the hybrid widget workflow on the existing Windows Studio CI entry point.
from test_hybrid_panel import model as check_panel_model, studio as check_panel_studio
check_panel_model()
if os.name=="nt" or os.environ.get("DISPLAY"):check_panel_studio()
