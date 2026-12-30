"""Widget-strip persistence and real Studio edit/apply/sync with no generated input."""
import os
import sys
import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deskpanel.control.service import ControlService
from deskpanel.config.layout import LayoutStore, default_layout, normalize_hybrid_panel, normalize_layout
from deskpanel.config.profiles import make_backup, plan_restore
from deskpanel.studio.editor import build_editor


BASE = {"order":["clock","monitor","touchpad"], "hidden":["touchpad"],
        "side":"left", "width":38, "sensitivity":1}
CHANGED = {"order":["touchpad","clock","monitor"], "hidden":["clock"],
           "side":"right", "width":57, "sensitivity":2.25}


def model():
    assert normalize_hybrid_panel({}) == BASE
    legacy = default_layout()
    assert "hybrid_panel" not in normalize_layout(legacy)
    assert normalize_layout({**legacy, "hybrid_panel":BASE}) == normalize_layout(legacy)
    assert normalize_hybrid_panel({"hidden":[]})["hidden"]==[]
    assert normalize_hybrid_panel({"hidden":["touchpad","clock"]})["hidden"]==["clock","touchpad"]
    for width in (30,60):
        for speed in (0.5,1.23456789,3):
            checked=normalize_hybrid_panel({"width":width,"sensitivity":speed})
            assert (checked["width"], checked["sensitivity"]) == (width,speed)
    for broken in (None, [], {"order": ["clock","monitor"]}, {"order":["clock","clock","touchpad"]},
                   {"order":["clock","monitor","unknown"]}, {"order":None}, {"hidden":"clock"},
                   {"hidden":["clock","clock"]}, {"hidden":["clock","monitor","touchpad"]},
                   {"hidden":["other"]}, {"hidden":[{}]}, {"side":"top"}, {"width":True},
                   {"width":40.2}, {"width":29}, {"width":61}, {"sensitivity":"1"},
                   {"sensitivity":True}, {"sensitivity":None}, {"sensitivity":0.49},
                   {"sensitivity":3.01}, {"sensitivity":float("nan")}, {"sensitivity":float("inf")}):
        try:normalize_layout({**legacy,"hybrid_panel":broken})
        except ValueError:pass
        else:raise AssertionError(broken)
    with TemporaryDirectory() as tmp:
        ctl=ControlService(tmp)
        store=LayoutStore(tmp)
        a,b="dev-12345678","dev-87654321"
        legacy["pages"] += [{"name":"Studio","profile":"code.exe","buttons":[],"hybrid":[{"ids":["mute"]}]}]
        legacy["auto_profile"]=False;legacy["default_page"]=1
        original=normalize_layout(legacy)
        ok,r=store.save(a,0,legacy);assert ok
        assert store.save(a,1,{**legacy,"hybrid_panel":BASE}) == (True,r)
        assert store.save(b,0,legacy)[0]
        ok,r=store.save(a,1,{**legacy,"hybrid_panel":CHANGED})
        assert ok and r["revision"]==2
        assert LayoutStore(tmp).get(a)["layout"] == {**original,"hybrid_panel":CHANGED}
        assert LayoutStore(tmp).get(b)["layout"] == original
        assert not store.save(a,1,legacy)[0]
        assert plan_restore(make_backup(r["layout"],[]),ctl).layout == r["layout"]
        assert plan_restore(legacy,ctl).layout==original
        assert store.save(a,2,r["layout"])[1]["revision"]==2
        assert store.save(a,2,{**r["layout"],"hybrid_panel":BASE})[1]["layout"]==original
    print("PASS hybrid widgets: beta.55 defaults, bounds, schema validation, device CAS/isolation and backup/restore")


def studio():
    def children(w):
        return [c for x in w.winfo_children() for c in [x,*children(x)]]
    def match(w,kind,text):
        return next(c for c in children(w) if isinstance(c,kind) and str(c.cget("text"))==text)
    def visibility(win, name):
        return next(c for c in children(win) if isinstance(c,ttk.Checkbutton)
                    and str(c.cget("text")).startswith(name + "  ·  "))
    root=tk.Tk()
    root.geometry("1100x650")
    errors=[]
    root.report_callback_exception=lambda kind,exc,tb:errors.append(exc)
    try:
        with TemporaryDirectory() as tmp:
            rows=[{"id":"dev-12345678","name":"One","live":True},{"id":"dev-87654321","name":"Two","live":True}]
            layouts=LayoutStore(tmp);control=ControlService(tmp,available=lambda:True)
            outer,refresh=build_editor(root,layouts,control,lambda:rows,lambda:None)
            outer.pack(fill="both",expand=True);refresh();root.update()

            def widgets(kind):
                return [w for w in children(outer) if isinstance(w,kind)]
            def button(text):return match(outer,ttk.Button,text)
            def open_dialog(work):
                def visit():
                    win=next(c for c in children(outer) if isinstance(c,tk.Toplevel) and c.title()=="하이브리드 위젯 설정")
                    try:work(win)
                    except Exception as exc:
                        errors.append(exc)
                        win.destroy()
                root.after(30,visit)
                # A hard stop prevents regressions in dialog discovery stranding CI in a modal wait.
                def close_stuck():
                    errors.append(AssertionError("hybrid panel dialog did not complete"))
                    for c in children(outer):
                        if isinstance(c,tk.Toplevel) and c.winfo_exists():c.destroy()
                timeout=root.after(3000,close_stuck)
                try:button("위젯 설정").invoke()
                finally:root.after_cancel(timeout)
                root.update()
                if errors:raise errors[0]
            def change(win):
                pad=visibility(win,"터치패드")
                def up():
                    row=pad.grid_info()["row"]
                    next(w for w in children(win) if isinstance(w,ttk.Button) and w.cget("text")=="위로"
                         and w.grid_info()["row"]==row).invoke()
                assert pad.cget("text")=="터치패드  ·  숨김" and not pad.instate(["selected"])
                # Exercise the actual TCheckbutton Space binding, not just invoke().
                pad.focus_force();win.update()
                assert win.focus_get()==pad
                pad.event_generate("<KeyPress-space>");pad.event_generate("<KeyRelease-space>")
                assert pad.cget("text")=="터치패드  ·  표시" and pad.instate(["selected"])
                up();up()
                assert int(pad.grid_info()["row"])==0
                clock=visibility(win,"시계 · 날씨")
                mon=visibility(win,"PC 상태")
                clock.invoke();mon.invoke()
                assert pad.instate(["selected","disabled"]) and pad.cget("text")=="터치패드  ·  표시 (필수)"
                pad.invoke()
                assert pad.instate(["selected","disabled"])
                mon.invoke()
                match(win,ttk.Radiobutton,"오른쪽").invoke()
                widths,speeds=[w for w in children(win) if isinstance(w,ttk.Combobox)]
                widths.set("57");speeds.set("2.25")
                match(win,ttk.Button,"변경 적용").invoke()

            # The dialog must not replace the selected key or reload its unsaved form.
            entry=next(w for w in widgets(ttk.Entry) if type(w) is ttk.Entry)
            key=next(w for w in widgets(tk.Label) if hasattr(w,"_deskpanel_photo") and "볼륨 업" in w.cget("text"))
            deck=key.master
            entry.delete(0,"end");entry.insert(0,"작성 중")
            open_dialog(change)
            assert layouts.get(rows[0]["id"])["revision"]==0
            assert entry.get()=="작성 중" and key.winfo_exists() and len(deck.winfo_children())==9
            assert int(deck.grid_info()["column"])==0
            pad_label=match(outer,tk.Label,"터치패드\n2.25배 · 미리보기")
            assert pad_label.winfo_viewable() and not match(outer,tk.Label,"12:34").winfo_viewable()
            strip=pad_label.master.master;area=strip.master
            assert int(strip.grid_info()["column"])==1 and area.grid_columnconfigure(1)["weight"]==57
            assert abs(strip.winfo_width()/area.winfo_width()-.57)<.04

            button("저장 및 동기화").invoke();root.update()
            saved=layouts.get(rows[0]["id"])["layout"]
            assert saved["hybrid_panel"]==CHANGED and saved["pages"][0]["hybrid"][0]["label"]=="작성 중"
            def restored(win):
                assert match(win,ttk.Radiobutton,"오른쪽").instate(["selected"])
                assert not visibility(win,"시계 · 날씨").instate(["selected"])
                assert visibility(win,"시계 · 날씨").cget("text")=="시계 · 날씨  ·  숨김"
                assert visibility(win,"터치패드").cget("text")=="터치패드  ·  표시"
                assert int(visibility(win,"터치패드").grid_info()["row"])==0
                visibility(win,"시계 · 날씨").invoke()
                match(win,ttk.Button,"취소").invoke()
            open_dialog(restored)
            assert not match(outer,tk.Label,"12:34").winfo_viewable()
            picker=next(w for w in widgets(ttk.Combobox) if any("One" in i for i in w["values"]))
            for idx in (1,0):
                picker.current(idx);picker.event_generate("<<ComboboxSelected>>");root.update()
                assert match(outer,tk.Label,"12:34").winfo_viewable()==bool(idx)
            # Additional pages share the same strip. Other modes ignore it.
            button("페이지 추가").invoke();root.update()
            assert not match(outer,tk.Label,"12:34").winfo_viewable()
            match(outer,tk.Radiobutton,"펫").invoke();root.update()
            assert match(outer,tk.Label,"12:34").winfo_viewable()
            match(outer,tk.Radiobutton,"컨트롤").invoke();root.update()
            assert not any(w.cget("text")=="위젯 설정" for w in widgets(ttk.Button))
            assert not errors,errors
            print("PASS actual Studio: apply/reorder, last visible lock, preview orientation/ratio, preserve draft and 9 keys, sync, cancel, devices/pages/modes")
    finally:root.destroy()


if __name__=="__main__":
    model()
    if os.name=="nt" or os.environ.get("DISPLAY"):studio()
    else:print("SKIP actual Studio: no graphical display")
