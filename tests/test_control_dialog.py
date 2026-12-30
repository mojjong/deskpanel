"""Native permission registry: stable device IDs, staged approval and no execution."""
import os
import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.agent import add_device,load_devices,device_records,find_device_by_token,rename_device,revoke_device
from deskpanel.control.service import ControlService
from deskpanel.config.layout import LayoutStore
from deskpanel.studio.dialog import popup,configure_theme
import deskpanel.studio.control_dialog as ui


def main():
    if os.name!="nt" and not os.environ.get("DISPLAY"):
        print("SKIP native PC permission popup: no graphical display");return
    with TemporaryDirectory() as temp:
        data=Path(temp);root=tk.Tk();root.withdraw();configure_theme(root)
        execution=[]
        def never(*args,**kwargs):
            execution.append(args);raise AssertionError("Editing must not execute anything")
        ctl=ControlService(data,runner=never,pointer_runner=never,available=lambda:True,icon_extractor=lambda _:None, favicon_extractor=lambda _:None)
        a,at=add_device(data,"Tablet A");b,bt=add_device(data,"Tablet B")
        ctl.set_approved([a["id"]],False)
        first=ctl.add("Existing","keys","CTRL+J")
        layout=LayoutStore(data);layout.save(a["id"],0,{"pages":[{"name":"QA","buttons":[],"hybrid":[]}]})
        prior=layout.get(a["id"])
        def devices():return device_records(data)
        def walk(w):
            for child in w.winfo_children():
                yield child;yield from walk(child)
        def text(w):
            try:return str(w.cget("text"))
            except tk.TclError:return ""
        def button(where,name,klass=None):
            return next(w for w in walk(where) if hasattr(w,"invoke") and text(w)==name and (klass is None or isinstance(w,klass)))
        def row(name):
            return next(w for w in walk(win) if isinstance(w,tk.Frame) and any(isinstance(c,tk.Label) and text(c)==name for c in w.winfo_children()))
        def check(name):
            return button(row(name),"허용",ttk.Checkbutton)
        def selected(w):return root.getboolean(root.getvar(w.cget("variable")))
        def invoke(w):w.invoke();root.update()
        win=popup(root)
        try:
            ui.build_control_dialog(win,ctl,devices,lambda did,n:rename_device(data,did,n),lambda did:revoke_device(data,did))
            root.update()
            assert selected(check("Tablet A")) and not selected(check("Tablet B"))
            invoke(check("Tablet B"))
            assert not ctl.approved(b)
            c,ct=add_device(data,"Tablet C")
            invoke(button(win,"새로고침"))
            assert selected(check("Tablet B")) and not selected(check("Tablet C"))
            assert not ctl.approved(b) and not ctl.approved(c)
            fg=button(win,"현재 프로그램 이름 공유 (자동 프로필)",ttk.Checkbutton)
            invoke(fg);assert not ctl.config["foreground"]
            with patch.object(ui.messagebox,"showinfo"),patch.object(ui.messagebox,"showerror") as error:
                invoke(button(win,"기기 승인 저장"))
                assert not error.called and ctl.approved(a) and ctl.approved(b) and not ctl.approved(c)
                assert ctl.config["foreground"]
                code,lease=ctl.run(a,{"pointer":"open","device":a["id"],"pc_session":"pc-test"},pc_session="pc-test")
                assert code==200
                invoke(check("Tablet A"));assert ctl.approved(a)
                invoke(button(win,"기기 승인 저장"));assert not ctl.approved(a) and find_device_by_token(data,at)
                invoke(check("Tablet A"));invoke(button(win,"기기 승인 저장"));assert ctl.approved(a)
                assert ctl.run(a,{"pointer":"clock","session":lease["session"]},pc_session="pc-test")[0]==409
            with patch.object(ui,"askstring",return_value="Renamed B"):
                invoke(button(row("Tablet B"),"이름 변경"))
            assert any(d.get("alias")=="Renamed B" for d in load_devices(data))
            # Real records expose display alias, so use the current provider name.
            invoke(check("Tablet C"))
            with patch.object(ui.messagebox,"askyesno",return_value=False):
                invoke(button(row("Renamed B"),"페어링 해제"))
            assert find_device_by_token(data,bt)
            with patch.object(ui.messagebox,"askyesno",return_value=True):
                invoke(button(row("Renamed B"),"페어링 해제"))
            assert not find_device_by_token(data,bt) and find_device_by_token(data,at)
            assert selected(check("Tablet C")) and not ctl.approved(c)
            assert layout.get(a["id"])==prior
            tree=next(w for w in walk(win) if isinstance(w,ttk.Treeview))
            assert tree.get_children()==(first,)
            with patch.object(ui,"askstring",return_value="Test shortcut"),patch.object(ui,"capture_shortcut",return_value="CTRL+K"):
                invoke(button(win,"단축키 등록"))
            with patch.object(ui,"askstring",return_value="Canceled"),patch.object(ui,"capture_shortcut",return_value=None):
                invoke(button(win,"단축키 등록"))
            new=next(a for a in ctl.config["actions"] if a["label"]=="Test shortcut")
            assert new["keys"]==[17,75] and not any(a["label"]=="Canceled" for a in ctl.config["actions"])
            tree.selection_set(first);tree.event_generate("<<TreeviewSelect>>");root.update()
            with patch.object(ui.messagebox,"askyesno",return_value=False):
                invoke(button(win,"선택 동작 삭제"))
            assert first in tree.get_children()
            with patch.object(ui.messagebox,"askyesno",return_value=True):
                invoke(button(win,"선택 동작 삭제"))
            assert first not in tree.get_children() and new["id"] in tree.get_children()
            with patch.object(ui,"askstring",return_value="No file"),patch.object(ui.filedialog,"askopenfilename",return_value="") as picker:
                invoke(button(win,"파일 등록"))
                assert picker.called and not root._deskpanel_file_dialog_depth
            assert not any(a["label"]=="No file" for a in ctl.config["actions"])
            # The direct editor callback registers only through local selection,
            # checks the target immediately before add, and never changes a layout.
            with patch.object(ui,"askstring",return_value="Direct shortcut"),patch.object(ui,"capture_shortcut",return_value="CTRL+L"):
                aid=ui.register_action(win,ctl,"shortcut",validate=lambda:True)
                assert any(a["id"]==aid and a["keys"]==[17,76] for a in ctl.config["actions"])
                try:ui.register_action(win,ctl,"shortcut",validate=lambda:False)
                except ValueError:pass
                else:raise AssertionError("stale direct registration was accepted")
            assert sum(a["label"]=="Direct shortcut" for a in ctl.config["actions"])==1
            with patch.object(ui,"choose_program",return_value=""),patch.object(ui,"askstring") as prompt:
                assert ui.register_action(win,ctl,"program") is None
                prompt.assert_not_called()
            import shutil
            local_exe=data/"qa-local.exe";shutil.copyfile(sys.executable,local_exe)
            with patch.object(ui,"choose_program",return_value=str(local_exe)),patch.object(ui,"askstring",return_value="Direct program"):
                aid=ui.register_action(win,ctl,"program")
                # The Windows runner may expose TEMP via a junction or an
                # 8.3 alias. Production resolves and validates the selected
                # local executable before persisting its canonical path.
                registered=next(a for a in ctl.config["actions"] if a["id"]==aid)
                assert registered["kind"]=="app" and registered["label"]=="Direct program"
                selected=local_exe.resolve(strict=True)
                assert Path(registered["path"])==selected and selected.samefile(local_exe)
            assert layout.get(a["id"])==prior
            with patch.object(ctl,"save",side_effect=OSError("QA disk failure")):
                try:ctl.add("Ghost failed","keys","CTRL+M")
                except OSError:pass
                else:raise AssertionError("save failure ignored")
            assert not any(a["label"]=="Ghost failed" for a in ctl.config["actions"])
            assert not execution,execution
            # The modern renderer keeps Tk's root withdrawn. Direct local
            # forms must still map, own focus, and preserve their complete
            # footer in the expanded manual mode.
            win.destroy();root.update()
            assert not root.winfo_viewable()
            import deskpanel.studio.editor as studio
            results=[]
            def modal_check(callback):
                modal=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                try:
                    assert modal.winfo_viewable()
                    callback(modal)
                    results.append(True)
                finally:
                    modal.destroy()
            def check_manual(modal):
                radio=next(w for w in walk(modal) if isinstance(w,ttk.Radiobutton) and w.cget("value")=="manual")
                radio.invoke();modal.update()
                cancel=button(modal,"\ucde8\uc18c")
                submit=button(modal,"\ub4f1\ub85d")
                for footer in (cancel,submit):
                    assert footer.winfo_ismapped()
                    assert footer.winfo_rooty()+footer.winfo_height()<=modal.winfo_rooty()+modal.winfo_height()
            root.after(150,lambda:modal_check(check_manual))
            assert studio.capture_shortcut(root) is None and len(results)==1
            root.after(150,lambda:modal_check(lambda m:next(w for w in walk(m) if isinstance(w,ttk.Entry))))
            assert studio.choose_website(root) is None and len(results)==2
            def check_review(modal):
                view=next(w for w in walk(modal) if isinstance(w,tk.Text))
                assert str(local_exe) in view.get("1.0","end") and "--qa" in view.get("1.0","end")
                assert view.cget("state")=="disabled"
            root.after(150,lambda:modal_check(check_review))
            assert not studio.review_import(root,[{"label":"Restore QA","kind":"app","path":str(local_exe),"arguments":"--qa","cwd":str(data)}])
            assert len(results)==3 and not execution
            print("PASS native permission draft/save, device identity/revocation, pointer lease, registry/cancel/delete, file-picker lifecycle, no execution")
        finally:root.destroy()


if __name__=="__main__":main()
