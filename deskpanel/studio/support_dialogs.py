"""Presentation-only native pairing, diagnostic and GPU selection dialogs.

Every operation is a callback supplied by the tray. The dialog neither issues
credentials itself nor changes sensor, firewall, or device configuration.
"""
from contextlib import nullcontext
import tkinter as tk
from tkinter import ttk
from urllib.parse import urlsplit
from PIL import ImageTk
from deskpanel.studio.dialog import (BG, PANEL, FIELD, EDGE, TEXT, MUTED, ACCENT, FONT,
                              RoundedCombobox, action_button, messagebox, work_area)

SELECTED = "#23423d"


def label(parent, text="", *, size=10, color=TEXT, bg=BG, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=bg, fg=color, font=(FONT,size,"bold" if bold else "normal"),
                    anchor="w", justify="left", **kwargs)


def fit_window(win, width, height=None):
    """Size to the owner's monitor; the owner-aware centering is still done by tray."""
    left,top,right,bottom=work_area(win.master)
    w=min(width,max(1,right-left-24))
    win.update_idletasks()
    h=min(height or win.winfo_reqheight(),max(1,bottom-top-18))
    win.geometry(f"{w}x{h}")
    return w,h


def header(parent, title, description):
    section=tk.Frame(parent,bg=BG)
    section.pack(fill="x",padx=18,pady=(15,12))
    label(section,title,size=14,bold=True).pack(anchor="w")
    tip=label(section,description,color=MUTED,wraplength=570)
    tip.pack(fill="x",pady=(3,0))
    def wrap(event):
        length=max(60,event.width-4)
        if str(tip.cget("wraplength"))!=str(length):tip.configure(wraplength=length)
    tip.bind("<Configure>",wrap,add="+")
    return section


class Card(tk.Frame):
    """Rounded, stable background; opaque child widgets sit inside its inset."""
    def __init__(self,parent,title=None):
        super().__init__(parent,bg=BG)
        self.surface=tk.Canvas(self,bg=BG,highlightthickness=0,borderwidth=0)
        self.surface.place(x=0,y=0,relwidth=1,relheight=1)
        self.shape=self.surface.create_polygon(0,0,0,0,0,0,fill=PANEL,outline=EDGE,width=1,
                                               smooth=True,splinesteps=16)
        self.content=tk.Frame(self,bg=PANEL)
        self.content.pack(fill="both",expand=True,padx=12,pady=11)
        self.surface.tk.call("lower",self.surface._w)
        self.bind("<Configure>",self._outline,add="+")
        if title:label(self.content,title,size=11,bg=PANEL,bold=True).pack(fill="x",pady=(0,7))

    def _outline(self,event):
        w=max(2,event.width-1);h=max(2,event.height-1);r=min(10,w/2,h/2)
        self.surface.coords(self.shape,r,1,w-r,1,w,1,w,r,w,h-r,w,h,w-r,h,r,h,1,h,1,h-r,1,r,1,1)


def footer(parent,status=""):
    section=tk.Frame(parent,bg=PANEL)
    section.pack(side="bottom",fill="x",padx=1,pady=(8,0))
    tk.Frame(section,bg=EDGE,height=1).pack(fill="x")
    line=tk.Frame(section,bg=PANEL)
    line.pack(fill="x",padx=18,pady=11)
    hint=label(line,status,size=9,color=MUTED,bg=PANEL)
    hint.pack(side="left",fill="x",expand=True)
    actions=tk.Frame(line,bg=PANEL);actions.pack(side="right")
    return hint,actions


class ScrollPane(tk.Frame):
    """A bounded list, with keyboard focus reveal and per-pane scrolling."""
    def __init__(self,parent,*,height,bg=PANEL):
        super().__init__(parent,bg=bg)
        self.canvas=tk.Canvas(self,bg=bg,highlightthickness=0,borderwidth=0,height=height)
        self.canvas.pack(side="left",fill="both",expand=True)
        scroll=ttk.Scrollbar(self,orient="vertical",command=self.canvas.yview)
        scroll.pack(side="right",fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.inner=tk.Frame(self.canvas,bg=bg)
        self.item=self.canvas.create_window(0,0,window=self.inner,anchor="nw")
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(self.item,width=e.width))
        self.inner.bind("<Configure>",lambda _:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bind_children(self.canvas)

    def bind_children(self,widget):
        def wheel(event):
            step=-1 if getattr(event,"delta",0)>0 or getattr(event,"num",0)==4 else 1
            self.canvas.yview_scroll(step*3,"units")
            return "break"
        def reveal(_):
            if widget in (self.canvas,self.inner):return
            total=max(1,self.inner.winfo_height());top=self.canvas.canvasy(0)
            y=widget.winfo_rooty()-self.inner.winfo_rooty();visible=self.canvas.winfo_height()
            if y<top:self.canvas.yview_moveto(y/total)
            elif y+widget.winfo_height()>top+visible:
                self.canvas.yview_moveto((y+widget.winfo_height()-visible)/total)
        for event in ("<MouseWheel>","<Button-4>","<Button-5>"):
            widget.bind(event,wheel,add="+")
        widget.bind("<FocusIn>",reveal,add="+")
        for child in widget.winfo_children():self.bind_children(child)


def pair_display_options(urls, route_labels=None):
    """Do not show reusable or one-time credential fragments in a dropdown."""
    labels=[];seen=set();route_labels=route_labels or {}
    for url in urls:
        base=url.split("#",1)[0]
        name=f"{route_labels[base]}  {base}" if base in route_labels else base
        # Preserve exact index mapping even if two source URLs share the origin.
        candidate=name;num=2
        while candidate in seen:
            candidate=f"{name} ({num})";num+=1
        labels.append(candidate);seen.add(candidate)
    return labels


def pair_payload(url, mode, app_link):
    return app_link(url) if mode=="app" else url


def make_qr_image(payload):
    import qrcode
    qr=qrcode.QRCode(box_size=5,border=4)
    qr.add_data(payload);qr.make(fit=True)
    # Integer module size and original quiet zone, with no filtering.
    return qr.make_image().convert("RGB")


def build_pair_dialog(win, urls, pair_urls, app_link, on_firewall, on_control, *,
                      route_labels=None, qr_image=make_qr_image, copy_url=None):
    """Render existing URL choices with exact full URLs retained by index.

    Refresh invokes only the original pair_urls callback; mode/route changes
    redraw a QR locally, and the original web link (not deep link) is copied.
    """
    routes=list(urls);mode=tk.StringVar(win,value="app")
    header(win.body,"PC 연결","DeskPanel 앱 → PC 연결 설정 → QR 스캔")
    hint,actions=footer(win.body,"신뢰하는 기기만 연결하세요.")
    copy_button=action_button(actions,"웹 주소 복사",lambda:copy(),primary=True)
    copy_button.pack(side="right")
    renew=action_button(actions,"새 페어링 코드",lambda:refresh())
    renew.pack(side="right",padx=(0,7))
    left,top,right,bottom=work_area(win.master)
    # Keep all actions accessible on short work areas, before the scroll content.
    body=tk.Frame(win.body,bg=BG);body.pack(fill="both",expand=True,padx=18)
    links=tk.Frame(body,bg=BG);links.pack(side="bottom",fill="x",pady=(10,0))
    action_button(links,"USB 방화벽 설정",on_firewall).pack(side="left")
    action_button(links,"연결 기기 관리 / 제어 승인",on_control).pack(side="left",padx=(7,0))
    narrow=right-left<650
    scroll=ScrollPane(body,height=max(160,min(330,bottom-top-225)),bg=BG) if narrow or bottom-top<535 else None
    if scroll:scroll.pack(fill="both",expand=True);content=scroll.inner
    else:content=tk.Frame(body,bg=BG);content.pack(fill="both",expand=True)
    content.columnconfigure(0,weight=1)
    content.columnconfigure(1,weight=0 if narrow else 1)
    settings=Card(content,"연결 설정")
    settings.grid(row=0,column=0,sticky="nsew",padx=(0,0 if narrow else 6),pady=(0,6 if narrow else 0))
    cols=settings.content
    label(cols,"연결 주소",size=9,color=MUTED,bg=PANEL).pack(anchor="w")
    picker=RoundedCombobox(cols,values=pair_display_options(routes,route_labels),state="readonly",width=31)
    picker.pack(fill="x",pady=(4,9))
    label(cols,"연결 방식",size=9,color=MUTED,bg=PANEL).pack(anchor="w")
    modes=tk.Frame(cols,bg=PANEL);modes.pack(fill="x",pady=(4,10))
    mode_buttons={}
    for value,text in (("app","앱 연결"),("web","브라우저 연결")):
        button=action_button(modes,text,lambda v=value:mode.set(v))
        button.pack(side="left",fill="x",expand=True,padx=(0,4) if value=="app" else (4,0))
        mode_buttons[value]=button
    info=tk.Frame(cols,bg=FIELD,highlightthickness=1,highlightbackground=EDGE)
    info.pack(fill="x",pady=(0,7))
    expiry=label(info,"일회용 페어링 코드",color=ACCENT,bg=FIELD,bold=True)
    expiry.pack(fill="x",padx=9,pady=(7,1))
    detail=label(info,"발급 후 5분간 유효합니다.",size=9,color=MUTED,bg=FIELD,wraplength=272)
    detail.pack(fill="x",padx=9,pady=(0,7))
    guidance=label(cols,"만료되면 새 페어링 코드를 발급하세요.",size=9,color=MUTED,bg=PANEL,wraplength=270)
    guidance.pack(fill="x",pady=(1,2))
    qr_card=Card(content)
    qr_card.grid(row=1 if narrow else 0,column=0 if narrow else 1,sticky="nsew",padx=(0 if narrow else 6,0))
    qr_holder=tk.Frame(qr_card.content,bg=PANEL)
    qr_holder.pack(fill="both",expand=True)
    image=tk.Label(qr_holder,bg=PANEL,anchor="center",borderwidth=0)
    image.pack(expand=True,pady=(0,6))
    caption=label(qr_holder,"앱에서 QR 스캔",bg=PANEL,bold=True)
    caption.pack()
    label(qr_holder,"선택한 연결 방식에 맞춰 표시됩니다.",size=9,color=MUTED,bg=PANEL).pack(pady=(2,0))
    def selected_url():
        idx=picker.current()
        return routes[idx] if 0<=idx<len(routes) else ""
    def redraw(*_):
        for value,button in mode_buttons.items():
            active=mode.get()==value
            button.configure(bg=SELECTED if active else FIELD,fg=ACCENT if active else TEXT,
                             highlightbackground=ACCENT if active else EDGE)
        url=selected_url()
        caption.configure(text="앱에서 QR 스캔" if mode.get()=="app" else "브라우저에서 QR 스캔")
        if not url:
            image.configure(image="",text="연결 주소 없음",fg=MUTED)
            image.photo=None
            copy_button.configure(state="disabled")
            expiry.configure(text="연결 주소 없음")
            detail.configure(text="새 페어링 코드를 발급해 주세요.")
            guidance.configure(text="")
            return
        copy_button.configure(state="normal")
        has_pair=urlsplit(url).fragment.startswith("pair=")
        expiry.configure(text="일회용 페어링 코드" if has_pair else "연결 주소")
        detail.configure(text="발급 후 5분간 유효합니다." if has_pair else "선택한 주소를 사용해 연결하세요.")
        guidance.configure(text="만료되면 새 페어링 코드를 발급하세요." if has_pair else "")
        image.photo=ImageTk.PhotoImage(qr_image(pair_payload(url,mode.get(),app_link)),master=win)
        image.configure(image=image.photo,text="")
    def copy():
        url=selected_url()
        if not url:return
        if copy_url:copy_url(url)
        else:win.clipboard_clear();win.clipboard_append(url)
        hint.configure(text="웹 주소를 복사했습니다.")
    def refresh():
        routes[:]=list(pair_urls())
        picker.configure(values=pair_display_options(routes,route_labels))
        if routes:picker.current(0)
        else:picker.set("")
        hint.configure(text="신뢰하는 기기만 연결하세요.")
        redraw()
    picker.bind("<<ComboboxSelected>>",redraw)
    mode.trace_add("write",redraw)
    if routes:picker.current(0)
    redraw()
    if scroll:scroll.bind_children(scroll.inner)
    fit_window(win,700)
    return {"picker":picker,"mode":mode,"copy":copy,"refresh":refresh,"selected_url":selected_url}


def cpu_status_details(sampler, driver_state):
    """Display cached sensor state only; do not launch a new sensor/driver check."""
    lock=getattr(sampler,"lock",None)
    with lock if lock is not None else nullcontext():
        status=str(getattr(sampler,"sensor_status","unknown"))
        source=getattr(sampler,"cpu_temp_source",None)
        temp=getattr(sampler,"cpu_temp",None)
    result=[("PawnIO 드라이버","등록됨" if driver_state is True else "미등록 / 확인 중"),
            ("센서 상태",status)]
    if source:result.append(("수집 방식",str(source)))
    if isinstance(temp,(float,int)) and not isinstance(temp,bool):result.append(("CPU 온도",f"{temp:.1f}°C"))
    return tuple(result)


def diagnostic_text(devices, layouts, sampler):
    """Retain every original diagnostic field in two separately scrollable cards."""
    peers=[]
    for d in devices():
        try:rev=layouts.get(d["id"])["revision"] if layouts else "-"
        except (OSError,ValueError,KeyError,TypeError):rev="?"
        peers.append(f'{d["name"]} · {d["id"]}\nPC r{rev} / 앱 r{d.get("ack",-1)}')
    lock=getattr(sampler,"lock",None)
    with lock if lock is not None else nullcontext():
        source=getattr(sampler,"cpu_temp_source","unavailable")
        gpus=[dict(g) for g in getattr(sampler,"gpus",[])]
        candidates=[dict(c) for c in getattr(sampler,"gpu_wddm_diagnostics",[])]
    sensors=[f"CPU 센서: {source}"]
    for g in gpus:
        temp=g.get("temp_c")
        temp_source=g.get("temp_source") or ("nvidia-smi" if g["id"].startswith("nvidia:") else "LHM")
        info=f"{temp:.1f}°C ({temp_source})" if temp is not None else ("미지원 / LHM·WDDM" if g.get("vendor")=="amd" else "미지원")
        sensors.append(f'GPU 센서: {g["name"]} · {info}')
    for candidate in candidates:
        names=" / ".join(candidate["names"]) or "이름 없음"
        temp=candidate.get("temp_c")
        sensors.append(f'WDDM 조회: {names} · {str(temp)+"°C" if temp is not None else "온도 미제공"}')
    return "\n\n".join(peers) or "연결 기기가 없습니다.", "\n".join(sensors)


def text_pane(parent,height,*,mono=False):
    host=tk.Frame(parent,bg=PANEL)
    host.pack(fill="both",expand=True)
    area=tk.Text(host,bg=FIELD,fg=TEXT,font=("Consolas" if mono else FONT,10),wrap="word",
                 height=height,width=1,padx=8,pady=6,highlightthickness=1,highlightbackground=EDGE,
                 highlightcolor=ACCENT,relief="flat",borderwidth=0,state="disabled")
    area.pack(side="left",fill="both",expand=True)
    bar=ttk.Scrollbar(host,orient="vertical",command=area.yview)
    bar.pack(side="right",fill="y");area.configure(yscrollcommand=bar.set)
    return area


def set_text(area,text,tail=False):
    area.configure(state="normal");area.delete("1.0","end");area.insert("1.0",text)
    area.configure(state="disabled");area.see("end" if tail else "1.0")


def build_logs_dialog(win, log_snapshot, devices, layouts, sampler):
    header(win.body,"진단 로그","최근 서버 상태 · 기기 동기화 · 센서 수집 정보를 확인합니다.")
    _,actions=footer(win.body,"기기 동기화 · CPU/GPU 센서 · 최근 로그")
    action_button(actions,"새로 고침",lambda:refresh(),primary=True).pack(side="right")
    main=tk.Frame(win.body,bg=BG);main.pack(fill="both",expand=True,padx=18)
    top=tk.Frame(main,bg=BG);top.pack(fill="x",pady=(0,10))
    top.columnconfigure((0,1),weight=1,uniform="diagnostics")
    peers=Card(top,"기기 동기화 진단");peers.grid(row=0,column=0,sticky="nsew",padx=(0,5))
    sensors=Card(top,"센서 상태");sensors.grid(row=0,column=1,sticky="nsew",padx=(5,0))
    peers_text=text_pane(peers.content,5);sensor_text=text_pane(sensors.content,5)
    logs=Card(main,"최근 로그");logs.pack(fill="both",expand=True)
    output=text_pane(logs.content,7,mono=True)
    def refresh():
        peer_lines,sensor_lines=diagnostic_text(devices,layouts,sampler)
        set_text(peers_text,peer_lines)
        set_text(sensor_text,sensor_lines)
        set_text(output,log_snapshot() or "아직 기록된 로그가 없습니다.",True)
    refresh()
    width,height=fit_window(win,750,510)
    win.minsize(min(570,width),min(410,height))
    return {"refresh":refresh,"peers":peers_text,"sensors":sensor_text,"logs":output}


def build_gpu_dialog(win, rows, selected, save_selection):
    header(win.body,"GPU 표시 설정","앱에 표시할 GPU를 선택하세요. 발열 감지는 모든 GPU를 사용합니다.")
    hint,actions=footer(win.body)
    def submit(ids):
        try:save_selection(ids)
        except (OSError,ValueError) as e:
            messagebox.showerror("GPU 표시 설정",str(e),parent=win,heading="GPU 설정을 저장하지 못했습니다.")
            return
        win.destroy()
    choose=action_button(actions,"선택 적용",lambda:submit([gid for gid,var in checks if var.get()]),primary=True)
    choose.pack(side="right")
    action_button(actions,"취소",win.destroy).pack(side="right",padx=(0,7))
    action_button(actions,"모두 자동 표시",lambda:submit(None)).pack(side="right",padx=(0,7))
    content=tk.Frame(win.body,bg=BG);content.pack(fill="both",expand=True,padx=18)
    card=Card(content,f"감지된 GPU · {len(rows)}개")
    card.pack(fill="both",expand=True)
    pane=ScrollPane(card.content,height=max(94,min(len(rows)*51,220))) if len(rows)>4 else None
    if pane:pane.pack(fill="both",expand=True);area=pane.inner
    else:area=card.content
    checks=[];ui=[]
    style=ttk.Style(win)
    style.configure("SupportSelected.Panel.TCheckbutton",background=SELECTED,foreground=TEXT)
    style.map("SupportSelected.Panel.TCheckbutton",background=[("active",SELECTED)],foreground=[("selected",TEXT),("!selected",TEXT)])
    def update():
        hint.configure(text=f"표시 {sum(var.get() for _,var in checks)} / {len(checks)}")
        for frame,var,badge,check in ui:
            active=var.get()
            frame.configure(highlightbackground=ACCENT if active else EDGE,bg=SELECTED if active else PANEL)
            check.configure(style="SupportSelected.Panel.TCheckbutton" if active else "Panel.TCheckbutton")
            badge.configure(text="표시" if active else "숨김",fg=ACCENT if active else MUTED,bg=SELECTED if active else PANEL)
    for g in rows:
        var=tk.BooleanVar(win,value=selected is None or g["id"] in selected)
        checks.append((g["id"],var))
        frame=tk.Frame(area,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        frame.pack(fill="x",pady=(0,5))
        status=label(frame,"",size=9,color=MUTED,bg=PANEL,bold=True)
        status.pack(side="right",padx=(5,10))
        check=ttk.Checkbutton(frame,text=g["name"],variable=var,style="Panel.TCheckbutton",command=update)
        check.pack(side="left",fill="x",expand=True,padx=(6,0),pady=5)
        # Only the row's non-checkbutton area is bound; ttk owns mouse and
        # keyboard invocation on the real checkbox, avoiding double toggles.
        def toggle(_event,v=var):
            v.set(not v.get());update()
            return "break"
        frame.bind("<Button-1>",toggle);status.bind("<Button-1>",toggle)
        ui.append((frame,var,status,check))
        if pane:pane.bind_children(frame)
    label(content,"자동 표시로 되돌리거나 원하는 GPU만 선택할 수 있습니다.",size=9,color=MUTED).pack(anchor="w",pady=(8,0))
    update()
    w,h=fit_window(win,650)
    win.minsize(min(480,w),min(280,h))
    return {"checks":checks,"submit":submit,"update":update}
