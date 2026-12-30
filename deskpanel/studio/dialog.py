"""DeskPanel-owned popups open in the work area of the owner's display."""
import os
import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageDraw, ImageTk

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
            from deskpanel.studio.dialog_owner import anchor_hwnd
            hwnd=anchor_hwnd(owner) or owner.winfo_toplevel().winfo_id()
            monitor=u.MonitorFromWindow(hwnd,2)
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
        from deskpanel.studio.dialog_owner import present_popup
        present_popup(win,owner)

# Nine-slice images keep the 8px corners intact when geometry expands.
def _rounded_image(root, fill, edge, radius=8):
    scale=3; size=2*radius+5
    image=Image.new("RGBA",(size*scale,size*scale))
    draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((0,0,size*scale-1,size*scale-1),radius=radius*scale,fill=fill,outline=edge,width=scale)
    return ImageTk.PhotoImage(image.resize((size,size),Image.Resampling.LANCZOS),master=root)

def _round_element(root, st, name, palette):
    images=[_rounded_image(root,*colors) for colors in palette]
    root._deskpanel_images.extend(images)
    st.element_create(name,"image",images[0],("disabled",images[1]),("pressed",images[2]),("active",images[3]),("focus",images[4]),border=9,padding=0,sticky="nsew")

def _rounded_button_style(root, fill, fg, edge, font, padding):
    key=(fill,fg,edge,tuple(font),tuple(padding))
    cache=root._deskpanel_button_styles
    if key in cache:return cache[key]
    name="DeskPanel%d.TButton"%len(cache);element=name+".surface"
    st=ttk.Style(root)
    primary=fill==ACCENT
    _round_element(root,st,element,[(fill,edge),(PANEL,EDGE),("#70c4ae" if primary else "#31564e",edge),("#a6efdd" if primary else "#29484b",edge),(fill,ACCENT)])
    st.layout(name,[(element,{"sticky":"nsew","children":[("Button.padding",{"sticky":"nsew","children":[("Button.label",{"sticky":"nsew"})]})]})])
    st.configure(name,foreground=fg,font=font,padding=padding)
    st.map(name,foreground=[("disabled","#72878c"),("!disabled",fg)])
    cache[key]=name
    return name

def _checkbox_marker(state, pixels):
    """Theme-independent outline, solid tick, mixed mark and muted disabled states."""
    checked, disabled = state
    icon = Image.new("RGBA", (88, 72))  # extra transparent space before the label
    pen = ImageDraw.Draw(icon)
    fill = ("#648a81" if disabled else ACCENT) if checked else BG
    edge = "#648a81" if disabled else ACCENT if checked else MUTED
    pen.rounded_rectangle((4, 4, 67, 67), radius=12, outline=edge, fill=fill, width=7)
    if checked == "mixed":
        pen.line([(17, 36), (54, 36)], fill=BG, width=9)
    elif checked:
        pen.line([(16, 36), (30, 49), (56, 21)], fill=BG, width=9, joint="curve")
    return icon.resize((round(pixels * 22 / 18), pixels), Image.Resampling.LANCZOS)


def _install_checkbox_style(root, st):
    pixels = max(16, round(root.winfo_fpixels("14p")))
    states = [(False, False), (True, True), ("mixed", True), (False, True),
              (True, False), ("mixed", False)]
    images = [ImageTk.PhotoImage(_checkbox_marker(state, pixels), master=root)
              for state in states]
    root._deskpanel_images.extend(images)
    indicator = "DeskPanel.Checkbutton.indicator"
    st.element_create(indicator, "image", images[0],
                      ("disabled", "alternate", images[2]),
                      ("disabled", "selected", images[1]),
                      ("disabled", images[3]),
                      ("alternate", images[5]),
                      ("selected", images[4]), sticky="")
    # Keep native TCheckbutton class bindings and variable semantics. The
    # keyboard focus rectangle surrounds both the custom marker and its label.
    st.layout("TCheckbutton", [
        ("Checkbutton.padding", {"sticky":"nsew", "children":[
            ("Checkbutton.focus", {"sticky":"nsew", "children":[
                (indicator, {"side":"left", "sticky":""}),
                ("Checkbutton.label", {"side":"left", "sticky":"w"})]})]})])
    for name, background in (("TCheckbutton", BG), ("Panel.TCheckbutton", PANEL)):
        st.configure(name, background=background, foreground=TEXT, padding=(4, 3),
                     focuscolor=ACCENT, focusthickness=2)
        st.map(name, background=[("active", background)],
               foreground=[("disabled", MUTED), ("selected", TEXT), ("!selected", MUTED)])



def _install_radio_style(root,st):
    # Distinct full-color dot, outline, disabled and keyboard focus states.
    pixels=max(16,round(root.winfo_fpixels("14p")))
    images=[]
    for selected,disabled in ((False,False),(True,False),(False,True),(True,True)):
        im=Image.new("RGBA",(88,72));draw=ImageDraw.Draw(im)
        edge="#648a81" if disabled else ACCENT if selected else MUTED
        draw.ellipse((4,4,67,67),fill=BG,outline=edge,width=7)
        if selected:draw.ellipse((19,19,52,52),fill=edge)
        images.append(ImageTk.PhotoImage(im.resize((round(pixels*22/18),pixels),Image.Resampling.LANCZOS),master=root))
    root._deskpanel_images.extend(images)
    indicator="DeskPanel.Radio.indicator"
    st.element_create(indicator,"image",images[0],("disabled","selected",images[3]),("disabled",images[2]),("selected",images[1]),sticky="")
    st.layout("TRadiobutton",[("Radiobutton.padding",{"sticky":"nsew","children":[("Radiobutton.focus",{"sticky":"nsew","children":[(indicator,{"side":"left","sticky":""}),("Radiobutton.label",{"side":"left","sticky":"w"})]})]})])
    for name,background in (("TRadiobutton",BG),("Panel.TRadiobutton",PANEL)):
        st.configure(name,background=background,foreground=TEXT,padding=(4,3),focuscolor=ACCENT,focusthickness=2)
        st.map(name,background=[("active",background)],foreground=[("disabled",MUTED),("selected",TEXT),("!selected",MUTED)])

def _install_rounded_styles(root,st):
    root._deskpanel_images=[];root._deskpanel_button_styles={}
    for name,fill,fg,edge,font in (("TButton",FIELD,TEXT,EDGE,(FONT,10)),("Accent.TButton",ACCENT,BG,ACCENT,(FONT,10,"bold"))):
        custom=_rounded_button_style(root,fill,fg,edge,font,(9,5))
        st.layout(name,st.layout(custom))
    _round_element(root,st,"DeskPanel.combo.surface",[(FIELD,EDGE),(PANEL,EDGE),("#29484b",ACCENT),("#29484b","#59767c"),(FIELD,ACCENT)])
    # Both the field and chevron are drawn, not borrowed from a system theme.
    image=Image.new("RGBA",(18*3,18*3))
    ImageDraw.Draw(image).line([(5*3,7*3),(9*3,11*3),(13*3,7*3)],fill=MUTED,width=4,joint="curve")
    arrow=ImageTk.PhotoImage(image.resize((18,18),Image.Resampling.LANCZOS),master=root)
    root._deskpanel_images.append(arrow)
    st.element_create("DeskPanel.combo.arrow","image",arrow,sticky="")
    st.layout("TCombobox",[("DeskPanel.combo.surface",{"sticky":"nsew","children":[("DeskPanel.combo.arrow",{"side":"right","sticky":"e"}),("Combobox.padding",{"sticky":"nsew","children":[("Combobox.textarea",{"sticky":"nsew"})]})]})])
    st.configure("TCombobox",padding=(8,5))

class RoundedButton(ttk.Button):
    """Compatibility adapter for the existing action buttons and tab state."""
    def __init__(self,parent,text,command,primary=False,**kwargs):
        root=parent._root();configure_theme(parent)
        self._visual={"bg":ACCENT if primary else FIELD,"fg":BG if primary else TEXT,
                      "highlightbackground":ACCENT if primary else EDGE,
                      "font":(FONT,10,"bold" if primary else "normal"),"padx":10,"pady":6}
        for key in list(kwargs):
            if key in self._visual:self._visual[key]=kwargs.pop(key)
        for key in ("highlightthickness","activebackground","activeforeground","disabledforeground","relief","borderwidth","highlightcolor"):
            kwargs.pop(key,None)
        kwargs.setdefault("cursor","hand2")
        super().__init__(parent,text=text,command=command,style=self._style(root),**kwargs)

    def _style(self,root):
        v=self._visual
        return _rounded_button_style(root,v["bg"],v["fg"],v["highlightbackground"],v["font"],(v["padx"],v["pady"]))

    def configure(self,cnf=None,**kwargs):
        if cnf is not None and not isinstance(cnf,dict):return super().configure(cnf,**kwargs)
        if cnf:kwargs={**cnf,**kwargs}
        if not kwargs:return super().configure()
        changed=False
        for key in list(kwargs):
            if key in self._visual:
                value=kwargs.pop(key)
                if self._visual[key]!=value:
                    self._visual[key]=value;changed=True
            elif key=="highlightthickness":kwargs.pop(key)
        if changed:
            style=self._style(self._root())
            if str(self.cget("style"))!=style:kwargs["style"]=style
        if "state" in kwargs and str(self.cget("state"))==str(kwargs["state"]):
            kwargs.pop("state")
        # Reconfiguring even an unchanged ttk style invalidates widget geometry
        # and can cause redraw/flicker on Windows.
        if kwargs:return super().configure(**kwargs)
    config=configure

class RoundedCombobox(ttk.Combobox):
    """Readonly field with an app-owned dropdown, no OS/system menu."""
    def __init__(self,parent,**kwargs):
        configure_theme(parent)
        super().__init__(parent,**kwargs)
        self._dropdown=None
        for event in ("<Button-1>","<Alt-Down>","<space>","<Return>","<Down>","<Up>"):
            self.bind(event,self._open)
        self.bind("<Destroy>",self._destroy_menu,add="+")

    def _destroy_menu(self,event=None):
        if self._dropdown is not None:
            self._dropdown.destroy();self._dropdown=None

    def _open(self,event=None):
        if self.instate(("disabled",)):return "break"
        if self._dropdown is not None:
            self._dropdown.destroy();self._dropdown=None;return "break"
        values=self.cget("values")
        if not values:return "break"
        self.focus_set()
        owner=self.winfo_toplevel();previous=self.grab_current()
        menu=tk.Toplevel(owner);self._dropdown=menu
        menu.withdraw();menu.overrideredirect(True);menu.transient(owner)
        menu.configure(bg=EDGE)
        content=tk.Frame(menu,bg=PANEL,padx=4,pady=4);content.pack(fill="both",expand=True,padx=1,pady=1)
        listing=tk.Listbox(content,bg=PANEL,fg=TEXT,selectbackground="#31564e",selectforeground=ACCENT,
                           font=(FONT,10),highlightthickness=0,borderwidth=0,activestyle="none",exportselection=False,height=min(8,len(values)))
        listing.pack(side="left",fill="both",expand=True)
        if len(values)>8:
            scroll=ttk.Scrollbar(content,orient="vertical",command=listing.yview);scroll.pack(side="right",fill="y");listing.configure(yscrollcommand=scroll.set)
        for value in values:listing.insert("end",value)
        current=max(0,self.current());listing.selection_set(current);listing.activate(current);listing.see(current)
        menu.update_idletasks()
        left,top,right,bottom=work_area(self)
        w=min(max(self.winfo_width(),menu.winfo_reqwidth()),right-left)
        h=min(menu.winfo_reqheight(),bottom-top)
        x=max(left,min(self.winfo_rootx(),right-w));below=self.winfo_rooty()+self.winfo_height()+3
        y=below if below+h<=bottom else max(top,self.winfo_rooty()-h-3)
        menu.geometry(f"{w}x{h}+{x}+{y}")
        def close():
            if self._dropdown is not menu:return
            self._dropdown=None
            try:menu.grab_release();menu.destroy()
            except tk.TclError:pass
            if self.winfo_exists():
                if previous is not None and previous.winfo_exists():previous.grab_set()
                self.focus_set()
        def choose(index):
            if 0<=index<len(values):
                self.current(index);close();self.event_generate("<<ComboboxSelected>>",when="tail")
            return "break"
        def clicked(e):
            idx=listing.nearest(e.y)
            if listing.bbox(idx) and e.y<listing.bbox(idx)[1]+listing.bbox(idx)[3]:return choose(idx)
            return "break"
        def outside(e):
            if not (menu.winfo_rootx()<=e.x_root<menu.winfo_rootx()+menu.winfo_width() and menu.winfo_rooty()<=e.y_root<menu.winfo_rooty()+menu.winfo_height()):close();return "break"
        listing.bind("<ButtonRelease-1>",clicked)
        listing.bind("<Return>",lambda _:choose(listing.curselection()[0]) if listing.curselection() else "break")
        listing.bind("<space>",lambda _:choose(listing.curselection()[0]) if listing.curselection() else "break")
        menu.bind("<Escape>",lambda _:(close(),"break")[1]);menu.bind("<ButtonPress-1>",outside)
        menu.bind("<FocusOut>",lambda _:menu.after_idle(lambda:close() if self._dropdown is menu and menu.focus_displayof() is None else None))
        menu.deiconify();menu.lift();menu.update_idletasks();menu.grab_set();listing.focus_force()
        return "break"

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
    st.configure("TRadiobutton",background=BG,foreground=TEXT,indicatorbackground=FIELD)
    st.map("TRadiobutton",background=[("active",BG)],foreground=[("active",TEXT)])
    st.configure("TScrollbar",background=FIELD,arrowcolor=MUTED,gripcount=0)
    _install_rounded_styles(root,st)
    _install_checkbox_style(root,st)
    _install_radio_style(root,st)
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

class PopupWindow(tk.Toplevel):
    """App-owned title bar and content area; native file choosers are untouched."""
    def __init__(self,parent):
        super().__init__(parent,bg=EDGE)
        self.withdraw()
        self.overrideredirect(True)
        self._caption=tk.StringVar(self)
        self._header=tk.Frame(self,bg=PANEL)
        self._header.pack(fill="x",side="top",padx=1,pady=(1,0))
        title=tk.Label(self._header,textvariable=self._caption,bg=PANEL,fg=TEXT,font=(FONT,13,"bold"),anchor="w")
        title.pack(side="left",fill="x",expand=True,padx=12,pady=8)
        self._close=RoundedButton(self._header,"×",self._request_close,padx=6,pady=2)
        self._close.pack(side="right",padx=7,pady=5)
        tk.Frame(self,bg=EDGE,height=1).pack(fill="x",padx=1)
        gripbar=tk.Frame(self,bg=BG,height=8);gripbar.pack(fill="x",side="bottom",padx=1,pady=(0,1))
        grip=tk.Label(gripbar,text="◢",bg=BG,fg=MUTED,font=(FONT,7),cursor="bottom_right_corner")
        grip.pack(side="right")
        self.body=tk.Frame(self,bg=BG)
        self.body.pack(fill="both",expand=True,padx=1)
        for target in (self._header,title):
            target.bind("<ButtonPress-1>",self._begin_move)
            target.bind("<B1-Motion>",self._move)
        grip.bind("<ButtonPress-1>",self._begin_resize)
        grip.bind("<B1-Motion>",self._resize)
        self.bind("<Escape>",lambda _:(self._request_close(),"break")[1])
        self.bind("<Destroy>",self._release_web_owner,add="+")
        # No taskbar entry; owned by the current DeskPanel window.
        self.deiconify()

    def grab_set(self):
        super().grab_set()
        from deskpanel.studio.dialog_owner import lock_modal
        lock_modal(self)

    def grab_release(self):
        try:return super().grab_release()
        finally:
            from deskpanel.studio.dialog_owner import unlock_modal
            unlock_modal(self)

    def _release_web_owner(self,event):
        if event.widget is self:
            from deskpanel.studio.dialog_owner import unlock_modal
            unlock_modal(self)

    def title(self,string=None):
        if string is None:return super().title()
        if hasattr(self,"_caption"):self._caption.set(string)
        return super().title(string)
    wm_title=title

    def _request_close(self):
        handler=self.protocol("WM_DELETE_WINDOW")
        if handler:self.tk.call(handler)
        else:self.destroy()

    def _begin_move(self,event):
        self._move_origin=(event.x_root-self.winfo_rootx(),event.y_root-self.winfo_rooty())
    def _move(self,event):
        x,y=event.x_root-self._move_origin[0],event.y_root-self._move_origin[1]
        # SetWindowPos preserves negative monitor coordinates on Windows.
        if os.name=="nt":
            try:
                import ctypes
                from ctypes import wintypes
                u=ctypes.windll.user32
                u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT];u.GetAncestor.restype=wintypes.HWND
                u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
                hwnd=u.GetAncestor(self.winfo_id(),2) or self.winfo_id()
                if u.SetWindowPos(hwnd,None,x,y,0,0,0x0001|0x0004|0x0010):return
            except (OSError,AttributeError,tk.TclError):pass
        self.geometry(f"+{max(0,x)}+{max(0,y)}")
    def _begin_resize(self,event):
        self._resize_origin=(event.x_root,event.y_root,self.winfo_width(),self.winfo_height())
    def _resize(self,event):
        x,y,w,h=self._resize_origin;allow_w,allow_h=self.resizable()
        mw,mh=self.minsize()
        l,t,r,b=work_area(self)
        w=max(mw,min(r-self.winfo_rootx(),w+event.x_root-x)) if allow_w else w
        h=max(mh,min(b-self.winfo_rooty(),h+event.y_root-y)) if allow_h else h
        self.geometry(f"{w}x{h}")

def popup(parent):
    """Create a dark, frameless custom popup and center after construction."""
    configure_theme(parent)
    win=PopupWindow(parent)
    def place():
        if win.winfo_exists():
            try:_themed_children(win);center_dialog(win,parent);win.lift()
            except tk.TclError:pass
    win.after_idle(place)
    return win

def action_button(parent,text,command,primary=False,**kwargs):
    # Icon catalog tiles are image/text cards rather than normal controls.
    if "wraplength" in kwargs:
        opts=dict(text=text,command=command,bg=ACCENT if primary else FIELD,fg=BG if primary else TEXT,
                  activebackground="#a6efdd" if primary else "#29484b",relief="flat",borderwidth=0,
                  highlightthickness=1,highlightbackground=EDGE,padx=10,pady=6,cursor="hand2",font=(FONT,10))
        opts.update(kwargs);return tk.Button(parent,**opts)
    return RoundedButton(parent,text,command,primary,**kwargs)

def _modal(title,message,parent,*,question=False,entry=False,initialvalue="",kind="info",
           heading="",details=(),affirmative="확인",negative="취소",tone=None):
    """Uniform Studio message card; presentation never changes the result."""
    if parent is None:parent=tk._default_root
    if parent is None:
        from tkinter import messagebox as native
        return native.askyesno(title,message) if question else native.showinfo(title,message)
    owner=parent.winfo_toplevel();previous=owner.grab_current()
    win=popup(owner);win.title(title);win.resizable(False,False)
    if owner.winfo_viewable():win.transient(owner)
    result=[None if entry else False if question else "ok"]
    tone=tone if tone in ("info","success","warning","error","danger") else kind
    palette={"info":(ACCENT,"#203c38","안내"),"success":(ACCENT,"#203c38","완료"),
             "warning":("#f0c48b","#3b3025","확인 필요"),"error":("#ff9b94","#3d292b","오류"),
             "danger":("#ff9b94","#3d292b","주의")}
    color,tint,badge=palette.get(tone,palette["info"])
    if entry:badge="입력";color=ACCENT;tint="#203c38"
    l,t,r,b=work_area(owner);wrap=max(220,min(435,r-l-88))
    panel=tk.Frame(win.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    panel.pack(fill="both",expand=True,padx=17,pady=(16,8))
    bar=tk.Frame(panel,bg=PANEL);bar.pack(fill="x",padx=13,pady=(12,7))
    tk.Label(bar,text=badge,bg=tint,fg=color,font=(FONT,9,"bold"),padx=8,pady=4).pack(side="left")
    if heading:
        tk.Label(bar,text=str(heading),bg=PANEL,fg=TEXT,font=(FONT,11,"bold"),wraplength=wrap-92,justify="left",anchor="w").pack(side="left",fill="x",expand=True,padx=(9,0))
    if len(str(message))>430:
        content=scrolledtext.ScrolledText(panel,width=max(28,min(55,wrap//7)),height=8,wrap="word",font=(FONT,10),bg=FIELD,fg=TEXT)
        content.pack(fill="both",expand=True,padx=13,pady=(0,10));content.insert("1.0",str(message));content.configure(state="disabled")
    else:
        tk.Label(panel,text=str(message),wraplength=wrap,justify="left",anchor="w",bg=PANEL,fg=TEXT,font=(FONT,10)).pack(fill="x",padx=13,pady=(0,10))
    for caption,description in details:
        detail=tk.Frame(panel,bg=FIELD);detail.pack(fill="x",padx=13,pady=(0,5))
        tk.Label(detail,text=str(caption),bg=FIELD,fg=MUTED,font=(FONT,9),anchor="w").pack(fill="x",padx=9,pady=(5,0))
        tk.Label(detail,text=str(description),bg=FIELD,fg=TEXT,font=(FONT,10),wraplength=wrap-18,justify="left",anchor="w").pack(fill="x",padx=9,pady=(0,5))
    value=tk.StringVar(value=initialvalue)
    field=None
    if entry:
        field=ttk.Entry(panel,textvariable=value,width=max(28,min(48,wrap//8)))
        field.pack(fill="x",padx=13,pady=(0,13),ipady=4);field.selection_range(0,"end")
    def close(accepted=False):
        if accepted:result[0]=value.get() if entry else True if question else "ok"
        win.destroy()
    row=tk.Frame(win.body,bg=BG);row.pack(fill="x",padx=17,pady=(5,16))
    # Keep explicit Cancel as initial focus on every confirmation; no Enter
    # shortcut can accept a danger/approval confirmation without user choice.
    yes=action_button(row,affirmative,lambda:close(True),True,
                      **({"bg":"#733b3a","fg":"#ffe9e6","highlightbackground":"#c56e67"} if question and tone=="danger" else {}))
    yes.pack(side="right")
    no=None
    if question or entry:
        no=action_button(row,negative,lambda:close(False));no.pack(side="right",padx=(0,7))
    win.protocol("WM_DELETE_WINDOW",close);win.bind("<Escape>",lambda _:(close(False),"break")[1])
    if entry or not question:win.bind("<Return>",lambda _:(close(True),"break")[1])
    win.update_idletasks();center_dialog(win,owner);win.grab_set()
    (field or no or yes).focus_set()
    owner.wait_window(win)
    if previous is not None and previous.winfo_exists():previous.grab_set()
    return result[0]

def _presentation(kwargs):
    return {k:kwargs[k] for k in ("heading","details","affirmative","negative","tone") if k in kwargs}

def askstring(title,prompt,**kwargs):
    return _modal(title,prompt,kwargs.get("parent"),entry=True,initialvalue=kwargs.get("initialvalue",""),**_presentation(kwargs))

class DialogMessages:
    def askyesno(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),question=True,kind="warning",**_presentation(kwargs))
    def showinfo(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),**_presentation(kwargs))
    def showwarning(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),kind="warning",**_presentation(kwargs))
    def showerror(self,title,message,**kwargs):
        return _modal(title,message,kwargs.get("parent"),kind="error",**_presentation(kwargs))
messagebox=DialogMessages()
