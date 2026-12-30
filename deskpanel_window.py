"""Native Tk desktop dashboard, backed by the existing tray agent."""
import math
import os
import tkinter as tk
from tkinter import ttk
from deskpanel_dialog import action_button, configure_theme

BG = "#101c21"
PANEL = "#17282e"
EDGE = "#29424a"
TEXT = "#eaf6f4"
MUTED = "#9eb7ba"
ACCENT = "#92dec8"
FONT = "Segoe UI"


def fmt(value, unit=""):
    if type(value) not in (int, float) or not math.isfinite(value):
        return "—"
    return f"{value:.0f}{unit}"


def inventory_label(parts):
    """Display manufacturer + model, group identical physical modules."""
    counts = {}
    for part in parts or []:
        maker = str(part.get("manufacturer") or "").strip()
        model = str(part.get("model") or "").strip()
        if not maker and not model:
            continue
        name = model if maker and maker.casefold() in model.casefold() else " ".join(x for x in (maker, model) if x)
        if not model:
            name += " · 모델 미확인"
        counts[name] = counts.get(name, 0) + 1
    return " / ".join(name + (f" ×{n}" if n > 1 else "") for name, n in counts.items()) or "미확인"


def gpu_inventory(gpus, fallback):
    makers = {"amd": "AMD", "nvidia": "NVIDIA", "intel": "Intel"}
    return [{"manufacturer": makers.get(g.get("vendor"), ""), "model": g.get("name", "")}
            for g in gpus] if gpus else fallback


def _configure_changed(widget, **options):
    changed = {k: v for k, v in options.items() if str(widget.cget(k)) != str(v)}
    if changed:
        widget.configure(**changed)


class _MetricStrip:
    """Keep both Tk canvas items alive between samples and on resize."""
    def __init__(self, canvas):
        self.canvas = canvas
        self.track = canvas.create_rectangle(0, 0, 1, 5, fill=EDGE, width=0)
        self.fill = canvas.create_rectangle(0, 0, 0, 5, fill=ACCENT, width=0)
        self.last = (1, 0, ACCENT)
        self.value = (None, ACCENT)
        canvas.bind("<Configure>", lambda e: self.paint(*self.value, width=e.width))

    def paint(self, pct, color, width=None):
        self.value = (pct, color)
        width = max(1, self.canvas.winfo_width() if width is None else width)
        pixels = round(width * max(0, min(100, pct or 0)) / 100)
        old_width, old_pixels, old_color = self.last
        if width != old_width:
            self.canvas.coords(self.track, 0, 0, width, 5)
        if pixels != old_pixels:
            self.canvas.coords(self.fill, 0, 0, pixels, 5)
        if color != old_color:
            self.canvas.itemconfigure(self.fill, fill=color)
        self.last = (width, pixels, color)


def build_dashboard(root, version, image, *, show_pair, check_update, toggle_auto,
                    toggle_startup, setup_permission, setup_driver, remove_permission,
                    show_logs, show_control, quit_agent, hide, can_update, can_startup, layouts=None, control=None, devices=lambda:[], setup_firewall=None, show_gpu_settings=None):
    configure_theme(root)
    root.title("DeskPanel Studio")
    root.configure(bg=BG)
    root.geometry("1120x700")
    root.minsize(900, 620)
    root.iconphoto(True, image)
    root.protocol("WM_DELETE_WINDOW", hide)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(1, weight=1)

    def label(parent, text="", size=10, color=TEXT, bg=PANEL, bold=False, **kw):
        return tk.Label(parent, text=text, fg=color, bg=bg, font=(FONT, size, "bold" if bold else "normal"), **kw)

    def button(parent, text, command, primary=False, enabled=True):
        return action_button(parent,text,command,primary,padx=12,pady=6,state="normal" if enabled else "disabled")

    header=tk.Frame(root,bg=BG)
    header.grid(row=0,column=0,sticky="ew",padx=22,pady=(18,12))
    label(header,image=image,bg=BG).pack(side="left",padx=(0,10))
    brand=tk.Frame(header,bg=BG); brand.pack(side="left")
    label(brand,"DeskPanel Studio",22,bg=BG,bold=True).pack(anchor="w")
    version_row=tk.Frame(brand,bg=BG);version_row.pack(anchor="w")
    label(version_row,f"PC 모니터 및 제어 패널  ·  {version}",10,MUTED,BG).pack(side="left")
    available=label(version_row,"",10,ACCENT,BG,bold=True)
    available.bind("<Button-1>",lambda _:check_update())
    available.configure(cursor="hand2")
    status=label(header,"●  서버 실행 중",11,ACCENT,BG,bold=True)
    status.pack(side="right")

    workspace=tk.Frame(root,bg=BG)
    workspace.grid(row=1,column=0,sticky="nsew",padx=16,pady=(0,12))
    workspace.columnconfigure(1,weight=1);workspace.rowconfigure(0,weight=1)
    nav=tk.Frame(workspace,bg=PANEL,highlightthickness=1,highlightbackground=EDGE,width=145)
    nav.grid(row=0,column=0,sticky="ns",padx=(0,12));nav.grid_propagate(False)
    host=tk.Frame(workspace,bg=BG);host.grid(row=0,column=1,sticky="nsew")
    host.columnconfigure(0,weight=1);host.rowconfigure(0,weight=1)
    body=tk.Frame(host,bg=BG)
    body.grid(row=0,column=0,sticky="nsew")
    editor=None; refresh_editor=lambda:None; nav_buttons={};preview_snapshot=None
    active_view=None
    # Opt-in A/B probe only. After first paint keep page data static; normal
    # navigation, focus, widget stacking and resizing are unchanged.
    static_nav=os.environ.get("DESKPANEL_STUDIO_STATIC_NAV")=="1"
    editor_initialized=False
    dashboard_initialized=False
    dashboard_pending=False
    refresh_job=None
    latest_dashboard=None
    def switch(view):
        nonlocal active_view,refresh_job
        view="editor" if view=="editor" and editor is not None else "dashboard"
        if view==active_view:return
        previous=active_view;active_view=view
        if refresh_job is not None:
            root.after_cancel(refresh_job);refresh_job=None
        for name in (previous,view):
            if name in nav_buttons:
                nav_buttons[name].configure(bg="#31564e" if name==view else "#20343a",fg=ACCENT if name==view else TEXT)
        # Keep both pages mapped at a fixed geometry. Remapping the editor
        # exposes its many child HWNDs separately on Windows, causing a blank
        # or partially painted frame during navigation. Raise only the page.
        (editor if view=="editor" else body).tkraise()
        if previous is not None:
            nav_buttons[view].focus_set()
        # Let queued geometry/paint handlers drain, then schedule new work in
        # a separate timer turn. Cancel either stage if the user switches again.
        def refresh_visible():
            nonlocal refresh_job,editor_initialized
            refresh_job=None
            if active_view!=view or not root.winfo_viewable():return
            if view=="editor":
                refresh_editor()
                editor_initialized=True
            elif dashboard_pending:
                paint_dashboard()
        def queue_after_paint():
            nonlocal refresh_job
            refresh_job=root.after(0,refresh_visible)
        if (view=="editor" and not (static_nav and editor_initialized)) or (view=="dashboard" and dashboard_pending):
            refresh_job=root.after_idle(queue_after_paint)
    def menu(t,view,fn):
        b=button(nav,t,fn);b.pack(fill="x",padx=8,pady=4);nav_buttons[view]=b
    label(nav,"DESKPANEL",11,MUTED,bold=True).pack(pady=(14,9))
    menu("대시보드","dashboard",lambda:switch("dashboard"))
    menu("버튼 편집 · 프로필","editor",lambda:switch("editor"))
    menu("연결 기기 / QR","pair",show_pair)
    menu("PC 제어 권한","control",show_control)
    menu("진단 로그","logs",show_logs)
    for c in range(3): body.columnconfigure(c,weight=1,uniform="metrics")
    body.rowconfigure(2,weight=1)
    metric=[]
    for col,name in enumerate(("CPU","GPU","RAM")):
        frame=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        frame.grid(row=0,column=col,sticky="nsew",padx=((0,5) if col==0 else (5,0) if col==2 else (5,5)),pady=(0,12))
        label(frame,name,11,MUTED,bold=True).pack(anchor="w",padx=14,pady=(10,0))
        model=label(frame,"미확인",10,TEXT,wraplength=185,justify="left",anchor="w")
        model.pack(fill="x",padx=14,pady=(3,1))
        frame.bind("<Configure>",lambda e,l=model:_configure_changed(l,wraplength=max(80,e.width-30)))
        value=label(frame,"—",27,bold=True);value.pack(anchor="w",padx=14)
        strip=tk.Canvas(frame,bg=PANEL,height=5,highlightthickness=0)
        strip.pack(fill="x",padx=14,pady=(3,5))
        sub=label(frame,"측정 대기",10,MUTED);sub.pack(anchor="w",padx=14,pady=(0,9))
        metric.append((value,sub,_MetricStrip(strip),model))

    board=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    board.grid(row=1,column=0,columnspan=3,sticky="ew",pady=(0,12))
    label(board,"메인보드",11,MUTED,bold=True).pack(side="left",padx=(14,12),pady=9)
    board_model=label(board,"미확인",11,TEXT,anchor="w",justify="left")
    board_model.pack(side="left",fill="x",expand=True,padx=(0,14),pady=9)
    board.bind("<Configure>",lambda e:_configure_changed(board_model,wraplength=max(120,e.width-125)))
    left=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    left.grid(row=2,column=0,columnspan=2,sticky="nsew",padx=(0,5))
    right=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    right.grid(row=2,column=2,sticky="nsew",padx=(5,0))
    label(left,"PC 연결",13,bold=True).pack(anchor="w",padx=15,pady=(12,3))
    address=label(left,"",11,ACCENT,justify="left",anchor="w")
    address.pack(fill="x",padx=15,pady=(3,0))
    peers=label(left,"등록된 기기 —",10,MUTED)
    peers.pack(anchor="w",padx=15,pady=(5,8))
    connect_actions=tk.Frame(left,bg=PANEL);connect_actions.pack(anchor="w",padx=15)
    button(connect_actions,"QR 연결 / 주소 복사",show_pair,True).pack(side="left")
    if setup_firewall is not None:button(connect_actions,"USB 방화벽 설정",setup_firewall).pack(side="left",padx=(6,0))
    label(left,"기존 연결은 유지됩니다.",10,MUTED).pack(anchor="w",padx=15,pady=(8,6))
    ttk.Separator(left).pack(fill="x",padx=15,pady=4)
    label(left,"CPU 온도 센서",12,bold=True).pack(anchor="w",padx=15,pady=(4,2))
    sensor_status=label(left,"센서 확인 중",10,MUTED,wraplength=450,justify="left")
    sensor_status.pack(anchor="w",padx=15,pady=(0,5))
    sensor_actions=tk.Frame(left,bg=PANEL);sensor_actions.pack(anchor="w",padx=15,pady=(0,10))
    button(sensor_actions,"권한 설정",setup_permission,enabled=can_startup).pack(side="left",padx=(0,5))
    button(sensor_actions,"드라이버",setup_driver,enabled=can_startup).pack(side="left",padx=(0,5))
    button(sensor_actions,"자동 수집 해제",remove_permission,enabled=can_startup).pack(side="left")

    label(right,"설정",13,bold=True).pack(anchor="w",padx=13,pady=(12,6))
    av=tk.BooleanVar(root); sv=tk.BooleanVar(root)
    def checkbox(text,var,command,enabled):
        return tk.Checkbutton(right,text=text,variable=var,command=command,state="normal" if enabled else "disabled",
                              bg=PANEL,fg=TEXT,selectcolor="#233d43",activebackground=PANEL,activeforeground=ACCENT,
                              disabledforeground=MUTED,font=(FONT,10),anchor="w",highlightthickness=0)
    checkbox("자동 업데이트",av,toggle_auto,can_update).pack(fill="x",padx=9,pady=2)
    checkbox("Windows 자동 실행",sv,toggle_startup,can_startup).pack(fill="x",padx=9,pady=2)
    button(right,"업데이트 확인",check_update,enabled=can_update).pack(fill="x",padx=13,pady=(10,5))
    update_status=label(right,"",9,MUTED,wraplength=178,justify="left")
    update_status.pack(fill="x",padx=13)
    if show_gpu_settings is not None:button(right,"GPU 표시 설정",show_gpu_settings).pack(fill="x",padx=13,pady=(6,2))
    button(right,"PC 제어 권한",show_control).pack(fill="x",padx=13,pady=(8,2))
    button(right,"진단 로그",show_logs).pack(fill="x",padx=13,pady=(9,9))

    if layouts is not None and control is not None:
        from deskpanel_studio import build_editor
        editor,refresh_editor=build_editor(host,layouts,control,devices,show_control,metrics=lambda:preview_snapshot,active=lambda:active_view=="editor" and not static_nav)
        editor.grid(row=0,column=0,sticky="nsew")
    else:
        nav_buttons["editor"].configure(state="disabled")
    root.update_idletasks()
    requested_width=root.winfo_reqwidth();requested_height=root.winfo_reqheight()
    switch("dashboard")

    def update(snapshot, *, connection, paired, auto, startup, sensor, busy, latest=""):
        nonlocal preview_snapshot,latest_dashboard,dashboard_pending
        if static_nav and dashboard_initialized:return
        preview_snapshot=snapshot
        latest_dashboard=(snapshot,dict(connection=connection,paired=paired,auto=auto,startup=startup,sensor=sensor,busy=busy,latest=latest))
        # The shared header stays current on either page.
        if latest:
            update_text=f"  →  {latest.removeprefix('v')} 업데이트 가능"
            if available.cget("text")!=update_text:available.configure(text=update_text)
            if not available.winfo_manager():available.pack(side="left")
        elif available.winfo_manager():available.pack_forget()
        dashboard_pending=True
        # Hidden samples replace each other; a tick during navigation is also
        # consumed by the one post-switch paint, not painted a second time.
        if active_view=="dashboard" and refresh_job is None:
            paint_dashboard()

    def paint_dashboard():
        nonlocal dashboard_pending,dashboard_initialized
        snapshot,settings=latest_dashboard
        dashboard_pending=False
        dashboard_initialized=True
        for var,key in ((av,"auto"),(sv,"startup")):
            if var.get()!=bool(settings[key]):var.set(settings[key])
        _configure_changed(address,text=settings["connection"])
        _configure_changed(peers,text=f"등록된 기기  {settings['paired']}대")
        _configure_changed(sensor_status,text=settings["sensor"])
        latest=settings["latest"]
        _configure_changed(update_status,text="업데이트 확인 / 다운로드 중…" if settings["busy"] else (f"새 버전 {latest.removeprefix('v')} 설치 가능" if latest else f"현재 버전 {version}"))
        data=snapshot or {}
        cpu=data.get("cpu") or {};ram=data.get("memory") or {}
        gpus=data.get("gpus") or []
        def maximum(key):
            values=[g.get(key) for g in gpus if type(g.get(key)) in (int,float) and math.isfinite(g[key])]
            return max(values,default=None)
        vals=(cpu.get("usage_pct"),maximum("usage_pct"),ram.get("usage_pct"))
        temps=(cpu.get("temp_c"),maximum("temp_c"),None)
        inventory=data.get("hardware") or {}
        identities=(inventory.get("cpu"),gpu_inventory(gpus,inventory.get("gpus")),inventory.get("memory"))
        _configure_changed(board_model,text=inventory_label(inventory.get("boards")))
        for i,(value,desc,strip,model) in enumerate(metric):
            _configure_changed(model,text=inventory_label(identities[i]))
            pct=vals[i];temp=temps[i]
            color="#ff817c" if (temp is not None and temp>=85) or (pct is not None and pct>=90) else "#ffd080" if (temp is not None and temp>=75) or (pct is not None and pct>=75) else ACCENT
            _configure_changed(value,text=fmt(pct,"%"),fg=TEXT if pct is None else color)
            if i==1 and len(gpus)>1:
                _configure_changed(desc,text="\n".join(f'{g.get("name","GPU")[:28]}  {fmt(g.get("usage_pct"),"%")} · {fmt(g.get("temp_c"),"°C")}' for g in gpus[:4]),justify="left")
            else:_configure_changed(desc,text=("온도 "+fmt(temp,"°C")) if i<2 else "메모리 사용률")
            strip.paint(pct,color)
    root.update_idletasks()
    # Respect the actual system font/DPI request instead of clipping controls.
    width=max(1080,requested_width+12,root.winfo_reqwidth()+12)
    height=max(680,requested_height+12,root.winfo_reqheight()+12)
    root.minsize(min(width,root.winfo_screenwidth()-48),min(height,root.winfo_screenheight()-80))
    root.geometry(f"{min(width,root.winfo_screenwidth()-48)}x{min(height,root.winfo_screenheight()-80)}")
    return update
