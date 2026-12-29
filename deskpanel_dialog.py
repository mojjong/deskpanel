"""DeskPanel-owned popups open in the work area of the owner's display."""
import os
import tkinter as tk
from tkinter import ttk, scrolledtext

BG="#101c21"; PANEL="#17282e"; FIELD="#20343a"; EDGE="#38535c"; TEXT="#eaf6f4"; MUTED="#9eb7ba"; ACCENT="#92dec8"; FONT="Segoe UI"

def centered_bounds(area, width, height):
    left, top, right, bottom = area
    width=max(1,min(int(width),right-left))
    height=max(1,min(int(height),bottom-top))
    return (left+(right-left-width)//2,top+(bottom-top-height)//2,width,height)

def work_area(owner):
    """Return Windows monitor work area, excluding taskbar; portable fallback."""
    if os.name=="nt":
        try:
            import ctypes
            from ctypes import wintypes
            class MonitorInfo(ctypes.Structure):
                _fields_=[("cbSize",wintypes.DWORD),("rcMonitor",wintypes.RECT),("rcWork",wintypes.RECT),("dwFlags",wintypes.DWORD)]
            u=ctypes.windll.user32
            u.MonitorFromWindow.argtypes=[wintypes.HWND,wintypes.DWORD]
            u.MonitorFromWindow.restype=wintypes.HANDLE
            u.GetMonitorInfoW.argtypes=[wintypes.HANDLE,ctypes.POINTER(MonitorInfo)]
            u.GetMonitorInfoW.restype=wintypes.BOOL
            u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT]
            u.GetAncestor.restype=wintypes.HWND
            hwnd=owner.winfo_toplevel().winfo_id()
            monitor=u.MonitorFromWindow(u.GetAncestor(hwnd,2) or hwnd,2)
            mi=MonitorInfo();mi.cbSize=ctypes.sizeof(mi)
            if monitor and u.GetMonitorInfoW(monitor,ctypes.byref(mi)):
                r=mi.rcWork
                return r.left,r.top,r.right,r.bottom
        except (OSError,AttributeError,tk.TclError):pass
    return 0,0,owner.winfo_screenwidth(),owner.winfo_screenheight()

def center_dialog(win, owner):
    """Center once, without overriding future movement/resizing by the user."""
    if not win.winfo_exists():return
    win.update_idletasks()
    w=max(win.winfo_width(),win.winfo_reqwidth()) if win.winfo_width()<=1 else win.winfo_width()
    h=max(win.winfo_height(),win.winfo_reqheight()) if win.winfo_height()<=1 else win.winfo_height()
    x,y,w,h=centered_bounds(work_area(owner),w,h)
    try:win.geometry(f"{w}x{h}+{x}+{y}")
    except tk.TclError:win.geometry(f"{w}x{h}")
    if os.name=="nt":
        # The native frame includes title bar; honor negative-coordinate monitors.
        try:
            import ctypes
            from ctypes import wintypes
            u=ctypes.windll.user32
            u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT];u.GetAncestor.restype=wintypes.HWND
            u.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)];u.GetWindowRect.restype=wintypes.BOOL
            u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT];u.SetWindowPos.restype=wintypes.BOOL
            win.update_idletasks()
            hwnd=u.GetAncestor(win.winfo_id(),2) or win.winfo_id()
            r=wintypes.RECT()
            if u.GetWindowRect(hwnd,ctypes.byref(r)):
                x,y,_,_=centered_bounds(work_area(owner),r.right-r.left,r.bottom-r.top)
                u.SetWindowPos(hwnd,None,x,y,0,0,0x0001|0x0004|0x0010)
        except (OSError,AttributeError,tk.TclError):pass

def configure_theme(parent):
    root=parent._root()
    if getattr(root,"_deskpanel_theme_ready",False):return
    root._deskpanel_theme_ready=True
    # A closed combobox must never change selection on a wheel gesture.
    # Inspector child bindings consume the wheel first; the open listbox has
    # its own normal scrolling and keyboard navigation.
    for sequence in ("<MouseWheel>","<Button-4>","<Button-5>"):
        root.bind_class("TCombobox",sequence,lambda _:"break")
    st=ttk.Style(root)
    if "clam" in st.theme_names():st.theme_use("clam")
    st.configure(".",background=BG,foreground=TEXT,font=(FONT,10),bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,troughcolor=BG)
    st.configure("TLabel",background=BG,foreground=TEXT)
    st.configure("TFrame",background=BG)
    st.configure("TButton",background=FIELD,foreground=TEXT,padding=(8,4),borderwidth=1,relief="flat",bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,focuscolor=ACCENT)
    st.map("TButton",background=[("disabled",PANEL),("pressed","#31564e"),("active","#29484b")],foreground=[("disabled","#72878c")],bordercolor=[("focus",ACCENT),("active","#59767c")])
    st.configure("Accent.TButton",background=ACCENT,foreground=BG,font=(FONT,10,"bold"),bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT)
    st.map("Accent.TButton",background=[("disabled",PANEL),("pressed","#70c4ae"),("active","#a6efdd")],foreground=[("disabled","#72878c"),("!disabled",BG)])
    st.configure("TEntry",fieldbackground=FIELD,foreground=TEXT,insertcolor=TEXT,selectbackground="#31564e",selectforeground=TEXT,padding=3)
    st.configure("TCombobox",fieldbackground=FIELD,background=FIELD,foreground=TEXT,arrowcolor=MUTED,selectbackground="#31564e",selectforeground=TEXT,padding=(7,4),bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,arrowsize=13,relief="flat")
    st.map("TCombobox",fieldbackground=[("readonly",FIELD),("disabled",PANEL)],foreground=[("readonly",TEXT),("disabled","#72878c")],selectbackground=[("readonly",FIELD)],selectforeground=[("readonly",TEXT)],bordercolor=[("focus",ACCENT),("active","#59767c")],background=[("disabled",PANEL),("active","#29484b")],arrowcolor=[("disabled","#72878c"),("active",ACCENT)])
    st.configure("TCheckbutton",background=BG,foreground=TEXT,indicatorbackground=FIELD)
    st.configure("TRadiobutton",background=BG,foreground=TEXT,indicatorbackground=FIELD)
    st.map("TCheckbutton",background=[("active",BG)],foreground=[("active",TEXT)])
    st.map("TRadiobutton",background=[("active",BG)],foreground=[("active",TEXT)])
    st.configure("TScrollbar",background=FIELD,arrowcolor=MUTED,gripcount=0)
    for key,value in (("background",FIELD),("foreground",TEXT),("selectBackground","#31564e"),("selectForeground",TEXT),("font",(FONT,10))):
        root.option_add("*TCombobox*Listbox."+key,value)

def _themed_children(parent):
    """Theme legacy Tk content while keeping purpose-designed cards/QR content."""
    for child in parent.winfo_children():
        if isinstance(child,tk.Toplevel):continue
        if isinstance(child,(tk.Listbox,tk.Text)):
            child.configure(bg=FIELD,fg=TEXT,selectbackground="#31564e",selectforeground=TEXT,highlightbackground=EDGE,highlightcolor=ACCENT,highlightthickness=1,borderwidth=0)
            if isinstance(child,tk.Text):child.configure(insertbackground=TEXT)
        elif isinstance(child,tk.Frame) and child.cget("background") in ("SystemButtonFace","#d9d9d9","SystemWindow"):
            child.configure(bg=BG)
        _themed_children(child)

def popup(parent):
    """Create a dark custom toplevel and center after construction."""
    configure_theme(parent)
    win=tk.Toplevel(parent);win.configure(bg=BG)
    def place():
        if win.winfo_exists():
            try:_themed_children(win);center_dialog(win,parent)
            except tk.TclError:pass
    win.after_idle(place)
    return win

def action_button(parent,text,command,primary=False,**kwargs):
    opts=dict(text=text,command=command,bg=ACCENT if primary else FIELD,fg=BG if primary else TEXT,
              activebackground="#a6efdd" if primary else "#29484b",activeforeground=BG if primary else TEXT,
              disabledforeground="#70868a",relief="flat",borderwidth=0,highlightthickness=1,
              highlightbackground=ACCENT if primary else EDGE,highlightcolor=ACCENT,padx=10,pady=6,cursor="hand2",font=(FONT,10,"bold" if primary else "normal"))
    opts.update(kwargs)
    return tk.Button(parent,**opts)

def _modal(title,message,parent,*,question=False,entry=False,initialvalue="",kind="info"):
    if parent is None:parent=tk._default_root
    if parent is None:
        from tkinter import messagebox as native
        return native.askyesno(title,message) if question else native.showinfo(title,message)
    owner=parent.winfo_toplevel();previous=owner.grab_current()
    win=popup(owner);win.title(title);win.resizable(False,False)
    if owner.winfo_viewable():win.transient(owner)
    result=[None if entry else False if question else "ok"]
    tk.Label(win,text=title,font=(FONT,14,"bold"),fg=ACCENT if kind=="info" else "#f2b966",bg=BG,anchor="w").pack(fill="x",padx=18,pady=(16,10))
    if len(str(message))>430:
        content=scrolledtext.ScrolledText(win,width=55,height=8,wrap="word",font=(FONT,10))
        content.pack(fill="both",expand=True,padx=18,pady=(0,10));content.insert("1.0",str(message));content.configure(state="disabled")
    else:
        tk.Label(win,text=str(message),wraplength=440,justify="left",anchor="w",bg=BG,fg=TEXT,font=(FONT,10)).pack(fill="x",padx=18,pady=(0,12))
    value=tk.StringVar(value=initialvalue)
    field=None
    if entry:
        field=ttk.Entry(win,textvariable=value,width=48);field.pack(fill="x",padx=18,pady=(0,10));field.selection_range(0,"end")
    def close(accepted=False):
        if accepted:result[0]=value.get() if entry else True if question else "ok"
        win.destroy()
    row=tk.Frame(win,bg=BG);row.pack(fill="x",padx=18,pady=(3,16))
    row.columnconfigure(0,weight=1,uniform="actions")
    yes=action_button(row,"확인",lambda:close(True),True);yes.grid(row=0,column=0,sticky="ew",padx=(0,3) if question or entry else 0)
    no=None
    if question or entry:
        row.columnconfigure(1,weight=1,uniform="actions")
        no=action_button(row,"취소",lambda:close(False));no.grid(row=0,column=1,sticky="ew",padx=(3,0))
    win.protocol("WM_DELETE_WINDOW",close);win.bind("<Escape>",lambda _:close(False))
    # No Enter shortcut on dangerous confirmations: default focus is Cancel.
    if entry:win.bind("<Return>",lambda _:close(True))
    elif not question:win.bind("<Return>",lambda _:close(True))
    win.update_idletasks();center_dialog(win,owner);win.grab_set()
    (field or no or yes).focus_set()
    owner.wait_window(win)
    if previous is not None and previous.winfo_exists():previous.grab_set()
    return result[0]

def askstring(title,prompt,**kwargs):
    return _modal(title,prompt,kwargs.get("parent"),entry=True,initialvalue=kwargs.get("initialvalue",""))

class DialogMessages:
    def askyesno(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),question=True,kind="warning")
    def showinfo(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"))
    def showwarning(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),kind="warning")
    def showerror(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),kind="error")
messagebox=DialogMessages()
