"""Own visible native Studio dialogs from the separate WebView2 HWND.

Only HWNDs verified to belong to our renderer process are used. Tk keeps its
normal widget/grab lifecycle; the Win32 owner fixes cross-process stacking.
"""
import os
from contextlib import contextmanager
import weakref

def _user():
    if os.name != "nt":return None
    import ctypes
    from ctypes import wintypes as w
    u=ctypes.WinDLL("user32",use_last_error=True)
    def fn(name,args,restype):
        f=getattr(u,name);f.argtypes=args;f.restype=restype
    fn("IsWindow",[w.HWND],w.BOOL)
    fn("IsWindowVisible",[w.HWND],w.BOOL)
    fn("IsWindowEnabled",[w.HWND],w.BOOL)
    fn("GetWindowThreadProcessId",[w.HWND,ctypes.POINTER(w.DWORD)],w.DWORD)
    fn("GetAncestor",[w.HWND,w.UINT],w.HWND)
    fn("GetWindow",[w.HWND,w.UINT],w.HWND)
    fn("GetForegroundWindow",[],w.HWND)
    fn("SetForegroundWindow",[w.HWND],w.BOOL)
    fn("SetWindowPos",[w.HWND,w.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.UINT],w.BOOL)
    fn("EnableWindow",[w.HWND,w.BOOL],w.BOOL)
    if hasattr(u,"SetWindowLongPtrW"):
        fn("SetWindowLongPtrW",[w.HWND,ctypes.c_int,ctypes.c_ssize_t],ctypes.c_ssize_t)
        u.set_owner=u.SetWindowLongPtrW
    else:
        fn("SetWindowLongW",[w.HWND,ctypes.c_int,w.LONG],w.LONG)
        u.set_owner=u.SetWindowLongW
    return u

def _belongs(u,hwnd,pid):
    if not hwnd or not pid or not u.IsWindow(hwnd):return False
    import ctypes
    from ctypes import wintypes
    actual=wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd,ctypes.byref(actual))
    return actual.value==pid

def register_owner(root,hwnd,pid):
    """Accept only the top-level window owned by the exact spawned child."""
    if type(hwnd) is not int or hwnd<=0:return False
    try:
        u=_user()
        if not u or not _belongs(u,hwnd,pid) or u.GetAncestor(hwnd,2)!=hwnd:return False
        root._deskpanel_web_owner=(hwnd,pid)
        root._deskpanel_owned_popups=weakref.WeakSet()
        return True
    except (OSError,AttributeError,ValueError):return False

def external_owner(widget,visible=True):
    try:
        root=widget._root()
        record=getattr(root,"_deskpanel_web_owner",None)
        if not isinstance(record,tuple) or len(record)!=2 or not all(type(v) is int for v in record):return None
        u=_user()
        if not u or not _belongs(u,*record) or visible and not u.IsWindowVisible(record[0]):return None
        return record
    except (OSError,AttributeError,ValueError,TypeError):return None

def hwnd_for(widget):
    try:
        u=_user()
        if not u:return None
        handle=widget.winfo_toplevel().winfo_id()
        return u.GetAncestor(handle,2) or handle
    except Exception:return None

def anchor_hwnd(owner):
    record=external_owner(owner)
    try:
        # Native modal on a real visible Tk popup stays with that popup.
        if record and not owner.winfo_toplevel().winfo_viewable():return record[0]
    except Exception:pass
    return hwnd_for(owner)

def _related(u,fg,owner):
    for _ in range(16):
        if not fg:return False
        if fg==owner:return True
        fg=u.GetWindow(fg,4)  # GW_OWNER
    return False

def present_popup(win,parent):
    record=external_owner(parent)
    if not record:return False
    try:
        root=parent._root();u=_user();hwnd=hwnd_for(win)
        if not hwnd or not u.IsWindow(hwnd):return False
        web=record[0]
        parent_hwnd=anchor_hwnd(parent)
        owner=parent_hwnd if parent_hwnd and parent_hwnd!=hwnd else web
        if owner!=web and not u.IsWindowVisible(owner):owner=web
        if u.GetWindow(hwnd,4)!=owner:
            u.set_owner(hwnd,-8,owner)  # GWLP_HWNDPARENT for a top-level = owner
            if u.GetWindow(hwnd,4)!=owner:return False
        getattr(root,"_deskpanel_owned_popups").add(win)
        fg=u.GetForegroundWindow()
        # Owned dialogs stay above the modern main window. Activate only
        # while Studio owns foreground, never make anything globally topmost.
        active=not fg or _related(u,fg,web) or fg==owner or fg==hwnd
        u.SetWindowPos(hwnd,None,0,0,0,0,0x0001|0x0002|0x0040|(0 if active else 0x0010))
        if active:
            u.SetForegroundWindow(hwnd)
            # Tk can otherwise keep its logical focus in the withdrawn root.
            try:
                focus=win.focus_get()
                if focus is None or focus.winfo_toplevel() is not win:win.focus_force()
            except Exception:pass
        return True
    except Exception:return False

def lock_modal(win):
    record=external_owner(win)
    if not record:return
    root=win._root()
    if getattr(win,"_deskpanel_modal_token",None):return
    u=_user();state=getattr(root,"_deskpanel_modal_state",None)
    if state is None:
        changed=bool(u.IsWindowEnabled(record[0]))
        if changed:u.EnableWindow(record[0],False)
        state={"record":record,"changed":changed,"windows":set()}
        root._deskpanel_modal_state=state
    if state["record"]!=record:return
    state["windows"].add(win)
    win._deskpanel_modal_token=state

def unlock_modal(win):
    state=getattr(win,"_deskpanel_modal_token",None)
    if not state:return
    win._deskpanel_modal_token=None
    state["windows"].discard(win)
    if state["windows"]:return
    root=win._root()
    if getattr(root,"_deskpanel_modal_state",None) is state:root._deskpanel_modal_state=None
    try:
        u=_user();hwnd,pid=state["record"]
        if state["changed"] and _belongs(u,hwnd,pid):
            u.EnableWindow(hwnd,True)
            fg=u.GetForegroundWindow()
            if not fg or fg==hwnd_for(win) or _related(u,fg,hwnd):
                parent=hwnd_for(win.master)
                u.SetForegroundWindow(parent if parent and u.IsWindowVisible(parent) else hwnd)
    except Exception:pass

def file_dialog_active(root):
    return bool(getattr(root,"_deskpanel_file_dialog_depth",0))

def dismiss_popups(root):
    # Closing to tray dismisses only this renderer's native popups. A common
    # OS dialog is synchronous: its live owner must outlive the API call.
    for win in list(getattr(root,"_deskpanel_owned_popups",[])):
        if getattr(win,"_deskpanel_file_dialog_active",False):continue
        try:
            if win.winfo_exists():win.destroy()
        except Exception:pass
    if file_dialog_active(root):return
    state=getattr(root,"_deskpanel_modal_state",None)
    if state and state["changed"]:
        try:
            u=_user();hwnd,pid=state["record"]
            if _belongs(u,hwnd,pid):u.EnableWindow(hwnd,True)
        except Exception:pass
    root._deskpanel_modal_state=None

def clear_owner(root):
    dismiss_popups(root)
    root._deskpanel_web_owner=None

@contextmanager
def file_dialog_parent(root):
    """Native Tk file picker gets a real visible owned parent in WebView mode."""
    if not external_owner(root):
        yield root;return
    import tkinter as tk
    from deskpanel.studio.dialog import popup,center_dialog,BG,PANEL,EDGE,TEXT,MUTED,ACCENT,FONT
    helper=None
    root._deskpanel_file_dialog_depth=getattr(root,"_deskpanel_file_dialog_depth",0)+1
    try:
        helper=popup(root)
        helper._deskpanel_file_dialog_active=True
        helper.title("DeskPanel · 파일 선택")
        # The owner must remain alive until the synchronous OS picker returns.
        # Cancel the actual chooser, not its backing owner (even during launch).
        helper._close.pack_forget()
        helper.protocol("WM_DELETE_WINDOW",lambda:None)
        helper.bind("<Escape>",lambda _:"break")
        card=tk.Frame(helper.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        card.pack(fill="both",expand=True,padx=16,pady=16)
        tk.Label(card,text="파일 선택 중",bg=PANEL,fg=ACCENT,font=(FONT,11,"bold"),anchor="w").pack(fill="x",padx=14,pady=(12,4))
        tk.Label(card,text="파일 선택 창에서 지정하거나 취소해 주세요.",bg=PANEL,fg=TEXT,font=(FONT,10),anchor="w").pack(fill="x",padx=14,pady=(0,5))
        tk.Label(card,text="Windows 파일 선택 창에서만 파일을 지정합니다.",bg=PANEL,fg=MUTED,font=(FONT,9),anchor="w").pack(fill="x",padx=14,pady=(0,12))
        center_dialog(helper,root);helper.grab_set()
        yield helper
    finally:
        try:
            if helper is not None and helper.winfo_exists():helper.destroy()
        except tk.TclError:pass
        root._deskpanel_file_dialog_depth=max(0,root._deskpanel_file_dialog_depth-1)
