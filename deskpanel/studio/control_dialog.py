"""Native PC permission and action registry UI; no remote execution route."""
import queue
import threading
import tkinter as tk
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tkinter import ttk, filedialog
from deskpanel.studio.dialog import BG,PANEL,FIELD,EDGE,TEXT,MUTED,ACCENT,FONT,popup,center_dialog,work_area,askstring,messagebox
from deskpanel.studio.editor import display_names, choose_program, capture_shortcut, choose_website, installed_apps

ACTION_NAMES={"app":"프로그램","keys":"단축키","website":"웹사이트","file":"파일","folder":"폴더","app_close":"프로그램 닫기"}


def label(parent,text="",size=10,color=TEXT,bg=PANEL,bold=False,**opts):
    return tk.Label(parent,text=text,bg=bg,fg=color,font=(FONT,size,"bold" if bold else "normal"),anchor="w",**opts)


def changed(widget, **opts):
    diff={k:v for k,v in opts.items() if str(widget.cget(k))!=str(v)}
    if diff:widget.configure(**diff)


class DeviceRows(tk.Frame):
    """Scrollable true checkbox rows with keyboard focus reveal."""
    def __init__(self,parent):
        super().__init__(parent,bg=PANEL)
        self.canvas=tk.Canvas(self,bg=PANEL,highlightthickness=0,borderwidth=0,height=210)
        self.canvas.pack(side="left",fill="both",expand=True)
        bar=ttk.Scrollbar(self,orient="vertical",command=self.canvas.yview);bar.pack(side="right",fill="y")
        self.canvas.configure(yscrollcommand=bar.set)
        self.inner=tk.Frame(self.canvas,bg=PANEL)
        self.item=self.canvas.create_window(0,0,window=self.inner,anchor="nw")
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(self.item,width=e.width))
        self.inner.bind("<Configure>",lambda _:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bind_children(self.canvas);self.bind_children(self.inner)

    def bind_children(self,widget):
        def wheel(event):
            direction=-1 if (getattr(event,"delta",0)>0 or getattr(event,"num",0)==4) else 1
            self.canvas.yview_scroll(direction*3,"units");return "break"
        def reveal(_):
            if widget is self.canvas or widget is self.inner:return
            total=max(1,self.inner.winfo_height())
            y=widget.winfo_rooty()-self.inner.winfo_rooty()
            top=self.canvas.canvasy(0);height=self.canvas.winfo_height()
            if y<top:self.canvas.yview_moveto(y/total)
            elif y+widget.winfo_height()>top+height:self.canvas.yview_moveto((y+widget.winfo_height()-height)/total)
        for event in ("<MouseWheel>","<Button-4>","<Button-5>"):widget.bind(event,wheel,add="+")
        widget.bind("<FocusIn>",reveal,add="+")
        for child in widget.winfo_children():self.bind_children(child)


@contextmanager
def visible_picker_parent(win):
    """Keep visible permission owner alive through the synchronous OS picker."""
    from deskpanel.studio.dialog_owner import lock_modal,unlock_modal
    root=win._root();previous=win.protocol("WM_DELETE_WINDOW")
    already_locked=bool(getattr(win,"_deskpanel_modal_token",None))
    root._deskpanel_file_dialog_depth=getattr(root,"_deskpanel_file_dialog_depth",0)+1
    win._deskpanel_file_dialog_active=True
    try:
        win.protocol("WM_DELETE_WINDOW",lambda:None)
        if not already_locked:lock_modal(win)
        yield win
    finally:
        if not already_locked:unlock_modal(win)
        win._deskpanel_file_dialog_active=False
        root._deskpanel_file_dialog_depth=max(0,root._deskpanel_file_dialog_depth-1)
        if win.winfo_exists():win.protocol("WM_DELETE_WINDOW",previous or win.destroy)


def choose_installed_program(parent):
    """Local discovery; return explicitly selected path, never run it."""
    found=installed_apps()
    win=popup(parent);win.title("DeskPanel · 설치 프로그램 검색")
    win.geometry("530x410")
    if parent.winfo_toplevel().winfo_viewable():win.transient(parent.winfo_toplevel())
    card=tk.Frame(win.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE);card.pack(fill="both",expand=True,padx=16,pady=(14,7))
    head=tk.Frame(card,bg=PANEL);head.pack(fill="x",padx=12,pady=(12,3))
    label(head,"설치 프로그램",12,bold=True).pack(side="left")
    count=label(head,"",9,color=ACCENT);count.pack(side="right")
    label(card,"바탕화면 · 시작 메뉴 · 등록된 앱 검색",9,MUTED).pack(anchor="w",padx=12)
    query=tk.StringVar(win);entry=ttk.Entry(card,textvariable=query);entry.pack(fill="x",padx=12,pady=(6,8),ipady=4)
    host=tk.Frame(card,bg=PANEL);host.pack(fill="both",expand=True,padx=12,pady=(0,12))
    listing=tk.Listbox(host,exportselection=False,activestyle="none");listing.pack(side="left",fill="both",expand=True)
    scroll=ttk.Scrollbar(host,orient="vertical",command=listing.yview);scroll.pack(side="right",fill="y");listing.configure(yscrollcommand=scroll.set)
    shown=[];result=[]
    def filter_apps(*_):
        q=query.get().strip().casefold();shown[:]=[(n,p) for n,p in found if q in (n+" "+p).casefold()]
        listing.delete(0,"end")
        for n,path in shown:listing.insert("end",n+" · "+path)
        changed(count,text=f"{len(shown)}개")
    def choose(_=None):
        selected=listing.curselection()
        if selected:result.append(shown[selected[0]][1]);win.destroy()
    query.trace_add("write",filter_apps);filter_apps()
    listing.bind("<Double-Button-1>",choose);listing.bind("<Return>",choose)
    footer=ttk.Frame(win.body);footer.pack(fill="x",padx=16,pady=12)
    ttk.Button(footer,text="취소",command=win.destroy).pack(side="right")
    ttk.Button(footer,text="선택",style="Accent.TButton",command=choose).pack(side="right",padx=(0,6))
    center_dialog(win,parent);win.grab_set();entry.focus_set();parent.wait_window(win)
    return result[0] if result else ""


@contextmanager
def picker_parent(parent):
    """Visible registry owns picker directly; withdrawn renderer gets a helper."""
    if isinstance(parent,tk.Toplevel) and parent.winfo_viewable():
        with visible_picker_parent(parent) as owner:yield owner
    else:
        from deskpanel.studio.dialog_owner import file_dialog_parent
        with file_dialog_parent(parent._root()) as owner:yield owner


def register_action(parent,control,kind,validate=lambda:True):
    """User-local registration only. No JS paths/keys or input execution.

    Recheck exact request context after local dialogs immediately before
    creating the definition. Cancel makes no change; never assign a layout.
    """
    if kind not in ("shortcut","program","app_search",*ACTION_NAMES):
        raise ValueError("지원되지 않는 등록 형식")
    if kind=="website":
        row=choose_website(parent)
        if not row:return None
        title,value=row
    elif kind in ("program","app_search"):
        if kind=="app_search":value=choose_installed_program(parent)
        else:
            with picker_parent(parent) as owner:value=choose_program(owner)
        if not value:return None
        title=askstring("동작 이름","버튼 이름",initialvalue=Path(value).stem,parent=parent)
        kind="app"
    else:
        title=askstring("동작 이름","버튼 이름",parent=parent)
        if not title:return None
        if kind=="shortcut":kind="keys"
        if kind=="keys":value=capture_shortcut(parent)
        else:
            with picker_parent(parent) as owner:
                if kind=="file":value=filedialog.askopenfilename(parent=owner)
                elif kind=="folder":value=filedialog.askdirectory(parent=owner)
                elif kind=="app_close":value=filedialog.askopenfilename(parent=owner,filetypes=[("프로그램","*.exe")])
                else:value=choose_program(owner)
    if not title or not value:return None
    if not validate():raise ValueError("편집 대상 또는 설정이 변경되었습니다. 다시 선택하세요.")
    return control.add(title,kind,value)


def build_control_dialog(win, control, devices, rename_device, revoke_device):
    """Mount native device approval and local registry in one owned popup."""
    l,t,r,b=work_area(win.master)
    width=min(920,max(620,r-l-24));height=min(590,max(430,b-t-30))
    win.geometry(f"{width}x{height}");win.minsize(min(690,width),min(450,height))
    body=win.body;body.columnconfigure(0,weight=1);body.rowconfigure(1,weight=1)
    intro=tk.Frame(body,bg=BG);intro.grid(row=0,column=0,sticky="ew",padx=15,pady=(13,10))
    label(intro,"신뢰하는 기기만 PC 제어를 허용하세요.",12,bg=BG,bold=True).pack(anchor="w")
    label(intro,"LAN HTTP 연결은 암호화되지 않습니다.",10,MUTED,BG).pack(anchor="w",pady=(3,0))
    content=tk.Frame(body,bg=BG);content.grid(row=1,column=0,sticky="nsew",padx=15)
    content.columnconfigure((0,1),weight=1,uniform="control");content.rowconfigure(0,weight=1)
    def card(column,title):
        frame=tk.Frame(content,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        frame.grid(row=0,column=column,sticky="nsew",padx=(0,6) if column==0 else (6,0));frame.columnconfigure(0,weight=1)
        head=tk.Frame(frame,bg=PANEL);head.grid(row=0,column=0,sticky="ew",padx=12,pady=(12,4))
        label(head,title,12,bold=True).pack(side="left")
        badge=label(head,"",9,ACCENT,bold=True);badge.pack(side="right")
        return frame,badge
    peers,permission_badge=card(0,"기기 제어 권한");peers.rowconfigure(2,weight=1)
    label(peers,"체크하면 승인 후보가 됩니다. 저장해야 반영됩니다.",9,MUTED).grid(row=1,column=0,sticky="ew",padx=12,pady=(0,7))
    listing=DeviceRows(peers);listing.grid(row=2,column=0,sticky="nsew",padx=10)
    empty=label(listing.inner,"연결된 기기가 없습니다. QR로 기기를 연결하세요.",10,MUTED,wraplength=270,justify="left")
    rows={};records={}
    fg=tk.BooleanVar(win,value=control.config["foreground"])
    foreground=ttk.Checkbutton(peers,text="현재 프로그램 이름 공유 (자동 프로필)",variable=fg,style="Panel.TCheckbutton")
    foreground.grid(row=3,column=0,sticky="w",padx=11,pady=(8,2))
    label(peers,"승인 기기에서만 자동 프로필용 이름을 확인할 수 있습니다.",9,MUTED,wraplength=310,justify="left").grid(row=4,column=0,sticky="w",padx=13)
    footer=tk.Frame(peers,bg=PANEL);footer.grid(row=5,column=0,sticky="ew",padx=12,pady=(10,12));footer.columnconfigure(0,weight=1)
    draft_status=label(footer,"",9,MUTED);draft_status.grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,6))
    def snapshot():
        with control.lock:return set(control.config["approved"]),bool(control.config["foreground"]),list(control.config["actions"])
    def chosen_ids():return [did for did,row in rows.items() if row["draft"].get()]
    def show_permission_status():
        approved,stored_fg,_=snapshot();live_ids=set(records);saved=approved&live_ids;selected=set(chosen_ids())&live_ids
        dirty=selected!=saved or fg.get()!=stored_fg
        changed(permission_badge,text=f"{len(saved)} / {len(records)} 승인")
        changed(draft_status,text=(f"{len(selected)}대 선택 · 저장 필요" if dirty else "저장된 승인 상태"),fg=ACCENT if dirty else MUTED)
        for did,row in rows.items():
            active=did in saved;pending=row["draft"].get()!=active
            changed(row["status"],text=("저장: 승인" if active else "저장: 미승인")+(" · 변경 예정" if pending else ""),fg=ACCENT if active or pending else MUTED)
            changed(row["frame"],highlightbackground=ACCENT if row["draft"].get() else EDGE)
    foreground.configure(command=show_permission_status)

    def refresh_peers(preserve=True):
        current=devices();records.clear();records.update((d["id"],d) for d in current)
        approved,stored_fg,_=snapshot()
        if not preserve:fg.set(stored_fg)
        names=display_names(current)
        for did in list(rows):
            if did not in records:rows.pop(did)["frame"].destroy()
        if not records:
            if not empty.winfo_manager():empty.pack(fill="x",padx=7,pady=10)
        else:empty.pack_forget()
        for d in current:
            did=d["id"]
            if did not in rows:
                frame=tk.Frame(listing.inner,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
                frame.pack(fill="x",padx=(1,3),pady=(0,4));frame.columnconfigure(0,weight=1)
                name=label(frame,"",11,bold=True,justify="left",wraplength=210)
                name.grid(row=0,column=0,sticky="ew",padx=(9,5),pady=(4,0))
                draft=tk.BooleanVar(win,value=did in approved)
                check=ttk.Checkbutton(frame,text="허용",variable=draft,style="Panel.TCheckbutton",command=show_permission_status)
                check.grid(row=0,column=1,sticky="e",padx=6,pady=(4,0))
                statusline=tk.Frame(frame,bg=PANEL);statusline.grid(row=1,column=0,sticky="w",padx=9,pady=(0,4))
                conn=label(statusline,"",9,MUTED);conn.pack(anchor="w")
                status=label(statusline,"",9,MUTED);status.pack(anchor="w")
                manage=tk.Frame(frame,bg=PANEL);manage.grid(row=1,column=1,sticky="se",padx=6,pady=(0,4))
                ttk.Button(manage,text="이름 변경",command=lambda k=did:rename_peer(k)).pack(side="left",padx=(0,3))
                ttk.Button(manage,text="페어링 해제",command=lambda k=did:remove_peer(k)).pack(side="left")
                name.bind("<Configure>",lambda e,n=name:changed(n,wraplength=max(35,e.width-2)),add="+")
                listing.bind_children(frame)
                rows[did]={"frame":frame,"name":name,"draft":draft,"conn":conn,"status":status}
            row=rows[did]
            if not preserve:row["draft"].set(did in approved)
            changed(row["name"],text=names[did])
            seen=""
            if not d.get("live") and d.get("last_seen"):
                try:seen=" · "+datetime.fromtimestamp(d["last_seen"]).strftime("%m/%d %H:%M")
                except (ValueError,OverflowError,OSError,TypeError):pass
            changed(row["conn"],text=("● 연결됨" if d.get("live") else "○ 연결 대기"+seen),fg=ACCENT if d.get("live") else MUTED)
        show_permission_status()
    def peer(did):
        return next((d for d in devices() if d["id"]==did),None)
    def rename_peer(did):
        d=peer(did)
        if not d:return refresh_peers()
        name=askstring("기기 이름","별칭 (빈칸은 모델명 사용)",initialvalue=d["name"],parent=win)
        if name is not None:
            try:rename_device(did,name);refresh_peers(True)
            except OSError as e:messagebox.showerror("기기 이름",str(e),parent=win)
    def remove_peer(did):
        d=peer(did)
        if not d:return refresh_peers()
        name=display_names(list(records.values())).get(did,d["name"])
        if not messagebox.askyesno("페어링 해제",f"{name} 연결을 해제할까요? 다시 QR 연결이 필요합니다. PC의 버튼 설정 파일은 보존됩니다.",parent=win):return
        try:
            revoke_device(did)
            approved,stored_fg,_=snapshot()
            control.set_approved([i for i in approved if i!=did],stored_fg)
            refresh_peers(True)
        except OSError as e:messagebox.showerror("페어링 해제",str(e),parent=win)
    def save_control():
        try:
            live_ids={d["id"] for d in devices()}
            control.set_approved([did for did in chosen_ids() if did in live_ids],fg.get())
            refresh_peers(False);messagebox.showinfo("PC 제어","권한 저장 완료",parent=win)
        except Exception as e:messagebox.showerror("PC 제어",str(e),parent=win)
    ttk.Button(footer,text="새로고침",command=lambda:refresh_peers(True)).grid(row=1,column=0,sticky="w")
    ttk.Button(footer,text="기기 승인 저장",style="Accent.TButton",command=save_control).grid(row=1,column=1,sticky="e")

    action_card,action_badge=card(1,"등록된 실행 동작");action_card.rowconfigure(2,weight=1)
    label(action_card,"사용자 동작을 등록하고 관리합니다.",9,MUTED).grid(row=1,column=0,sticky="ew",padx=12,pady=(0,7))
    action_host=tk.Frame(action_card,bg=PANEL);action_host.grid(row=2,column=0,sticky="nsew",padx=12)
    style=ttk.Style(win)
    style.configure("Control.Treeview",background=FIELD,fieldbackground=FIELD,foreground=TEXT,rowheight=28,bordercolor=EDGE,borderwidth=1,relief="flat")
    style.map("Control.Treeview",background=[("selected","#31564e")],foreground=[("selected",TEXT)])
    style.configure("Control.Vertical.TScrollbar",background=FIELD,troughcolor=PANEL,arrowcolor=MUTED,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,gripcount=0)
    style.configure("Control.Treeview.Heading",background=PANEL,foreground=MUTED,bordercolor=EDGE,relief="flat",font=(FONT,9,"bold"))
    acts=ttk.Treeview(action_host,columns=("name","kind"),show="headings",selectmode="browse",style="Control.Treeview",height=5)
    acts.heading("name",text="동작 이름",anchor="w");acts.heading("kind",text="유형",anchor="w")
    acts.column("name",width=180,minwidth=85,stretch=True);acts.column("kind",width=100,minwidth=74,stretch=False)
    acts.pack(side="left",fill="both",expand=True)
    scrollbar=ttk.Scrollbar(action_host,orient="vertical",command=acts.yview,style="Control.Vertical.TScrollbar");scrollbar.pack(side="right",fill="y");acts.configure(yscrollcommand=scrollbar.set)
    action_status=label(action_card,"",9,MUTED,wraplength=340,justify="left")
    action_status.grid(row=3,column=0,sticky="w",padx=12,pady=(5,5))
    actions_footer=tk.Frame(action_card,bg=PANEL);actions_footer.grid(row=4,column=0,sticky="ew",padx=12);actions_footer.columnconfigure(0,weight=1)
    bulk_running=False;action_signature=None
    def selection_changed(_=None):delete.configure(state="normal" if acts.selection() else "disabled")
    acts.bind("<<TreeviewSelect>>",selection_changed)
    def refresh_actions():
        nonlocal action_signature
        _,_,current=snapshot();names=display_names(current,"동작","label")
        signature=tuple((a["id"],names[a["id"]],ACTION_NAMES.get(a["kind"],"동작")) for a in current)
        if signature!=action_signature:
            ids={x[0] for x in signature}
            for aid in acts.get_children():
                if aid not in ids:acts.delete(aid)
            for idx,(aid,name,kind) in enumerate(signature):
                if acts.exists(aid):acts.item(aid,values=(name,kind));acts.move(aid,"",idx)
                else:acts.insert("","end",iid=aid,values=(name,kind))
            action_signature=signature;changed(action_badge,text=f"{len(signature)} / 50개")
            if not bulk_running:changed(action_status,text="등록된 동작이 없습니다. 아래에서 추가하세요." if not signature else "동작을 선택해 삭제할 수 있습니다.")
            selection_changed()
    def remove():
        selected=acts.selection()
        if not selected:return
        aid=selected[0];_,_,current=snapshot()
        row=next((a for a in current if a["id"]==aid),None)
        if not row:return refresh_actions()
        if not messagebox.askyesno("동작 삭제",f"{row['label']} 동작을 삭제할까요? 기존 버튼에서는 이 동작을 더 이상 실행할 수 없습니다.",parent=win):return
        try:control.remove(aid);refresh_actions()
        except (OSError,ValueError) as e:messagebox.showerror("동작 삭제",str(e),parent=win)
    delete=ttk.Button(actions_footer,text="선택 동작 삭제",command=remove,state="disabled");delete.pack(side="right")
    def bulk_icons():
        nonlocal bulk_running
        if bulk_running:return
        bulk_running=True;bulk.configure(state="disabled");changed(action_status,text="프로그램 및 웹사이트 아이콘 확인 중…")
        result=queue.Queue()
        def work():
            try:result.put((control.fill_icons(wait=True),None))
            except Exception as e:result.put((0,str(e)))
        threading.Thread(target=work,daemon=True,name="registry-icons").start()
        def poll():
            nonlocal bulk_running
            if not win.winfo_exists():return
            try:count,error=result.get_nowait()
            except queue.Empty:win.after(150,poll);return
            bulk_running=False;bulk.configure(state="normal");refresh_actions()
            changed(action_status,text="아이콘 확인 실패" if error else f"아이콘 {count}개 추가 · 앱 자동 반영")
        win.after(150,poll)
    bulk=ttk.Button(actions_footer,text="아이콘 확인",command=bulk_icons);bulk.pack(side="left")
    def add(kind):
        try:
            if register_action(win,control,kind):refresh_actions()
        except Exception as e:
            if win.winfo_exists():messagebox.showerror("동작 등록",str(e),parent=win)
    label(action_card,"새 동작 등록",11,bold=True).grid(row=5,column=0,sticky="w",padx=12,pady=(8,4))
    registration=tk.Frame(action_card,bg=PANEL);registration.grid(row=6,column=0,sticky="ew",padx=12,pady=(0,12))
    registration.columnconfigure((0,1),weight=1,uniform="registration")
    commands=[("app_search","설치 앱 검색"),("app","프로그램 등록"),("keys","단축키 등록"),("website","웹사이트 등록"),
              ("file","파일 등록"),("folder","폴더 등록"),("app_close","프로그램 닫기 등록")]
    for i,(kind,title) in enumerate(commands):
        ttk.Button(registration,text=title,command=lambda k=kind:add(k)).grid(row=i//2,column=i%2,columnspan=2 if i==len(commands)-1 else 1,sticky="ew",padx=0 if i==len(commands)-1 else (0,3) if i%2==0 else (3,0),pady=2)
    bottom=tk.Frame(body,bg=BG);bottom.grid(row=2,column=0,sticky="ew",padx=15,pady=(9,3))
    label(bottom,"기기 승인 저장 시 제어 연결을 갱신합니다. 동작 등록은 즉시 목록에 추가됩니다.",9,MUTED,BG,wraplength=560,justify="left").pack(side="left",fill="x",expand=True)
    ttk.Button(bottom,text="닫기",command=win.destroy).pack(side="right")
    refresh_peers(False);refresh_actions()
    def live_refresh():
        if win.winfo_exists():refresh_peers(True);refresh_actions();win.after(3000,live_refresh)
    win.after(3000,live_refresh)
    return win
