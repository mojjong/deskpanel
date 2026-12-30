"""Local DeskPanel layout editor; the device remains the control surface."""
import base64
import copy
import json
import math
import os
import threading
import queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, colorchooser, scrolledtext
from deskpanel.studio.dialog import RoundedCombobox, popup, askstring, work_area, center_dialog, configure_theme, action_button, messagebox, FIELD
from deskpanel.config.layout import default_layout, default_button, normalize_layout, normalize_button, normalize_hybrid_panel
from deskpanel.studio.hybrid_editor import HybridPreview, choose_hybrid_panel
from deskpanel.control.service import parse_shortcut, POWER, CONFIRM_POWER, foreground
from deskpanel.control.programs import desktop_folder, discover_shortcuts, windows_choose_file
from deskpanel.config.presets import PRESETS, create_preset, UserPresetStore
from deskpanel.control.local_targets import DOCUMENT_EXTENSIONS, auto_close_id
from deskpanel.control.websites import BROWSERS, installed_browsers, default_browser, website_fields
from deskpanel.studio.button_icons import CATALOG, DEFAULT_COLOR, SCALES, action_icon, auto_image as builtin_auto_image, icon_image
from deskpanel.config.profiles import make_backup, plan_restore, read_json, write_json, commit_actions, referenced

# Text symbols are supported by Windows and Android without an icon font download.
ICONS=(("기본 / 프로그램 자동",""),("재생","▶"),("일시정지","Ⅱ"),("정지","■"),("이전","⏮"),("다음","⏭"),("음악","♫"),
       ("볼륨 업","+"),("볼륨 다운","−"),("홈","⌂"),("설정","⚙"),("검색","⌕"),("전원","⏻"),("실행","↗"),
       ("새로고침","↻"),("절전","☾"),("저장","↓"),("폴더","▣"),("창","⊞"),("카메라","◉"),("별","★"),("하트","♥"),("체크","✓"),("도구","◆"),("기본 도형","◇"))

def display_names(rows, fallback="기기", key="name"):
    """Stable distinct friendly labels; IDs remain only in the backing mapping."""
    ordered=sorted(rows,key=lambda row:row["id"])
    names={};used=set()
    for row in ordered:
        base=str(row.get(key) or fallback)
        label=base;n=2
        while label in used:
            label=f"{base} ({n})";n+=1
        names[row["id"]]=label;used.add(label)
    return names


def sync_status(row, revision, approved):
    if not row:return "기기 연결 해제됨"
    permission="제어 허용" if approved else "제어 권한 필요"
    if not row.get("live"):
        sync="마지막 설정 적용됨" if row.get("ack",-1)==revision else "연결 시 자동 적용"
        return f"연결 대기 · {sync} · {permission}"
    sync="동기화 완료" if row.get("ack",-1)==revision else "앱 적용 대기"
    return f"연결됨 · {sync} · {permission}"


def shortcut_from_key(key, modifiers):
    key=str(key).upper()
    if key in ("CONTROL_L","CONTROL_R","SHIFT_L","SHIFT_R","ALT_L","ALT_R","META_L","META_R","SUPER_L","SUPER_R"): return None
    if key.startswith("KP_") and key[3:].isdigit():key="NUM"+key[3:]
    aliases={"RETURN":"ENTER","ESCAPE":"ESC","PRIOR":"PAGEUP","NEXT":"PAGEDOWN",
             "KP_ENTER":"ENTER","KP_ADD":"NUMADD","KP_SUBTRACT":"NUMSUBTRACT",
             "KP_MULTIPLY":"NUMMULTIPLY","KP_DIVIDE":"NUMDIVIDE","KP_DECIMAL":"NUMDECIMAL"}
    key=aliases.get(key,key)
    parts=[m for m in ("CTRL","ALT","SHIFT","WIN") if m in modifiers]+[key]
    value="+".join(parts)
    parse_shortcut(value)
    return value

def capture_shortcut(parent):
    from deskpanel.control.service import KEYS, KEY_NAMES, MODIFIERS
    win=popup(parent);win.title("단축키 등록");win.resizable(False,False)
    if parent.winfo_toplevel().winfo_viewable():win.transient(parent.winfo_toplevel())
    value=tk.StringVar();hint=tk.StringVar(value="입력 칸을 클릭한 뒤 키를 누르세요.")
    method=tk.StringVar(value="capture")
    card=tk.Frame(win.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    card.pack(fill="both",expand=True,padx=16,pady=(14,7))
    tk.Label(card,text="단축키 조합",bg=PANEL,fg=TEXT,font=(FONT,12,"bold"),anchor="w").pack(fill="x",padx=12,pady=(12,3))
    tk.Label(card,text="직접 입력 또는 수동 지정 · 등록만 하고 실행하지 않습니다.",bg=PANEL,fg=MUTED,font=(FONT,9),anchor="w",wraplength=390,justify="left").pack(fill="x",padx=12,pady=(0,8))
    modes=ttk.Frame(card);modes.pack(fill="x",padx=12,pady=4)
    ttk.Radiobutton(modes,text="직접 입력",value="capture",variable=method,command=lambda:change_method()).pack(side="left",padx=8)
    ttk.Radiobutton(modes,text="수동 지정",value="manual",variable=method,command=lambda:change_method()).pack(side="left",padx=8)
    field=ttk.Entry(card,textvariable=value,state="readonly",width=39,justify="center")
    field.pack(fill="x",padx=12,pady=6,ipady=10)
    manual=tk.Frame(card,bg=PANEL)
    manual.columnconfigure(0,weight=1)
    modifiers={m:tk.BooleanVar(win) for m in ("CTRL","ALT","SHIFT")}
    toggles=tk.Frame(manual,bg=PANEL);toggles.grid(row=0,column=0,pady=(0,6))
    for m,var in modifiers.items():ttk.Checkbutton(toggles,text=m,variable=var,style="Panel.TCheckbutton",command=lambda:manual_changed()).pack(side="left",padx=7)
    key_var=tk.StringVar(win,value="1")
    selector=RoundedCombobox(manual,textvariable=key_var,values=[k for k in KEYS if k not in MODIFIERS],state="readonly",width=20)
    selector.grid(row=1,column=0);selector.bind("<<ComboboxSelected>>",lambda _:manual_changed())
    hint_label=tk.Label(card,textvariable=hint,bg=PANEL,fg=MUTED,wraplength=380,justify="left",anchor="w",font=(FONT,9))
    hint_label.pack(fill="x",padx=12,pady=(5,12))
    buttons=tk.Frame(win.body,bg=BG);buttons.pack(fill="x",padx=16,pady=(4,14))
    result=[]
    def update_combo(key,mods):
        try:
            combo=shortcut_from_key(key,mods)
            if combo is not None:value.set(combo);hint.set("입력 완료 · 등록을 누르세요.");ok.configure(state="normal")
        except ValueError as e:
            value.set("");hint.set(str(e));ok.configure(state="disabled")
    def manual_changed():
        update_combo(key_var.get(),{m for m,v in modifiers.items() if v.get()})
    def change_method():
        if method.get()=="manual":
            manual.pack(before=hint_label,fill="x",padx=12,pady=5)
            manual_changed();selector.focus_set()
        else:
            manual.pack_forget();value.set("");hint.set("예: Alt + 1 또는 F5");ok.configure(state="disabled");field.focus_force()
        # Tk geometry is set explicitly when first centered. Resize after
        # mounting/unmounting the manual controls so the footer stays visible.
        win.update_idletasks()
        win.geometry(f"{win.winfo_reqwidth()}x{win.winfo_reqheight()}")
        win.update_idletasks();center_dialog(win,parent)
    def windows_modifiers():
        import ctypes
        u=ctypes.windll.user32
        return {m for m,keys in (("CTRL",(0x11,)),("ALT",(0x12,)),("SHIFT",(0x10,)),("WIN",(0x5B,0x5C)))
                if any((u.GetKeyState(k)|u.GetAsyncKeyState(k))&0x8000 for k in keys)}
    def press(event):
        if method.get()!="capture":return "break"
        mods=set()
        if event.state&0x4:mods.add("CTRL")
        if event.state&0x1:mods.add("SHIFT")
        if event.state&(0x8|0x20000):mods.add("ALT")
        key=event.keysym
        if os.name=="nt":
            mods.update(windows_modifiers())
            key=KEY_NAMES.get(event.keycode,key) if event.keycode not in MODIFIERS.values() else key
        update_combo(key,mods)
        return "break"
    def accept():
        if value.get():result.append(value.get());win.destroy()
    ok=ttk.Button(buttons,text="등록",style="Accent.TButton",command=accept,state="disabled");ok.pack(side="right")
    ttk.Button(buttons,text="취소",command=win.destroy).pack(side="right",padx=(0,7))
    field.bind("<KeyPress>",press)
    if os.name=="nt":
        # Tk may lose WM_SYSKEYDOWN (Alt+number). Poll only while the local
        # capture field has focus; never install a global keyboard hook.
        import ctypes
        previous=set();poll_job=None
        def poll():
            nonlocal previous,poll_job
            if method.get()=="capture" and win.focus_get()==field:
                u=ctypes.windll.user32
                down={vk for vk in KEY_NAMES if KEY_NAMES[vk] not in MODIFIERS and u.GetAsyncKeyState(vk)&0x8000}
                rising=down-previous
                if len(rising)==1:update_combo(KEY_NAMES[next(iter(rising))],windows_modifiers())
                previous=down
            else:previous=set()
            poll_job=win.after(25,poll)
        def stop_poll(event):
            if event.widget==win and poll_job is not None:win.after_cancel(poll_job)
        win.bind("<Destroy>",stop_poll,add="+")
        poll_job=win.after(25,poll)
    center_dialog(win,parent);win.wait_visibility() if not win.winfo_ismapped() else None;win.grab_set();field.focus_force();parent.wait_window(win)
    return result[0] if result else None

def size_preset_dialog(win,parent,minimum_height,scroll_list):
    """Keep the fixed action rows visible; only the scrollable list may shrink."""
    win.update_idletasks()
    left,top,right,bottom=work_area(parent)
    width=min(max(win.winfo_reqwidth(),480),max(200,right-left-32))
    available=max(160,bottom-top-64)
    height=min(max(win.winfo_reqheight()+16,minimum_height),available)
    # Preserve the complete fixed form/footer even when the list is shortened.
    fixed=win.winfo_reqheight()-scroll_list.winfo_reqheight()+64
    win.minsize(min(width,win.winfo_reqwidth()),min(height,max(minimum_height,fixed)))
    win.geometry(f"{width}x{height}")
    win.update_idletasks()
    center_dialog(win,parent)


def edit_program_preset(parent,store,key=None,record=None):
    """Build a reusable program recipe, independently from the current tablet page."""
    record=record or {"name":"","process":"","buttons":[]}
    rows=copy.deepcopy(record["buttons"]);result=[]
    win=popup(parent);win.title("사용자 프로그램 프리셋");win.transient(parent)
    win.body.columnconfigure(0,weight=1);win.body.rowconfigure(2,weight=1)
    name=tk.StringVar(win,value=record["name"]);process=tk.StringVar(win,value=record["process"])
    button_name=tk.StringVar(win);shortcut=tk.StringVar(win)
    fields=ttk.Frame(win.body);fields.grid(row=0,column=0,sticky="ew",padx=12,pady=(12,6));fields.columnconfigure(1,weight=1)
    ttk.Label(fields,text="프로그램 이름").grid(row=0,column=0,sticky="w",pady=3)
    ttk.Entry(fields,textvariable=name,width=30).grid(row=0,column=1,columnspan=2,sticky="ew",padx=(8,0))
    ttk.Label(fields,text="실행 파일").grid(row=1,column=0,sticky="w",pady=3)
    ttk.Entry(fields,textvariable=process).grid(row=1,column=1,sticky="ew",padx=8)
    def browse():
        path=filedialog.askopenfilename(parent=win,title="프로그램 EXE 선택",filetypes=[("실행 파일","*.exe")])
        if path:
            process.set(Path(path).name)
            if not name.get().strip():name.set(Path(path).stem)
        win.grab_set()
    ttk.Button(fields,text="찾아보기",command=browse).grid(row=1,column=2)
    ttk.Label(win.body,text="등록한 실행 파일이 활성 상태일 때만 단축키가 실행됩니다.",wraplength=445).grid(row=1,column=0,sticky="w",padx=12)
    frame=ttk.Frame(win.body);frame.grid(row=2,column=0,sticky="nsew",padx=12,pady=6);frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
    listing=tk.Listbox(frame,height=7,exportselection=False);listing.grid(row=0,column=0,sticky="nsew")
    scroll=ttk.Scrollbar(frame,orient="vertical",command=listing.yview);scroll.grid(row=0,column=1,sticky="ns");listing.configure(yscrollcommand=scroll.set)
    def current():return listing.curselection()[0] if listing.curselection() else None
    def render(index=None):
        listing.delete(0,"end")
        for i,row in enumerate(rows):listing.insert("end",f'{i+1}. {row["label"]}   ·   {row["shortcut"]}')
        if index is not None:listing.selection_set(index);listing.see(index)
        count.set(f"버튼 {len(rows)}/15 · 앞 9개는 하이브리드에도 적용")
    def select(_=None):
        index=current()
        if index is not None:button_name.set(rows[index]["label"]);shortcut.set(rows[index]["shortcut"])
    listing.bind("<<ListboxSelect>>",select)
    inputs=ttk.Frame(win.body);inputs.grid(row=3,column=0,sticky="ew",padx=12,pady=2);inputs.columnconfigure(1,weight=1)
    ttk.Label(inputs,text="버튼 이름").grid(row=0,column=0,sticky="w",pady=3)
    ttk.Entry(inputs,textvariable=button_name).grid(row=0,column=1,columnspan=2,sticky="ew",padx=(8,0))
    ttk.Label(inputs,text="단축키").grid(row=1,column=0,sticky="w",pady=3)
    ttk.Entry(inputs,textvariable=shortcut).grid(row=1,column=1,sticky="ew",padx=8)
    def capture():
        try:
            value=capture_shortcut(win)
            if value:shortcut.set(value)
        finally:
            if win.winfo_exists():win.grab_set()
    ttk.Button(inputs,text="키 입력",command=capture).grid(row=1,column=2)
    def change(replace=False):
        try:
            index=current()
            if replace and index is None:return messagebox.showwarning("버튼","수정할 버튼을 선택하세요.",parent=win)
            if not replace and len(rows)>=15:raise ValueError("버튼은 최대 15개입니다.")
            # Validate the button without requiring the program name to be entered first.
            clean=store.clean_program("검증","sample.exe",[{"label":button_name.get(),"shortcut":shortcut.get()}])["buttons"][0]
            if replace:rows[index]=clean
            else:rows.append(clean)
            render(index if replace else len(rows)-1)
            button_name.set("");shortcut.set("")
        except ValueError as e:messagebox.showerror("버튼",str(e),parent=win)
    def delete():
        index=current()
        if index is not None:
            rows.pop(index);render();button_name.set("");shortcut.set("")
    def move(delta):
        index=current()
        if index is None or not 0<=index+delta<len(rows):return
        rows[index],rows[index+delta]=rows[index+delta],rows[index];render(index+delta);select()
    commands=ttk.Frame(win.body);commands.grid(row=4,column=0,sticky="ew",padx=12,pady=4)
    for i,(title,fn) in enumerate((("버튼 추가",change),("버튼 수정",lambda:change(True)),("삭제",delete),("↑",lambda:move(-1)),("↓",lambda:move(1)))):
        commands.columnconfigure(i,weight=1)
        ttk.Button(commands,text=title,command=fn).grid(row=0,column=i,sticky="ew",padx=2)
    count=tk.StringVar(win);ttk.Label(win.body,textvariable=count).grid(row=5,column=0,sticky="w",padx=12,pady=(0,4))
    def save():
        try:
            if button_name.get().strip() or shortcut.get().strip():
                # Do not silently discard a new/changed button that has not been applied.
                idx=current()
                if idx is None or button_name.get().strip()!=rows[idx]["label"] or shortcut.get().strip()!=rows[idx]["shortcut"]:
                    return messagebox.showwarning("버튼","입력한 버튼을 추가하거나 수정한 뒤 저장하세요.",parent=win)
            result.append(store.save_program(name.get(),process.get(),rows,key));win.destroy()
        except (ValueError,OSError) as e:messagebox.showerror("프리셋",str(e),parent=win)
    footer=ttk.Frame(win.body);footer.grid(row=6,column=0,sticky="ew",padx=12,pady=(4,12));footer.columnconfigure(0,weight=1);footer.columnconfigure(1,weight=1)
    ttk.Button(footer,text="프리셋 저장",command=save).grid(row=0,column=0,sticky="ew",padx=3,ipady=4)
    ttk.Button(footer,text="취소",command=win.destroy).grid(row=0,column=1,sticky="ew",padx=3,ipady=4)
    render();size_preset_dialog(win,parent,440,listing);win.grab_set();parent.wait_window(win)
    if parent.winfo_exists():parent.grab_set()
    return result[0] if result else None


def choose_program(parent,initialdir=None):
    folder=initialdir or desktop_folder()
    if os.name=="nt":
        try:return windows_choose_file(parent,folder)
        except OSError as e:
            messagebox.showwarning("프로그램 선택",str(e),parent=parent)
            return ""
    return filedialog.askopenfilename(parent=parent,title="실행 파일 또는 바로가기 선택",initialdir=folder,
                                      filetypes=[("프로그램 및 바로가기","*.exe *.lnk"),("실행 파일","*.exe"),("바로가기","*.lnk")])


BG="#101c21"; PANEL="#17282e"; EDGE="#29424a"; TEXT="#eaf6f4"; MUTED="#9eb7ba"; ACCENT="#92dec8"; FONT="Segoe UI"

def installed_apps():
    """Search local shortcut names and registered Windows App Paths without launching apps."""
    if os.name!="nt": return []
    import winreg
    found={p.casefold():(n,p) for n,p in discover_shortcuts()}
    for root in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",0,winreg.KEY_READ|view) as key:
                    for i in range(min(winreg.QueryInfoKey(key)[0],1000)):
                        try:
                            name=winreg.EnumKey(key,i)
                            with winreg.OpenKey(key,name) as sub:
                                value=winreg.QueryValue(sub,None)
                            p=Path(os.path.expandvars(value).strip('"'))
                            if p.is_absolute() and p.suffix.lower()==".exe" and p.is_file():
                                found[str(p).lower()]=(name,str(p))
                        except (OSError,ValueError,TypeError): pass
            except OSError: pass
    return sorted(found.values(),key=lambda e:e[0].lower())

def slot_value(page,mode,index):
    key="hybrid" if mode=="hybrid" else "buttons"
    array=page[key]
    return copy.deepcopy(array[index]) if index<len(array) and array[index] is not None else default_button(index)

def set_slot(page,mode,index,value):
    key="hybrid" if mode=="hybrid" else "buttons"
    a=page[key]
    while len(a)<=index:a.append(None)
    a[index]=copy.deepcopy(value)

def swap_slots(page,mode,first,second):
    a,b=slot_value(page,mode,first),slot_value(page,mode,second)
    set_slot(page,mode,first,b);set_slot(page,mode,second,a)

def choose_button_icon(parent,data_path,initial_key="",initial_tint="",initial_scale="normal",preview_name="",preview_bg="",fallback_key="",initial_glyph=""):
    """Local catalog and live button preview. No network or executable paths."""
    from PIL import ImageTk
    from deskpanel.studio.button_icons import CATALOG,DEFAULT_COLOR,SCALES,LICENSE,icon_image,search_icons
    pref_path=Path(data_path)/"icon-preferences.json"
    try:
        prefs=json.loads(pref_path.read_text(encoding="utf-8"))
        if not isinstance(prefs,dict):prefs={}
    except (OSError,ValueError):prefs={}
    def items(key):
        v=prefs.get(key,[])
        return list(dict.fromkeys(x for x in v if isinstance(x,str) and x in CATALOG))[:len(CATALOG)] if isinstance(v,list) else []
    favorites=items("favorites");recent=items("recent")
    def persist():
        try:
            pref_path.parent.mkdir(parents=True,exist_ok=True)
            tmp=pref_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"favorites":favorites,"recent":recent[:24]}),encoding="utf-8")
            os.replace(tmp,pref_path)
        except OSError:pass
    win=popup(parent);win.title("아이콘 모음");win.transient(parent.winfo_toplevel())
    l,t,r,b=work_area(parent)
    width=min(920,max(600,r-l-36));height=min(626,max(400,b-t-60))
    win.geometry(f"{width}x{height}");win.minsize(min(740,width),min(450,height))
    glyphs={"glyph:"+symbol:(name,symbol) for name,symbol in ICONS if symbol}
    if initial_glyph:glyphs.setdefault("glyph:"+initial_glyph,("기존 아이콘",initial_glyph))
    selected="glyph:"+initial_glyph if initial_glyph else initial_key if initial_key in CATALOG else "";tint=initial_tint or "";scale=initial_scale if initial_scale in SCALES else "normal"
    result=None;page=0;photos=[];preview_photo=None;cols=6;rows=3;resize_job=None
    def label(where,text="",size=10,color=TEXT,bg=BG,**kwargs):
        return tk.Label(where,text=text,font=(FONT,size),fg=color,bg=bg,**kwargs)
    def button(where,text,cmd,primary=False,**kwargs):
        return action_button(where,text,cmd,primary,**kwargs)
    heading=tk.Frame(win.body,bg=BG);heading.pack(fill="x",padx=16,pady=(12,7))
    search=tk.Frame(win.body,bg="#20343a",highlightthickness=1,highlightbackground=EDGE);search.pack(fill="x",padx=16,pady=(0,8))
    label(search,"검색",10,MUTED,"#20343a").pack(side="left",padx=10)
    query=tk.StringVar();entry=tk.Entry(search,textvariable=query,bg="#20343a",fg=TEXT,insertbackground=ACCENT,selectbackground="#31564e",relief="flat",borderwidth=0,font=(FONT,11))
    entry.pack(side="left",fill="x",expand=True,ipady=7)
    button(search,"지우기",lambda:query.set(""),padx=6,pady=3).pack(side="right",padx=4)
    cat=tk.StringVar(value="문자" if initial_glyph else "전체")
    tabs=tk.Frame(win.body,bg=BG);tabs.pack(fill="x",padx=16,pady=(0,7))
    categories=["전체"]+list(dict.fromkeys(x[1] for x in CATALOG.values()))+["문자","즐겨찾기","최근 사용"]
    tab_short={"업무·파일":"업무·파일","인터넷·통신":"통신","개발·편집":"개발","게임·기타":"게임"}
    tab_buttons={}
    def choose_category(c):
        cat.set(c);filter_changed()
    for c in categories:
        tab=button(tabs,tab_short.get(c,c),lambda c=c:choose_category(c),padx=5,pady=5,font=(FONT,9))
        tab.pack(side="left",fill="x",expand=True,padx=(0,3));tab_buttons[c]=tab
    body=tk.Frame(win.body,bg=BG);body.pack(fill="both",expand=True,padx=16,pady=(0,6))
    body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=0,minsize=205);body.rowconfigure(0,weight=1)
    left=tk.Frame(body,bg=BG);left.grid(row=0,column=0,sticky="nsew",padx=(0,10));left.rowconfigure(0,weight=1);left.columnconfigure(0,weight=1)
    grid=tk.Frame(left,bg=BG);grid.grid(row=0,column=0,sticky="nsew")
    # The grid's own dimensions change with the window, not with its children.
    grid.grid_propagate(False)
    nav=tk.Frame(left,bg=BG);nav.grid(row=1,column=0,pady=(5,0))
    prev=button(nav,"‹ 이전",lambda:move(-1),padx=9,pady=3);prev.pack(side="left")
    page_label=tk.StringVar();label(nav,textvariable=page_label,bg=BG,color=MUTED,width=9).pack(side="left")
    nxt=button(nav,"다음 ›",lambda:move(1),padx=9,pady=3);nxt.pack(side="left")
    side=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE,width=205)
    side.grid(row=0,column=1,sticky="nsew");side.pack_propagate(False)
    top=tk.Frame(side,bg=PANEL);top.pack(fill="x",padx=10,pady=(9,5))
    label(top,"미리보기",10,MUTED,PANEL).pack(side="left")
    fav=button(top,"☆ 즐겨찾기",lambda:toggle_favorite(),padx=4,pady=3,font=(FONT,9));fav.pack(side="right")
    actual_bg=preview_bg or "#20373d"
    try:
        rgb=tuple(int(actual_bg[i:i+2],16) for i in (1,3,5));fg="#102024" if sum(v*f for v,f in zip(rgb,(.299,.587,.114)))>150 else TEXT
    except ValueError:actual_bg="#20373d";fg=TEXT
    sample=tk.Label(side,text=preview_name or "아이콘 선택",bg=actual_bg,fg=fg,font=(FONT,10),compound="top",wraplength=170,justify="center",highlightthickness=1,highlightbackground=EDGE)
    sample.pack(fill="both",expand=True,padx=10,pady=(0,6),ipady=8)
    chosen=tk.StringVar();label(side,textvariable=chosen,bg=PANEL,color=MUTED,wraplength=180).pack(fill="x",padx=8,pady=(0,4))
    label(side,"아이콘 색상",9,MUTED,PANEL).pack(anchor="w",padx=10)
    swatches=tk.Frame(side,bg=PANEL);swatches.pack(fill="x",padx=10,pady=(3,3))
    for c in ("#92dec8","#ffffff","#b5ef86","#60a5fa","#eebd55","#f87171"):
        tk.Button(swatches,bg=c,activebackground=c,width=2,relief="flat",borderwidth=0,highlightthickness=1,highlightbackground=EDGE,command=lambda c=c:set_tint(c),cursor="hand2").pack(side="left",expand=True,fill="x",padx=1,ipady=3)
    color_row=tk.Frame(side,bg=PANEL);color_row.pack(fill="x",padx=10,pady=(1,4))
    tint_var=tk.StringVar(value=tint or DEFAULT_COLOR)
    hex_entry=tk.Entry(color_row,textvariable=tint_var,width=9,bg="#20343a",fg=TEXT,insertbackground=ACCENT,relief="flat",font=(FONT,10))
    hex_entry.pack(side="left",fill="x",expand=True,ipady=4)
    def apply_hex(_=None):
        import re
        raw=tint_var.get().strip()
        if re.fullmatch(r"#[0-9a-fA-F]{6}",raw):
            if raw.lower()!=(tint or DEFAULT_COLOR):set_tint(raw.lower())
        else:tint_var.set(tint or DEFAULT_COLOR)
    hex_entry.bind("<Return>",apply_hex);hex_entry.bind("<FocusOut>",apply_hex)
    button(color_row,"직접",lambda:custom_tint(),font=(FONT,9),padx=4,pady=2).pack(side="left",padx=2)
    button(color_row,"기본",lambda:set_tint(""),font=(FONT,9),padx=4,pady=2).pack(side="left")
    label(side,"아이콘 크기",9,MUTED,PANEL).pack(anchor="w",padx=10)
    size_row=tk.Frame(side,bg=PANEL);size_row.pack(fill="x",padx=10,pady=(3,10));size_buttons={}
    def select_size(s):
        nonlocal scale
        scale=s;update_selection()
    for k,n in (("small","작게"),("normal","보통"),("large","크게")):
        btn=button(size_row,n,lambda k=k:select_size(k),padx=3,pady=3,font=(FONT,9))
        btn.pack(side="left",fill="x",expand=True,padx=1);size_buttons[k]=btn
    bottom=tk.Frame(win.body,bg=BG);bottom.pack(fill="x",padx=16,pady=(2,12))
    def choose(auto=False):
        nonlocal result
        if not selected and not auto:return
        if not auto and selected in CATALOG:recent[:]=[selected]+[x for x in recent if x!=selected];persist()
        if not auto and selected in glyphs:result=("glyph",glyphs[selected][1],"","normal")
        else:result=("auto" if auto else "library","" if auto else selected,tint,scale)
        win.destroy()
    def show_license():
        dialog=popup(win);dialog.title("아이콘 라이선스 · Lucide / Feather");dialog.geometry("640x440");dialog.transient(win)
        label(dialog.body,"아이콘 라이선스",14).pack(anchor="w",padx=12,pady=8)
        content=scrolledtext.ScrolledText(dialog.body,wrap="word",font=(FONT,10));content.pack(fill="both",expand=True,padx=10,pady=(0,8))
        content.insert("1.0",LICENSE);content.configure(state="disabled")
        def close():dialog.destroy();win.grab_set()
        dialog.protocol("WM_DELETE_WINDOW",close);dialog.bind("<Escape>",lambda _:close());button(dialog.body,"닫기",close,True).pack(pady=(0,10))
        dialog.grab_set()
    button(bottom,"라이선스",show_license,padx=8).pack(side="left")
    confirm=button(bottom,"선택 적용",choose,True);confirm.pack(side="right")
    button(bottom,"취소",win.destroy).pack(side="right",padx=6)
    button(bottom,"자동 아이콘",lambda:choose(True)).pack(side="right")
    def matching():
        c=cat.get()
        if c=="문자":return [k for k,(name,symbol) in glyphs.items() if query.get().strip().lower() in (name+" "+symbol).lower()]
        found=search_icons(query.get(),"" if c in ("전체","즐겨찾기","최근 사용") else c)
        if c=="즐겨찾기":return [k for k in favorites if k in found]
        if c=="최근 사용":return [k for k in recent if k in found]
        return found
    def update_selection():
        nonlocal preview_photo
        chosen.set(glyphs[selected][0] if selected in glyphs else CATALOG[selected][0] if selected else "자동 아이콘")
        fav.configure(text="★ 즐겨찾기" if selected in favorites else "☆ 즐겨찾기",state="normal" if selected in CATALOG else "disabled")
        confirm.configure(state="normal" if selected else "disabled")
        key=selected or fallback_key
        if key in glyphs:
            preview_photo=None;sample.configure(image="",text=glyphs[key][1]+"\n"+(preview_name or glyphs[key][0]))
        elif key in CATALOG:
            preview_photo=ImageTk.PhotoImage(icon_image(key,tint or ("#102024" if fg=="#102024" else DEFAULT_COLOR),round(42*SCALES[scale])),master=win)
            sample.configure(image=preview_photo,text=preview_name or CATALOG[key][0])
        else:preview_photo=None;sample.configure(image="",text=preview_name or "아이콘 선택")
        for k,btn in size_buttons.items():btn.configure(state="disabled" if selected in glyphs else "normal",bg="#31564e" if k==scale else "#20343a",highlightbackground=ACCENT if k==scale else EDGE)
        for k,btn in tab_buttons.items():btn.configure(bg="#31564e" if k==cat.get() else "#20343a",highlightbackground=ACCENT if k==cat.get() else EDGE)
    def draw():
        nonlocal page,photos
        size=cols*rows;found=matching();total=max(1,(len(found)+size-1)//size);page=max(0,min(page,total-1))
        for w in grid.winfo_children():w.destroy()
        photos=[]
        for i,key in enumerate(found[page*size:page*size+size]):
            if key in glyphs:
                title=glyphs[key][1]+"\n"+glyphs[key][0];ph=""
            else:
                title=CATALOG[key][0];ph=ImageTk.PhotoImage(icon_image(key,tint or DEFAULT_COLOR,27),master=win);photos.append(ph)
            active=selected==key;bg="#31564e" if active else "#1a2d33"
            item=button(grid,title,lambda k=key:select(k),image=ph,compound="top",wraplength=78,bg=bg,fg=TEXT,highlightbackground=ACCENT if active else EDGE,highlightthickness=2 if active else 1,padx=2,pady=4,font=(FONT,9))
            item.grid(row=i//cols,column=i%cols,sticky="nsew",padx=2,pady=2)
            item.bind("<Enter>",lambda _,w=item:w.configure(bg="#29484b"))
            item.bind("<Leave>",lambda _,w=item,c=bg:w.configure(bg=c))
        if not found:label(grid,"검색 결과 없음",10,MUTED).grid(row=0,column=0,columnspan=cols)
        page_label.set(f"{page+1} / {total}");prev.configure(state="normal" if page>0 else "disabled");nxt.configure(state="normal" if page+1<total else "disabled")
        update_selection()
    def resize():
        nonlocal cols,rows,page,resize_job
        resize_job=None
        nc=max(3,min(10,grid.winfo_width()//88));nr=max(2,min(6,grid.winfo_height()//76))
        if (nc,nr)!=(cols,rows):
            first=page*cols*rows
            for i in range(10):grid.columnconfigure(i,weight=0,uniform="");grid.rowconfigure(i,weight=0,uniform="")
            cols,rows=nc,nr;page=first//(cols*rows)
            for i in range(cols):grid.columnconfigure(i,weight=1,uniform="iconcol")
            for i in range(rows):grid.rowconfigure(i,weight=1,uniform="iconrow")
            draw()
    def schedule_resize(_=None):
        nonlocal resize_job
        if resize_job is not None:win.after_cancel(resize_job)
        resize_job=win.after(80,resize)
    for i in range(cols):grid.columnconfigure(i,weight=1,uniform="iconcol")
    for i in range(rows):grid.rowconfigure(i,weight=1,uniform="iconrow")
    grid.bind("<Configure>",schedule_resize)
    def cancel_resize(event):
        if event.widget is win and resize_job is not None:
            try:win.after_cancel(resize_job)
            except tk.TclError:pass
    win.bind("<Destroy>",cancel_resize,add="+")
    def select(key):
        nonlocal selected
        selected=key;draw()
    def move(delta):
        nonlocal page
        page+=delta;draw()
    def filter_changed(*_):
        nonlocal page
        page=0;draw()
    def set_tint(value):
        nonlocal tint
        tint=value;tint_var.set(tint or DEFAULT_COLOR);draw()
    def custom_tint():
        _,value=colorchooser.askcolor(tint or DEFAULT_COLOR,parent=win)
        if value:set_tint(value.lower())
    def toggle_favorite():
        if not selected:return
        if selected in favorites:favorites.remove(selected)
        else:favorites.append(selected)
        persist();draw()
    query.trace_add("write",filter_changed);draw();win.protocol("WM_DELETE_WINDOW",win.destroy);win.bind("<Escape>",lambda _:win.destroy())
    win.update_idletasks();center_dialog(win,parent);win.grab_set();entry.focus_set();parent.wait_window(win)
    return result


def choose_website(parent):
    """Local registration only. No website navigation or network request during editing."""
    win=popup(parent);win.title("웹사이트 등록")
    if parent.winfo_toplevel().winfo_viewable():win.transient(parent.winfo_toplevel())
    win.resizable(False,False)
    result=[]
    browser_options={"기본 브라우저":"default",**{BROWSERS[k][0]:k for k in installed_browsers()}}
    name=tk.StringVar();url=tk.StringVar();browser=tk.StringVar(value="기본 브라우저");mode=tk.StringVar(value="새 탭")
    form=tk.Frame(win.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    form.pack(fill="both",expand=True,padx=16,pady=(14,7));form.columnconfigure((0,1),weight=1)
    def label(text,row,column=0,span=1,bold=False,color=TEXT):
        tk.Label(form,text=text,bg=PANEL,fg=color,font=(FONT,10,"bold" if bold else "normal"),anchor="w",justify="left",wraplength=410).grid(row=row,column=column,columnspan=span,sticky="ew",padx=12,pady=(7,3))
    label("실행할 웹사이트",0,span=2,bold=True)
    label("버튼 이름",1,span=2)
    ttk.Entry(form,textvariable=name,width=45).grid(row=2,column=0,columnspan=2,sticky="ew",padx=12,ipady=3)
    label("웹사이트 주소",3,span=2)
    address_entry=ttk.Entry(form,textvariable=url,width=45);address_entry.grid(row=4,column=0,columnspan=2,sticky="ew",padx=12,ipady=3);address_entry.focus_set()
    label("브라우저",5);label("열기 방식",5,column=1)
    RoundedCombobox(form,textvariable=browser,values=list(browser_options),state="readonly",width=18).grid(row=6,column=0,sticky="ew",padx=(12,5))
    modes=ttk.Frame(form);modes.grid(row=6,column=1,sticky="ew",padx=(5,12))
    for v in ("새 탭","새 창"):ttk.Radiobutton(modes,text=v,value=v,variable=mode).pack(side="left",padx=4)
    label("예: https://www.youtube.com\n설치된 브라우저만 표시됩니다. 파비콘은 등록 후 자동 조회합니다.\n기본 브라우저가 지원되지 않으면 새 창은 브라우저를 직접 선택하세요.",7,span=2,color=MUTED)
    def accept():
        try:
            data=website_fields({"url":url.get().strip(),"browser":browser_options[browser.get()],"open_mode":"window" if mode.get()=="새 창" else "tab"})
            if data["browser"]=="default" and data["open_mode"]=="window" and default_browser() is None:
                raise ValueError("새 창을 지원하는 설치 브라우저를 직접 선택하세요.")
            from urllib.parse import urlsplit
            label=name.get().strip() or urlsplit(data["url"]).hostname
            result.append((label[:35],data));win.destroy()
        except (ValueError,KeyError) as e:messagebox.showwarning("웹사이트 등록",str(e),parent=win)
    footer=tk.Frame(win.body,bg=BG);footer.pack(fill="x",padx=16,pady=(4,14))
    ttk.Button(footer,text="등록",style="Accent.TButton",command=accept).pack(side="right")
    ttk.Button(footer,text="취소",command=win.destroy).pack(side="right",padx=(0,7))
    win.protocol("WM_DELETE_WINDOW",win.destroy);center_dialog(win,parent);win.grab_set();parent.wait_window(win)
    return result[0] if result else None


def review_import(parent, additions):
    """Disclose exact executable paths, options and keys before registration."""
    if not additions:return True
    result=False
    win=popup(parent);win.title("프로필 동작 복원 확인")
    if parent.winfo_toplevel().winfo_viewable():win.transient(parent.winfo_toplevel())
    win.geometry("720x470")
    card=tk.Frame(win.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
    card.pack(fill="both",expand=True,padx=16,pady=(14,7))
    head=tk.Frame(card,bg=PANEL);head.pack(fill="x",padx=12,pady=(12,5))
    tk.Label(head,text="확인 필요",bg="#3b3025",fg="#f0c48b",font=(FONT,9,"bold"),padx=8,pady=4).pack(side="left")
    tk.Label(head,text=f"새 사용자 동작 {len(additions)}개를 등록합니다.",bg=PANEL,fg=TEXT,font=(FONT,12,"bold")).pack(side="left",padx=8)
    tk.Label(card,text="실행 파일과 아래 세부 정보를 확인하세요. 등록 시 동작을 실행하지 않습니다.",
             bg=PANEL,fg=MUTED,font=(FONT,10),anchor="w",justify="left",wraplength=620).pack(fill="x",padx=12,pady=(0,8))
    view=scrolledtext.ScrolledText(card,wrap="word",height=12,bg=FIELD,fg=TEXT,font=(FONT,10))
    view.pack(fill="both",expand=True,padx=12,pady=(0,12))
    view.tag_configure("name",font=(FONT,11,"bold"),foreground=ACCENT)
    from deskpanel.control.service import KEYS
    rev={v:k for k,v in KEYS.items()}
    for a in additions:
        view.insert("end",a["label"]+"\n","name")
        if a["kind"]=="app":
            view.insert("end","  실행 파일: "+a["path"]+"\n  옵션: "+(a.get("arguments") or "(없음)")+"\n  시작 위치: "+(a.get("cwd") or "(기본)")+"\n")
        elif a["kind"]=="website":
            view.insert("end","  웹사이트: "+a["url"]+"\n  브라우저: "+(BROWSERS[a["browser"]][0] if a["browser"] in BROWSERS else "기본 브라우저")+" / "+("새 창" if a["open_mode"]=="window" else "새 탭")+"\n")
        elif a["kind"] in ("file","folder","app_close"):
            view.insert("end","  "+{"file":"파일 열기","folder":"폴더 열기","app_close":"프로그램 닫기"}[a["kind"]]+": "+a["path"]+"\n")
        else:
            if a.get("target_process"):view.insert("end","  대상 프로그램: "+a["target_process"]+"\n")
            view.insert("end","  단축키: "+"+".join(rev[k] for k in a["keys"])+"\n")
        view.insert("end","\n")
    view.configure(state="disabled")
    def finish(value):
        nonlocal result
        result=value;win.destroy()
    footer=tk.Frame(win.body,bg=BG);footer.pack(fill="x",padx=16,pady=(4,14))
    ttk.Button(footer,text="확인 및 등록",style="Accent.TButton",command=lambda:finish(True)).pack(side="right")
    cancel=ttk.Button(footer,text="취소",command=lambda:finish(False));cancel.pack(side="right",padx=(0,7))
    win.protocol("WM_DELETE_WINDOW",lambda:finish(False))
    center_dialog(win,parent);win.grab_set();cancel.focus_set();parent.wait_window(win)
    return result


def preview_metric_rows(snapshot):
    """The same selected GPU list as the app; never substitute demo readings."""
    data=snapshot or {}
    cpu=data.get("cpu") or {};ram=data.get("memory") or {}
    adapters=list(enumerate(data.get("gpus") or []))
    selected=data.get("gpu_display_ids")
    if selected:
        visible=[(i,g) for i,g in adapters if g.get("id") in selected]
        if visible:adapters=visible
    rows=[("CPU",cpu.get("usage_pct"),cpu.get("temp_c"),True)]
    total=len(data.get("gpus") or [])
    for i,g in adapters:
        vendor={"amd":"AMD","nvidia":"NVIDIA","intel":"Intel"}.get(str(g.get("vendor","")).lower(),"")
        if not vendor:
            name=str(g.get("name","")).lower()
            vendor="AMD" if "amd" in name or "radeon" in name else "NVIDIA" if "nvidia" in name or "geforce" in name else "Intel" if "intel" in name else ""
        name="GPU" if total<=1 else f"GPU {i}"+(" · "+vendor if vendor else "")
        rows.append((name,g.get("usage_pct"),g.get("temp_c"),True))
    if not adapters:rows.append(("GPU",None,None,True))
    rows.append(("RAM",ram.get("usage_pct"),None,False))
    return rows


def build_editor(parent,layouts,control,devices,show_control,metrics=lambda:None,active=lambda:True):
    configure_theme(parent)
    outer=tk.Frame(parent,bg=BG)
    outer.columnconfigure(0,weight=1);outer.rowconfigure(2,weight=1)
    def label(p,t="",size=10,color=TEXT,bg=BG,**kw):
        return tk.Label(p,text=t,font=(FONT,size),fg=color,bg=bg,**kw)
    def btn(p,t,fn,primary=False):
        return action_button(p,t,fn,primary,padx=7,pady=4,font=(FONT,9))
    header=tk.Frame(outer,bg=BG);header.grid(row=0,column=0,sticky="ew",pady=(0,8))
    label(header,"기기별 버튼 편집",17).pack(side="left")
    auto_profile_var=tk.BooleanVar(value=True)
    def toggle_auto_profile():
        data["auto_profile"]=bool(auto_profile_var.get());mark()
    ttk.Checkbutton(header,text="자동 프로필 전환",variable=auto_profile_var,command=toggle_auto_profile).pack(side="left",padx=(12,4))
    note=tk.StringVar(value="저장 시 페어링된 앱으로 자동 동기화")
    label(header,color=MUTED,textvariable=note).pack(side="right")
    bar=tk.Frame(outer,bg=BG);bar.grid(row=1,column=0,sticky="ew",pady=(0,8))
    device=tk.StringVar();mode=tk.StringVar(value="hybrid");page_index=0;revision=0;data=default_layout();current_id="";dirty=False;selected=0
    records=[];actions={};action_rows={};grid_buttons=[];drag_start=None;form_loading=False;photos=[];saved_form=None;icon_state=();bulk_running=False
    picker=RoundedCombobox(bar,textvariable=device,state="readonly",width=26);picker.pack(side="left",padx=(0,5))
    page_var=tk.StringVar();page_pick=RoundedCombobox(bar,textvariable=page_var,state="readonly",width=16);page_pick.pack(side="left",padx=4)
    for key,label_text in (("pet","펫"),("hybrid","하이브리드"),("control","컨트롤")):
        tk.Radiobutton(bar,text=label_text,value=key,variable=mode,command=lambda:change_mode(),bg="#20343a",fg=TEXT,
                       activebackground="#29484b",activeforeground=ACCENT,selectcolor="#31564e",indicatoron=False,padx=6,pady=4,relief="flat",borderwidth=0,highlightthickness=1,highlightbackground=EDGE).pack(side="left",padx=2)
    btn(bar,"기기 새로고침",lambda:refresh_devices()).pack(side="right")
    body=tk.Frame(outer,bg=BG);body.grid(row=2,column=0,sticky="nsew")
    body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=0,minsize=340);body.rowconfigure(0,weight=1)
    preview=tk.Frame(body,bg="#080e10",highlightthickness=1,highlightbackground=EDGE);preview.grid(row=0,column=0,sticky="nsew",padx=(0,8))
    inspector_host=tk.Frame(body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE);inspector_host.grid(row=0,column=1,sticky="nsew")
    inspector_host.columnconfigure(0,weight=1);inspector_host.rowconfigure(0,weight=1)
    inspector_canvas=tk.Canvas(inspector_host,bg=PANEL,width=320,height=1,borderwidth=0,highlightthickness=0,yscrollincrement=16)
    inspector_canvas.grid(row=0,column=0,sticky="nsew")
    inspector_scroll=ttk.Scrollbar(inspector_host,orient="vertical",command=inspector_canvas.yview)
    inspector_scroll.grid(row=0,column=1,sticky="ns");inspector_canvas.configure(yscrollcommand=inspector_scroll.set)
    inspector=tk.Frame(inspector_canvas,bg=PANEL);inspector_id=inspector_canvas.create_window(0,0,window=inspector,anchor="nw")
    def inspector_size(_=None):
        inspector_canvas.configure(scrollregion=inspector_canvas.bbox("all"))
    inspector.bind("<Configure>",inspector_size)
    inspector_canvas.bind("<Configure>",lambda e:inspector_canvas.itemconfigure(inspector_id,width=e.width))
    wheel_remainder=0
    def inspector_wheel(event):
        # Widget bindings run before ttk's class bindings. Route wheel events
        # from every editor child (including a closed combo) to the canvas.
        nonlocal wheel_remainder
        if not active() or not inspector_canvas.winfo_viewable():return "break"
        if getattr(event,"num",None) in (4,5):
            steps=1 if event.num==4 else -1
        else:
            delta=int(getattr(event,"delta",0))
            if wheel_remainder and delta*wheel_remainder<0:wheel_remainder=0
            wheel_remainder+=delta
            steps=int(wheel_remainder/120)
            wheel_remainder-=steps*120
        if steps and inspector_canvas.yview()!=(0.0,1.0):
            inspector_canvas.yview_scroll(-steps*3,"units")
        return "break"
    def bind_inspector_wheel(widget):
        for sequence in ("<MouseWheel>","<Button-4>","<Button-5>"):
            widget.bind(sequence,inspector_wheel)
        for child in widget.winfo_children():bind_inspector_wheel(child)
    label(inspector,"버튼 편집",15,bg=PANEL).pack(anchor="w",padx=12,pady=(10,5))
    sample_host=tk.Frame(inspector,bg=PANEL,width=88,height=88);sample_host.pack(pady=(2,7));sample_host.pack_propagate(False)
    sample=tk.Label(sample_host,bg="#20373d",fg=TEXT,font=(FONT,9),wraplength=83,justify="center",highlightthickness=1,highlightbackground=EDGE)
    sample.pack(fill="both",expand=True)
    name=tk.StringVar();ttk.Entry(inspector,textvariable=name,justify="center").pack(fill="x",padx=10,pady=(0,8))
    tab_bar=tk.Frame(inspector,bg="#20343a");tab_bar.pack(fill="x",padx=10,pady=(0,8))
    tab_frames={k:tk.Frame(inspector,bg=PANEL) for k in ("동작","디자인")}
    tab_buttons={};current_tab=None;tab_scroll_job=None
    def show_tab(tab):
        nonlocal current_tab,tab_scroll_job
        if tab==current_tab:return
        previous=current_tab;current_tab=tab
        if previous is not None:tab_frames[previous].pack_forget()
        tab_frames[tab].pack(fill="x",padx=10,pady=(0,7))
        for key in tab_frames if previous is None else (previous,tab):
            tab_buttons[key].configure(bg="#31564e" if key==tab else "#20343a",fg=ACCENT if key==tab else MUTED,highlightbackground=EDGE)
        if tab_scroll_job is not None:inspector.after_cancel(tab_scroll_job)
        def reset_scroll():
            nonlocal tab_scroll_job
            tab_scroll_job=None;inspector_size();inspector_canvas.yview_moveto(0)
        tab_scroll_job=inspector.after_idle(reset_scroll)
    for key in tab_frames:
        b=btn(tab_bar,key,lambda key=key:show_tab(key));b.pack(side="left",fill="x",expand=True,padx=2,pady=2);tab_buttons[key]=b
    action_tab=tab_frames["동작"];design_tab=tab_frames["디자인"]
    glyph=tk.StringVar(value="◇");icon_mode="auto";icon_choice=tk.StringVar();icon_key="";icon_tint="";icon_scale="normal"
    image="";color="";img_label=tk.StringVar(value="기본");color_label=tk.StringVar(value="기본")
    tiles=tk.Frame(design_tab,bg=PANEL);tiles.pack(fill="x",pady=(0,3))
    from PIL import ImageTk
    for i,(title,key,fn) in enumerate((("아이콘 모음","layout-grid",lambda:open_icon_gallery()),("PNG/GIF","image",lambda:choose_image()))):
        b=btn(tiles,title,fn);b._deskpanel_photo=ImageTk.PhotoImage(icon_image(key,ACCENT,20),master=outer)
        b.configure(compound="top",image=b._deskpanel_photo)
        b.pack(side="left",fill="x",expand=True,padx=(0,3) if i==0 else (3,0),ipady=4)
    status_row=tk.Frame(design_tab,bg=PANEL);status_row.pack(fill="x",pady=(0,4))
    label(status_row,textvariable=icon_choice,color=MUTED,bg=PANEL,anchor="w").pack(side="left",fill="x",expand=True)
    label(status_row,textvariable=img_label,color=MUTED,bg=PANEL).pack(side="left",padx=3)
    btn(status_row,"제거",lambda:clear_image()).pack(side="right")
    def refresh_icon_choice():
        if icon_mode=="library" and icon_key in CATALOG:icon_choice.set(CATALOG[icon_key][0])
        elif icon_mode=="glyph":icon_choice.set(next((n for n,s in ICONS if s==glyph.get()),"기존 아이콘")+"  "+glyph.get())
        else:icon_choice.set("자동 아이콘")
    def open_icon_gallery():
        nonlocal icon_mode,icon_key,icon_tint,icon_scale,image
        v=draft_button();ids=v.get("ids") or [];fallback=action_icon(v,action_rows.get(ids[0],{}) if ids else {})
        picked=choose_button_icon(outer,control.path.parent,icon_key,icon_tint,icon_scale,name.get(),color,fallback,initial_glyph=glyph.get() if icon_mode=="glyph" else "")
        if not picked:return
        icon_mode,icon_key,icon_tint,icon_scale=picked;image=""
        if icon_mode=="glyph":glyph.set(icon_key);icon_key=""
        refresh_icon_choice()
        img_label.set("기본");apply_visual()

    action_header=tk.Frame(action_tab,bg=PANEL);action_header.pack(fill="x",pady=(0,5))
    label(action_header,"실행 동작",color=TEXT,bg=PANEL).pack(side="left")
    action_count_text=tk.StringVar(value="1 / 5")
    label(action_header,textvariable=action_count_text,color=MUTED,bg=PANEL).pack(side="right")
    action_list=tk.Frame(action_tab,bg=PANEL);action_list.pack(fill="x",pady=(0,4))
    action_list.columnconfigure(0,weight=1)
    combos=[];action_frames=[];action_count=1
    for i in range(5):
        row=tk.Frame(action_list,bg=PANEL);row.grid(row=i,column=0,sticky="ew",pady=1)
        row.columnconfigure(1,weight=1)
        label(row,str(i+1),color=MUTED,bg=PANEL).grid(row=0,column=0,padx=(0,5))
        c=RoundedCombobox(row,state="readonly",width=12);c.grid(row=0,column=1,sticky="ew")
        if i:btn(row,"−",lambda j=i:remove_action(j)).grid(row=0,column=2,padx=(4,0))
        combos.append(c);action_frames.append(row)
    add_action_btn=btn(action_tab,"+ 실행 동작 추가",lambda:add_action());add_action_btn.pack(fill="x",pady=(1,5))
    def set_action_count(count):
        nonlocal action_count
        action_count=max(1,min(5,count))
        for i,row in enumerate(action_frames):
            if i<action_count:row.grid()
            else:row.grid_remove();combos[i].set("")
        add_action_btn.configure(state="normal" if action_count<5 else "disabled")
        action_count_text.set(f"{action_count} / 5")
    def add_action():
        if action_count<5:
            set_action_count(action_count+1)
    def remove_action(i):
        if not 0<i<action_count:return
        # Compact the remaining actions without changing execution order.
        for j in range(i,action_count-1):combos[j].set(combos[j+1].get())
        set_action_count(action_count-1)
    def has_open_action_row():
        return any(not c.get() for c in combos[1:action_count])
    set_action_count(1)
    tk.Frame(action_tab,bg=EDGE,height=1).pack(fill="x",pady=(6,7))
    label(action_tab,"길게 누르기",color=MUTED,bg=PANEL).pack(anchor="w",pady=(0,4))
    hold_row=tk.Frame(action_tab,bg=PANEL);hold_row.pack(fill="x")
    hold_pick=RoundedCombobox(hold_row,state="readonly",width=12);hold_pick.pack(side="left",fill="x",expand=True,padx=(0,5))
    btn(hold_row,"수동 지정",lambda:register_close()).pack(side="right")
    tk.Frame(action_tab,bg=EDGE,height=1).pack(fill="x",pady=(9,7))
    register_menu=tk.Menu(action_tab,tearoff=False,bg="#20343a",fg=TEXT,activebackground="#31564e",activeforeground=TEXT,relief="flat",borderwidth=1,font=(FONT,10))
    for title,fn in (("프로그램 등록",lambda:register_direct()),("앱 이름 검색",lambda:register_app()),("단축키 등록",lambda:register_shortcut()),("웹사이트 등록",lambda:register_website()),("파일 등록",lambda:register_local("file")),("폴더 등록",lambda:register_local("folder"))):
        register_menu.add_command(label=title,command=fn)
    register_menu.add_separator()
    register_menu.add_command(label="아이콘 일괄 적용",command=lambda:bulk_icons())
    def show_register_menu():
        try:register_menu.tk_popup(register_btn.winfo_rootx(),register_btn.winfo_rooty()+register_btn.winfo_height())
        finally:register_menu.grab_release()
    register_btn=btn(action_tab,"+ 새 동작 등록  ▾",show_register_menu);register_btn.pack(fill="x")
    colors=tk.Frame(design_tab,bg=PANEL);colors.pack(fill="x",pady=(4,6))
    btn(colors,"배경색",lambda:choose_color()).pack(side="left")
    btn(colors,"기본",lambda:clear_color()).pack(side="right")
    color_swatch=tk.Button(colors,command=lambda:choose_color(),bg="#20373d",activebackground="#20373d",width=2,relief="flat",borderwidth=0,highlightthickness=1,highlightbackground=EDGE,cursor="hand2")
    color_swatch.pack(side="right",padx=4,ipady=2)
    label(colors,color=MUTED,bg=PANEL,textvariable=color_label).pack(side="right",padx=2)
    tk.Frame(design_tab,bg=EDGE,height=1).pack(fill="x",pady=(2,7))
    label(design_tab,"아이콘 색상",color=MUTED,bg=PANEL).pack(anchor="w")
    swatches=tk.Frame(design_tab,bg=PANEL);swatches.pack(fill="x",pady=(5,7))
    tint_buttons={}
    for c in ("#92dec8","#ffffff","#b5ef86","#60a5fa","#eebd55","#f87171"):
        b=tk.Button(swatches,bg=c,activebackground=c,command=lambda c=c:change_tint(c),width=1,relief="flat",borderwidth=0,highlightthickness=2,highlightbackground=EDGE,cursor="hand2")
        b.pack(side="left",fill="x",expand=True,padx=2,ipady=5);tint_buttons[c]=b
    custom_tint_btn=btn(swatches,"+",lambda:custom_icon_tint());custom_tint_btn.pack(side="right",padx=(3,0))
    reset_tint_btn=btn(design_tab,"아이콘 색상 기본",lambda:change_tint(""));reset_tint_btn.pack(anchor="e",pady=(0,4))
    label(design_tab,"아이콘 크기",color=MUTED,bg=PANEL).pack(anchor="w",pady=(1,4))
    scales=tk.Frame(design_tab,bg=PANEL);scales.pack(fill="x")
    scale_buttons={}
    for k,t in (("small","작게"),("normal","보통"),("large","크게")):
        b=btn(scales,t,lambda k=k:change_scale(k));b.pack(side="left",fill="x",expand=True,padx=1);scale_buttons[k]=b
    # Keep the common controls visible regardless of content height/scroll position.
    edit_actions=tk.Frame(inspector_host,bg=PANEL);edit_actions.grid(row=1,column=0,columnspan=2,sticky="ew",padx=10,pady=(5,8))
    tk.Frame(edit_actions,bg=EDGE,height=1).pack(fill="x",pady=(0,7))
    buttons=tk.Frame(edit_actions,bg=PANEL);buttons.pack(fill="x")
    btn(buttons,"초기화",lambda:reset_slot()).pack(side="left")
    btn(buttons,"비우기",lambda:empty_slot()).pack(side="left",padx=4)
    btn(buttons,"적용",lambda:apply_button(),True).pack(side="left",fill="x",expand=True)
    show_tab("동작")
    bind_inspector_wheel(inspector_host)
    btn(bar,"프리셋 추가",lambda:choose_preset()).pack(side="left",padx=4)
    footer=tk.Frame(outer,bg=BG);footer.grid(row=3,column=0,sticky="ew",pady=(8,0))
    btn(footer,"저장 및 동기화",lambda:save(),True).pack(side="right",padx=(6,0))
    for t,fn in (("페이지 추가",lambda:add_page()),("프로필 설정",lambda:profile()),("기본 프로필 지정",lambda:set_default()),("페이지 삭제",lambda:remove_page()),
                 ("백업",lambda:backup()),("복원",lambda:restore()),("제어 권한",show_control)):
        btn(footer,t,fn).pack(side="left",padx=(0,3))
    def mark():
        nonlocal dirty
        dirty=True;note.set("수정됨 · 저장 및 동기화 필요")
    def getpage():return data["pages"][page_index]
    def refresh_actions():
        nonlocal actions,action_rows,icon_state
        with control.lock:
            rows=control.actions()
            action_rows={k:dict(v) for k,v in rows.items()}
        icon_state=tuple((k,a.get("icon_digest","")) for k,a in action_rows.items())
        editable=[a for a in rows.values() if a["kind"]!="auto_close"]
        names=display_names(editable,"동작","label")
        actions={names[a["id"]]:a["id"] for a in editable}
        choices=("",*actions)
        for c in combos:
            if tuple(c.cget("values"))!=choices:c.configure(values=choices)
        holds=("자동 닫기","사용 안 함",*(n for n,aid in actions.items() if aid not in POWER))
        if tuple(hold_pick.cget("values"))!=holds:hold_pick.configure(values=holds)
    def refresh_changed_actions():
        # Action/icon updates do not change the geometry of the preview grid.
        with control.lock:
            latest=tuple((k,a.get("icon_digest","")) for k,a in control.actions().items())
        if latest==icon_state:return
        before=action_rows
        refresh_actions()
        changed={k for k in before.keys()|action_rows.keys() if before.get(k)!=action_rows.get(k)}
        for i,key in enumerate(grid_buttons):
            v=cell(i)
            ids=v.get("ids") or []
            if ids and ids[0] in changed:render_button(key,v)
        if grid_buttons:
            v=cell(selected)
            if changed.intersection(v.get("ids",[])) or v.get("hold_id") in changed:load_form()
    def refresh_pages():
        auto_profile_var.set(data.get("auto_profile",True))
        page_pick.configure(values=[f'{i+1}. {p["name"]}{" (기본)" if i==data.get("default_page",0) else ""}' for i,p in enumerate(data["pages"])])
        page_pick.current(page_index)
    def confirm_discard():
        return (not dirty and saved_form==form_signature()) or messagebox.askyesno("저장되지 않은 편집","저장하지 않은 변경사항을 버릴까요?",parent=outer)
    def load_device(d,row=None):
        nonlocal current_id,revision,data,dirty,page_index,selected
        current_id=d
        if row is None:row=layouts.get(d) if d else {"revision":0,"layout":None}
        revision=row["revision"];data=row["layout"] or default_layout();dirty=False;page_index=0;selected=0
        note.set(sync_note() if d else "먼저 QR로 앱을 연결하세요")
        refresh_actions();refresh_pages();draw()
    def check_device_revision(row):
        nonlocal revision
        if row["revision"]==revision:return
        # An acknowledgement may advance the revision with an identical
        # payload. In that case preserve the current page, slot and widgets.
        if (row["layout"] or default_layout())==data:
            revision=row["revision"]
            set_status(sync_note())
        else:
            load_device(current_id,row)
    def update_device_picker():
        names=display_names(records)
        labels=tuple(f'{"연결됨" if d.get("live") else "연결 대기"} · {names[d["id"]]}' for d in records)
        if tuple(picker.cget("values"))!=labels:picker.configure(values=labels)
        idx=next((i for i,d in enumerate(records) if d["id"]==current_id),-1)
        if idx>=0 and picker.current()!=idx:picker.current(idx)
        return idx
    def set_status(text):
        if note.get()!=text:note.set(text)
    def sync_note():
        d=next((d for d in records if d["id"]==current_id),None)
        return sync_status(d,revision,control.approved(d))
    def refresh_devices():
        nonlocal records
        old=current_id
        records=devices()
        idx=update_device_picker()
        refresh_preview_metrics()
        if idx>=0:
            if not dirty and saved_form==form_signature() and not has_open_action_row():
                try:
                    row=layouts.get(old,revision,old)
                    check_device_revision(row)
                    refresh_changed_actions()
                    set_status(sync_note())
                except (OSError,ValueError,KeyError,TypeError):set_status("기기 설정 읽기 실패")
        elif records and confirm_discard():
            picker.current(0);load_device(records[0]["id"])
        elif not records and old and confirm_discard():
            device.set("");load_device("")
        elif not records and not old and not dirty and saved_form==form_signature():
            set_status("먼저 QR로 앱을 연결하세요")
    def select_device(_=None):
        i=picker.current()
        if i>=0 and confirm_discard():load_device(records[i]["id"])
        else:
            idx=next((j for j,d in enumerate(records) if d["id"]==current_id),-1)
            if idx>=0:picker.current(idx)
    def select_page(_=None):
        nonlocal page_index,selected
        if page_pick.current()>=0:page_index=page_pick.current();selected=0;draw()
    def change_mode():
        nonlocal selected
        selected=0;draw()
    def cell(i):
        v=slot_value(getpage(),mode.get(),i)
        return v
    def auto_image(v):
        ids=v.get("ids") or []
        if not ids:return ""
        return builtin_auto_image(v,action_rows.get(ids[0],{}))
    def load_form():
        nonlocal image,color,form_loading,saved_form,icon_mode,icon_key,icon_tint,icon_scale
        form_loading=True
        v=cell(selected) if mode.get()!="pet" else {"empty":True}
        name.set(v.get("label",""));glyph.set(v.get("icon","◇"));image=v.get("image","");color=v.get("color","");icon_mode=v.get("icon_mode","auto");icon_key=v.get("icon_key","");icon_tint=v.get("icon_tint","");icon_scale=v.get("icon_scale","normal")
        refresh_icon_choice()
        img_label.set("사용자 지정" if image else "웹사이트 자동" if v.get("ids") and action_rows.get(v["ids"][0],{}).get("kind")=="website" and icon_mode=="auto" else "프로그램 자동" if auto_image(v) else "기본");color_label.set(color or "기본")
        rev={val:key for key,val in actions.items()}
        ids=v.get("ids",[])
        for i,c in enumerate(combos):c.set(rev.get(ids[i],"") if i<len(ids) else "")
        set_action_count(len(ids))
        hold_pick.set("사용 안 함" if v.get("hold_disabled") else rev.get(v.get("hold_id"),"자동 닫기" if len(ids)==1 and auto_close_id(action_rows.get(ids[0],{})) else "사용 안 함"))
        form_loading=False;saved_form=form_signature();refresh_design_controls();refresh_sample()
    def form_signature():return (name.get(),glyph.get(),tuple(c.get() for c in combos),image,color,icon_mode,icon_key,icon_tint,icon_scale,hold_pick.get())
    metric_host=None;metric_widgets=[];metric_key=()
    def refresh_preview_metrics():
        nonlocal metric_widgets,metric_key
        if metric_host is None or not metric_host.winfo_exists() or not metric_host.winfo_manager():return
        rows=preview_metric_rows(metrics())
        key=tuple(r[0] for r in rows)
        if key!=metric_key:
            for w in metric_host.winfo_children():w.destroy()
            previous_count=len(metric_widgets)
            metric_widgets=[];metric_key=key
            for i,(title,_,__,has_temp) in enumerate(rows):
                card=tk.Frame(metric_host,bg="#20373d");card.grid(row=i,column=0,sticky="nsew",pady=2)
                metric_host.rowconfigure(i,weight=1,uniform="metric")
                card.columnconfigure(0,weight=1);card.rowconfigure(0,weight=1)
                label(card,title,9,MUTED,"#20373d").grid(row=0,column=0,sticky="w",padx=(5,2),pady=(2,0))
                reading=label(card,"—",10,TEXT,"#20373d");reading.grid(row=0,column=1,sticky="e",padx=(2,5),pady=(2,0))
                track=tk.Frame(card,bg="#34504e",height=5);track.grid(row=1,column=0,columnspan=2,sticky="ew",padx=5,pady=(2,4))
                track.grid_propagate(False);fill=tk.Frame(track,bg=ACCENT);fill.place(relwidth=0,relheight=1)
                metric_widgets.append((reading,fill,card))
            for i in range(len(rows),previous_count):metric_host.rowconfigure(i,weight=0,uniform="")
        for (_,usage,temp,has_temp),(reading,fill,card) in zip(rows,metric_widgets):
            valid=lambda v:type(v) in (int,float) and math.isfinite(v)
            pct=max(0,min(100,usage)) if valid(usage) else None
            text=f"{pct:.0f}%" if pct is not None else "—"
            if has_temp:text+="  "+(f"{temp:.0f}°C" if valid(temp) else "—")
            color="#ff817c" if valid(temp) and temp>=85 else "#ffd080" if (valid(temp) and temp>=75) or (pct is not None and pct>=80) else ACCENT
            if reading.cget("text")!=text:reading.configure(text=text)
            if fill.cget("bg")!=color:fill.configure(bg=color)
            ratio=(pct or 0)/100
            if getattr(fill,"_deskpanel_ratio",None)!=ratio:
                fill.place_configure(relwidth=ratio);fill._deskpanel_ratio=ratio
    def render_button(key,v,icon_size=36):
        empty=v.get("empty",False);ids=v.get("ids",[]);bg=v.get("color") or ("#442126" if ids and ids[0] in CONFIRM_POWER else "#20373d")
        fg=TEXT
        try:
            if sum(int(bg[j:j+2],16)*w for j,w in ((1,.299),(3,.587),(5,.114)))>150: fg="#081316"
        except ValueError:pass
        text=("＋\n추가" if empty else f'{v.get("icon","◇")}\n{v.get("label","")}')
        key.configure(text=text,bg=bg,fg=fg,image="")
        key._deskpanel_photo=None
        rendered_image=v.get("image") or auto_image(v)
        power_kind=POWER[ids[0]][2] if ids and ids[0] in POWER and v.get("icon_mode")!="glyph" else ("shutdown" if v.get("icon")=="⏻" else "")
        library_key=v.get("icon_key","") if v.get("icon_mode")=="library" else action_icon(v,action_rows.get(ids[0],{}) if ids else {})
        if not rendered_image and not empty and library_key:
            try:
                from PIL import ImageTk
                tint=v.get("icon_tint") or (fg if fg=="#081316" else DEFAULT_COLOR)
                ph=ImageTk.PhotoImage(icon_image(library_key,tint,round(icon_size*SCALES.get(v.get("icon_scale","normal"),1))),master=outer);key._deskpanel_photo=ph
                key.configure(image=ph,compound="top",text=v["label"])
            except Exception:pass
        elif not rendered_image and not empty and power_kind:
            try:
                from PIL import Image,ImageDraw,ImageTk
                im=Image.new("RGBA",(64,64));pen=ImageDraw.Draw(im)
                if power_kind=="restart":
                    pen.arc((10,10,54,54),30,325,fill=fg,width=6)
                    pen.line((54,8,54,24,39,24),fill=fg,width=6,joint="curve")
                elif power_kind=="sleep":
                    pen.ellipse((7,7,55,55),fill=fg);pen.ellipse((23,0,61,38),fill=(0,0,0,0))
                elif power_kind=="lock":
                    pen.rounded_rectangle((14,27,50,56),radius=4,outline=fg,width=5)
                    pen.arc((21,7,43,42),180,360,fill=fg,width=5)
                    pen.line((32,37,32,46),fill=fg,width=5)
                else:
                    pen.arc((10,10,54,54),-48,228,fill=fg,width=6)
                    pen.line((32,4,32,31),fill=fg,width=6)
                im=im.resize((34,34),Image.Resampling.LANCZOS)
                ph=ImageTk.PhotoImage(im,master=outer);key._deskpanel_photo=ph
                key.configure(image=ph,compound="top",text=v["label"])
            except Exception:key.configure(text="전원\n"+v["label"])
        if rendered_image and not empty:
            try:
                import io
                from PIL import Image,ImageTk
                im=Image.open(io.BytesIO(base64.b64decode(rendered_image.split(",",1)[1]))).convert("RGBA");im.thumbnail((40,40))
                ph=ImageTk.PhotoImage(im,master=outer);key._deskpanel_photo=ph;key.configure(image=ph,compound="top",text=v["label"])
            except Exception:pass
    def draw():
        nonlocal grid_buttons,photos,metric_host,metric_key,metric_widgets
        metric_host=None;metric_key=();metric_widgets=[]
        for c in preview.winfo_children():c.destroy()
        grid_buttons=[];photos=[]
        if mode.get()=="hybrid":
            titlebar=tk.Frame(preview,bg="#080e10");titlebar.pack(fill="x",padx=8)
            label(titlebar,"DESKPANEL  ·  하이브리드",10,ACCENT,"#080e10").pack(side="left",pady=7)
        else:
            label(preview,"DESKPANEL  ·  "+("펫" if mode.get()=="pet" else "컨트롤"),10,ACCENT,"#080e10").pack(pady=7)
        area=tk.Frame(preview,bg="#080e10");area.pack(fill="both",expand=True,padx=8,pady=(0,8))
        area.rowconfigure(0,weight=1)
        area.columnconfigure(0,weight=38,uniform="screen")
        area.columnconfigure(1,weight=62,uniform="screen")
        if mode.get()=="pet":
            left=tk.Frame(area,bg=PANEL);left.grid(row=0,column=0,columnspan=2,sticky="nsew",padx=(0,5))
            label(left,"픽셀 펫",17,ACCENT,PANEL).pack(padx=12,pady=(30,5))
            label(left,"12:34",27,ACCENT,PANEL).pack(padx=9,pady=(10,2))
            label(left,"12월 27일 · 일요일",10,MUTED,PANEL).pack(padx=7,pady=(0,4))
            label(left,"구름 조금   −8°C",11,TEXT,PANEL).pack(padx=7,pady=(0,5))
            metric_host=tk.Frame(left,bg=PANEL);metric_host.pack(fill="both",expand=True,padx=5,pady=(0,5))
            metric_host.columnconfigure(0,weight=1)
            refresh_preview_metrics()
            label(preview,"펫 모드는 제어 버튼을 표시하지 않습니다.",10,MUTED,"#080e10").pack(pady=4);load_form();return
        grid=tk.Frame(area,bg="#080e10");grid.grid(row=0,column=1 if mode.get()=="hybrid" else 0,columnspan=1 if mode.get()=="hybrid" else 2,sticky="nsew")
        if mode.get()=="hybrid":
            strip=HybridPreview(area,grid,label)
            strip.apply(data.get("hybrid_panel",{}))
            metric_host=strip.widgets["monitor"]
            refresh_preview_metrics()
            def edit_widgets():
                layout_at_open=data
                original=normalize_hybrid_panel(data.get("hybrid_panel",{}))
                picked=choose_hybrid_panel(outer,original)
                if picked is None or picked==original:return
                # Ignore stale dialogs if a pairing/revision changed while open.
                if data is not layout_at_open or not area.winfo_exists():
                    messagebox.showwarning("위젯 설정","기기 설정이 바뀌었습니다. 다시 열어 주세요.",parent=outer)
                    return
                data["hybrid_panel"]=picked
                strip.apply(picked);refresh_preview_metrics();mark()
            btn(titlebar,"위젯 설정",edit_widgets).pack(side="right")
        cols=3 if mode.get()=="hybrid" else 5
        for i in range(cols):grid.columnconfigure(i,weight=1,uniform="col")
        for i in range(3):grid.rowconfigure(i,weight=1,uniform="row")
        for i in range(cols*3):
            v=cell(i)
            key=tk.Label(grid,font=(FONT,10),wraplength=75,justify="center",highlightthickness=2,highlightbackground=ACCENT if i==selected else EDGE,cursor="hand2")
            render_button(key,v)
            key.grid(row=i//cols,column=i%cols,sticky="nsew",padx=2,pady=2)
            key.bind("<ButtonPress-1>",lambda e,j=i:press(j))
            key.bind("<ButtonRelease-1>",lambda e,j=i:release(e,j))
            grid_buttons.append(key)
        load_form()
    def press(i):
        nonlocal drag_start
        drag_start=i
    def release(e,i):
        nonlocal selected,drag_start
        target=outer.winfo_containing(e.x_root,e.y_root)
        j=grid_buttons.index(target) if target in grid_buttons else i
        if drag_start is not None and j!=drag_start:
            swap_slots(getpage(),mode.get(),drag_start,j);mark()
        selected=j;drag_start=None;draw()
    def choose_image():
        nonlocal image
        p=filedialog.askopenfilename(parent=outer,filetypes=[("PNG/GIF","*.png *.gif")])
        if not p:return
        try:
            path=Path(p)
            if path.stat().st_size>65536:raise ValueError("64KB 이하")
            image=normalize_button({"ids":["mute"],"image":"data:image/"+path.suffix[1:].lower()+";base64,"+base64.b64encode(path.read_bytes()).decode()})["image"]
            img_label.set("설정됨");apply_visual()
        except (OSError,ValueError) as e:messagebox.showerror("아이콘",str(e),parent=outer)
    def clear_image():
        nonlocal image
        image="";primary_changed();apply_visual()
    def primary_changed(_=None):
        a=action_rows.get(actions.get(combos[0].get(),""),{})
        if not name.get().strip() and a:name.set(a["label"])
        if not form_loading and hold_pick.get() in ("","자동 닫기","사용 안 함"):
            hold_pick.set("자동 닫기" if auto_close_id(a) else "사용 안 함")
        if a and icon_mode=="auto":
            glyph.set(a.get("icon","◇"))
        if not image:img_label.set("웹사이트 자동" if a.get("kind")=="website" and icon_mode=="auto" else "프로그램 자동" if a.get("icon_data") and icon_mode=="auto" else "기본")
        if not form_loading:refresh_design_controls();refresh_sample()
    combos[0].bind("<<ComboboxSelected>>",primary_changed)
    def choose_color():
        nonlocal color
        _,v=colorchooser.askcolor(color or "#20373d",parent=outer)
        if v:color=v.lower();color_label.set(color);apply_visual()
    def clear_color():
        nonlocal color
        color="";color_label.set("기본");apply_visual()
    def draft_button():
        ids=[actions[c.get()] for c in combos if c.get() in actions]
        a=action_rows.get(ids[0],{}) if ids else {}
        return {"label":name.get().strip() or a.get("label",""),"icon":a.get("icon","◇") if icon_mode=="auto" else glyph.get(),"ids":ids,"image":image,"color":color,"icon_mode":icon_mode,"icon_key":icon_key,"icon_tint":icon_tint,"icon_scale":icon_scale,"hold_id":actions.get(hold_pick.get(),""),"hold_disabled":hold_pick.get()=="사용 안 함"}
    def refresh_design_controls():
        color_swatch.configure(bg=color or "#20373d",activebackground=color or "#20373d")
        a=action_rows.get(actions.get(combos[0].get(),""),{})
        customizable=not (image or (icon_mode=="auto" and a.get("icon_data") and a.get("kind") not in ("file","folder"))) and icon_mode!="glyph"
        for b in (custom_tint_btn,reset_tint_btn):b.configure(state="normal" if customizable else "disabled")
        for c,b in tint_buttons.items():b.configure(highlightbackground=TEXT if c==(icon_tint or DEFAULT_COLOR) else EDGE,state="normal" if customizable else "disabled")
        for k,b in scale_buttons.items():b.configure(bg="#31564e" if k==icon_scale else "#20343a",state="normal" if customizable else "disabled")
    def refresh_sample(*_):
        if form_loading:return
        v=draft_button()
        if mode.get()=="pet" or not(v["ids"] or v["label"] or v["image"] or v["icon_key"]):v={"empty":True}
        render_button(sample,v)
    def apply_visual():
        if mode.get()=="pet":return
        refresh_design_controls();refresh_sample()
        if selected<len(grid_buttons):
            v=draft_button()
            if v["ids"]:render_button(grid_buttons[selected],v)
            else:grid_buttons[selected].configure(bg=color or "#20373d")
        note.set("수정됨 · 저장 및 동기화 필요")
    def change_tint(value):
        nonlocal icon_tint
        if image or icon_mode=="glyph":return
        icon_tint=value;apply_visual()
    def custom_icon_tint():
        if image or icon_mode=="glyph":return
        _,v=colorchooser.askcolor(icon_tint or DEFAULT_COLOR,parent=outer)
        if v:change_tint(v.lower())
    def change_scale(value):
        nonlocal icon_scale
        if image or icon_mode=="glyph":return
        icon_scale=value;apply_visual()
    def apply_button():
        if mode.get()=="pet":return False
        ids=[actions[c.get()] for c in combos if c.get() in actions]
        if not ids:messagebox.showwarning("동작","동작을 선택하세요.",parent=outer);return False
        try:
            v=normalize_button(draft_button())
            set_slot(getpage(),mode.get(),selected,v);mark();draw();return True
        except ValueError as e:messagebox.showerror("버튼",str(e),parent=outer);return False
    def empty_slot():
        if mode.get()!="pet":set_slot(getpage(),mode.get(),selected,{"empty":True});mark();draw()
    def reset_slot():
        if mode.get()!="pet":set_slot(getpage(),mode.get(),selected,None);mark();draw()
    def add_page():
        nonlocal page_index
        if len(data["pages"])>=12:return
        data["pages"].append({"name":f'페이지 {len(data["pages"])+1}',"profile":"","buttons":[],"hybrid":[]});page_index=len(data["pages"])-1;mark();refresh_pages();draw()
    def profile():
        p=getpage()
        n=askstring("페이지 이름","이름",initialvalue=p["name"],parent=outer)
        if n is None:return
        f=askstring("자동 프로필","프로세스 이름 (예: code.exe), 비워두면 자동 전환 없음",initialvalue=p["profile"],parent=outer)
        if f is None:return
        p["name"]=n[:24] or "기본";p["profile"]=f[:100].lower().strip();mark();refresh_pages()
    def set_default():
        if data.get("default_page",0)==page_index:return
        if page_index:data["default_page"]=page_index
        else:data.pop("default_page",None)
        mark();refresh_pages()
    def remove_page():
        nonlocal page_index
        if len(data["pages"])>1 and messagebox.askyesno("삭제","현재 페이지를 삭제할까요?",parent=outer):
            default=data.get("default_page",0)
            data["pages"].pop(page_index)
            default=0 if default==page_index else default-(default>page_index)
            if default:data["default_page"]=default
            else:data.pop("default_page",None)
            page_index=0;mark();refresh_pages();draw()
    def backup():
        p=filedialog.asksaveasfilename(parent=outer,defaultextension=".json",filetypes=[("DeskPanel 프로필","*.json")])
        if p:
            try:
                with control.lock:
                    snapshot=copy.deepcopy(control.config["actions"])
                bundle=make_backup(data,snapshot)
                write_json(p,bundle)
                missing=referenced(bundle["layout"])-set(control.actions())
                if missing:
                    messagebox.showwarning("백업","통합 백업 완료 · 등록되지 않은 동작 "+str(len(missing))+"개는 다시 지정해야 합니다.",parent=outer)
                else:
                    messagebox.showinfo("백업","버튼 배치와 프로그램·단축키·아이콘 통합 백업 완료. 페어링 및 기기 권한은 포함되지 않습니다.",parent=outer)
            except (OSError,ValueError,TypeError) as e:messagebox.showerror("백업",str(e),parent=outer)
    def restore():
        nonlocal data,page_index,selected
        old_folder=control.path.parent/"legacy-profiles"
        kwargs={"initialdir":str(old_folder)} if old_folder.is_dir() else {}
        p=filedialog.askopenfilename(parent=outer,filetypes=[("DeskPanel 프로필","*.json")],**kwargs)
        if not p:return
        try:
            plan=plan_restore(read_json(p),control)
            if not confirm_discard():return
            if not review_import(outer,plan.additions):return
            commit_actions(control,plan.additions)
            data=plan.layout;page_index=0;selected=0;mark();refresh_actions();refresh_pages();draw()
            if plan.additions:
                threading.Thread(target=control.fill_icons,daemon=True,name="restored-icons").start()
            if plan.warnings:
                messagebox.showwarning("복원","\n".join(plan.warnings)+"\n\n복원된 배치는 저장 및 동기화를 눌러 적용하세요.",parent=outer)
            else:
                messagebox.showinfo("복원","프로필 복원 완료. 저장 및 동기화를 눌러 적용하세요. 새 기기는 제어 권한 승인이 필요합니다.",parent=outer)
        except (OSError,ValueError,TypeError,KeyError) as e:messagebox.showerror("복원",str(e),parent=outer)
    def save():
        nonlocal data,revision,dirty
        if mode.get()!="pet" and saved_form!=form_signature():
            if not any(c.get() in actions for c in combos):return messagebox.showwarning("동작","동작을 선택하고 저장하세요.",parent=outer)
            if not apply_button():return
        if not current_id:return messagebox.showwarning("기기","먼저 앱을 페어링하세요.",parent=outer)
        if not any(d["id"]==current_id for d in devices()):return messagebox.showwarning("기기","페어링이 해제된 기기입니다.",parent=outer)
        try:
            data["auto_profile"]=bool(auto_profile_var.get())
            ok,row=layouts.save(current_id,revision,data)
            if not ok:
                if messagebox.askyesno("동기화 충돌","다른 편집에서 설정이 바뀌었습니다. 현재 PC 편집 내용으로 덮어쓸까요? 아니오를 누르면 편집을 유지합니다.",parent=outer):
                    ok,row=layouts.save(current_id,row["revision"],data)
                if not ok:note.set("충돌 · 편집 내용 유지");return
            data=row["layout"];revision=row["revision"];dirty=False;note.set(sync_note())
            refresh_pages();draw()
        except (OSError,ValueError) as e:messagebox.showerror("저장 실패",str(e),parent=outer)
    def bulk_icons():
        nonlocal bulk_running
        if bulk_running:return
        bulk_running=True;note.set("프로그램 및 웹사이트 아이콘 확인 중…")
        result=queue.Queue()
        def work():
            try:result.put((control.fill_icons(wait=True),None))
            except Exception as e:result.put((0,str(e)))
        threading.Thread(target=work,daemon=True).start()
        def poll():
            nonlocal bulk_running,icon_state
            try:count,error=result.get_nowait()
            except queue.Empty:outer.after(150,poll);return
            bulk_running=False;refresh_actions()
            icon_state=tuple((k,a.get("icon_digest","")) for k,a in action_rows.items())
            if saved_form==form_signature():draw()
            note.set("아이콘 확인 실패" if error else f"아이콘 {count}개 추가 · 앱 자동 반영")
        outer.after(150,poll)
    def choose_preset():
        nonlocal page_index,selected
        store=UserPresetStore(control.path.parent)
        try:user_rows=store.list()
        except (OSError,ValueError) as e:return messagebox.showerror("프리셋",str(e),parent=outer)
        win=popup(outer);win.title("버튼 프리셋");win.transient(outer.winfo_toplevel())
        win.body.columnconfigure(0,weight=1);win.body.rowconfigure(4,weight=1)
        items={};fg=foreground();choice=tk.StringVar(win);process=tk.StringVar(win)
        ttk.Label(win.body,text="프로그램 프리셋 선택").grid(row=0,column=0,sticky="w",padx=12,pady=(12,5))
        picker=RoundedCombobox(win.body,textvariable=choice,state="readonly",width=42);picker.grid(row=1,column=0,sticky="ew",padx=12)
        exe=RoundedCombobox(win.body,textvariable=process,state="readonly");exe.grid(row=2,column=0,sticky="ew",padx=12,pady=5)
        manage=ttk.Frame(win.body);manage.grid(row=3,column=0,sticky="ew",padx=12,pady=5)
        body=ttk.Frame(win.body);body.grid(row=4,column=0,sticky="nsew",padx=12,pady=5);body.columnconfigure(0,weight=1);body.rowconfigure(0,weight=1)
        preview=tk.Listbox(body,height=8,exportselection=False);preview.grid(row=0,column=0,sticky="nsew")
        scrollbar=ttk.Scrollbar(body,orient="vertical",command=preview.yview);scrollbar.grid(row=0,column=1,sticky="ns");preview.configure(yscrollcommand=scrollbar.set)
        def selected_item():return items.get(choice.get(),("", ""))
        def update_preview(_=None):
            kind,key=selected_item();preview.delete(0,"end")
            if kind=="builtin":
                _,targets,rows=PRESETS[key]
                exe.configure(values=list(targets),state="readonly" if targets else "disabled")
                process.set(fg if fg in targets else targets[0] if targets else "")
                for label,_,action in rows:preview.insert("end",label+"   ·   "+action if action==action.upper() else label)
            elif kind=="program":
                row=user_rows[key];exe.configure(values=[],state="disabled");process.set(row["process"])
                for button in row["buttons"]:preview.insert("end",button["label"]+"   ·   "+button["shortcut"])
            elif kind=="snapshot":
                page=user_rows[key]["page"];exe.configure(values=[],state="disabled");process.set(page["profile"])
                for mode_id,count,title in (("hybrid",9,"하이브리드"),("control",15,"컨트롤")):
                    preview.insert("end",title)
                    for v in (slot_value(page,mode_id,i) for i in range(count)):
                        if not v.get("empty"):preview.insert("end","  "+v.get("label",""))
            edit_btn.configure(state="normal" if kind in ("program","snapshot") else "disabled")
            delete_btn.configure(state="normal" if kind in ("program","snapshot") else "disabled")
        def refresh(preferred=None):
            nonlocal user_rows
            user_rows=store.list();items.clear()
            items.update(("기본 · "+v[0],("builtin",k)) for k,v in PRESETS.items())
            items.update((("사용자 · " if "process" in v else "저장된 페이지 · ")+v["name"],("program" if "process" in v else "snapshot",k)) for k,v in user_rows.items())
            picker.configure(values=list(items));choice.set(next((name for name,value in items.items() if value==preferred),next(iter(items))));update_preview()
        def new_program():
            key=edit_program_preset(win,store)
            if key:refresh(("program",key))
        def edit_selected():
            kind,key=selected_item()
            try:
                row=user_rows[key]
                if kind=="program":
                    if edit_program_preset(win,store,key,row):refresh(("program",key))
                elif kind=="snapshot":
                    n=askstring("저장된 페이지 이름","이름",initialvalue=row["name"],parent=win)
                    if n is not None:store.save(n,row["page"],key);refresh(("snapshot",key))
            except (OSError,ValueError) as e:messagebox.showerror("프리셋",str(e),parent=win)
        def delete_preset():
            _,key=selected_item()
            if not messagebox.askyesno("프리셋 삭제","선택한 프리셋을 삭제할까요? 이미 추가한 페이지는 유지됩니다.",parent=win):return
            try:store.delete(key);refresh()
            except (OSError,ValueError) as e:messagebox.showerror("프리셋",str(e),parent=win)
        for i in range(3):manage.columnconfigure(i,weight=1)
        ttk.Button(manage,text="+ 프로그램 추가",command=new_program).grid(row=0,column=0,sticky="ew",padx=2,ipady=3)
        edit_btn=ttk.Button(manage,text="프리셋 편집",command=edit_selected);edit_btn.grid(row=0,column=1,sticky="ew",padx=2,ipady=3)
        delete_btn=ttk.Button(manage,text="삭제",command=delete_preset);delete_btn.grid(row=0,column=2,sticky="ew",padx=2,ipady=3)
        picker.bind("<<ComboboxSelected>>",update_preview)
        refresh(("builtin",next((k for k,v in PRESETS.items() if fg in v[1]),next(iter(PRESETS)))))
        def add():
            nonlocal page_index,selected
            if len(data["pages"])>=12:return messagebox.showwarning("프리셋","페이지는 최대 12개입니다.",parent=win)
            try:
                if saved_form!=form_signature() and not messagebox.askyesno("편집","현재 미적용 버튼 편집을 버릴까요?",parent=win):return
                kind,key=selected_item()
                page=create_preset(control,key,process.get()) if kind=="builtin" else store.create_page(key,control)
                normalize_layout({**data,"pages":data["pages"]+[page]})
                data["pages"].append(page);page_index=len(data["pages"])-1;selected=0
                if page["profile"] and not control.config["foreground"] and messagebox.askyesno("자동 프로필","승인 기기에 활성 프로그램 이름을 보내 자동 전환을 활성화할까요?",parent=win):
                    control.set_approved(control.config["approved"],True)
                win.destroy();mark();refresh_actions();refresh_pages();draw()
            except (OSError,ValueError) as e:messagebox.showerror("프리셋",str(e),parent=win)
        footer=ttk.Frame(win.body);footer.grid(row=5,column=0,sticky="ew",padx=12,pady=(6,12));footer.columnconfigure(0,weight=1);footer.columnconfigure(1,weight=1)
        ttk.Button(footer,text="새 페이지 추가",style="Accent.TButton",command=add).grid(row=0,column=0,sticky="ew",padx=3,ipady=5)
        ttk.Button(footer,text="취소",command=win.destroy).grid(row=0,column=1,sticky="ew",padx=3,ipady=5)
        size_preset_dialog(win,outer,360,preview);win.grab_set()
    def register_local(kind):
        nonlocal image,icon_mode
        path=(filedialog.askdirectory(parent=outer,mustexist=True) if kind=="folder" else filedialog.askopenfilename(parent=outer,filetypes=[("문서 및 이미지"," ".join("*"+e for e in sorted(DOCUMENT_EXTENSIONS)))]))
        if not path:return
        n=askstring("동작 이름","이름",initialvalue=Path(path).name,parent=outer)
        if not n:return
        try:
            aid=control.add(n,kind,path);image="";icon_mode="auto";glyph.set("▣")
            refresh_icon_choice()
            select_registered(aid)
        except (OSError,ValueError) as e:messagebox.showerror("등록",str(e),parent=outer)
    def register_close():
        from deskpanel.control.local_targets import visible_program_windows
        row=action_rows.get(actions.get(combos[0].get(),""),{})
        paths=[]
        if row.get("kind") in ("folder","file"):return messagebox.showinfo("자동 닫기","파일·폴더는 자동 닫기로 정확한 대상만 닫을 수 있습니다.",parent=outer)
        if row.get("kind")=="app":
            from deskpanel.control.local_targets import app_close_candidates
            try:paths.extend(dict.fromkeys(w[2] for w in app_close_candidates(row,visible_program_windows(),set())))
            except OSError:pass
            if row["path"] not in paths:paths.append(row["path"])
        try:
            for _,_,path in visible_program_windows():
                if path not in paths:paths.append(path)
        except OSError:pass
        if not paths:return messagebox.showwarning("길게 누르기","닫을 프로그램을 실행한 뒤 다시 등록하세요.",parent=outer)
        dialog=popup(outer);dialog.title("닫을 프로그램 선택");dialog.configure(bg=BG);dialog.transient(outer.winfo_toplevel())
        label(dialog.body,"실제 창을 닫을 프로그램을 선택하세요.",13).pack(anchor="w",padx=12,pady=8)
        label(dialog.body,"실행 파일이 런처라면 실제 실행 중인 프로그램을 선택하세요.",color=MUTED).pack(anchor="w",padx=12)
        choices=[f"{Path(path).name}  —  {path}" for path in paths]
        pick=RoundedCombobox(dialog.body,values=choices,state="readonly",width=78);pick.pack(fill="x",padx=12,pady=10);pick.current(0)
        def apply():
            path=paths[pick.current()]
            try:
                existing=next((a["id"] for a in action_rows.values() if a.get("kind")=="app_close" and a.get("path")==path),None)
                aid=existing or control.add((Path(path).stem+" 닫기")[:35],"app_close",path)
                refresh_actions();hold_pick.set(next(n for n,v in actions.items() if v==aid));note.set("길게 누르기 등록 · 저장 및 동기화")
                dialog.destroy()
            except (OSError,ValueError) as e:messagebox.showerror("등록",str(e),parent=dialog)
        btn(dialog.body,"등록",apply,True).pack(side="left",padx=12,pady=8)
        btn(dialog.body,"취소",dialog.destroy).pack(side="left",pady=8)
        center_dialog(dialog,outer);dialog.grab_set()
    def register_website():
        nonlocal image,icon_mode
        row=choose_website(outer)
        if not row:return
        try:
            aid=control.add(row[0],"website",row[1])
            image="";icon_mode="auto";glyph.set("◎")
            refresh_icon_choice()
            select_registered(aid)
            note.set("웹사이트 등록 완료 · 저장 및 동기화")
        except (OSError,ValueError) as e:messagebox.showerror("등록",str(e),parent=outer)
    def register_shortcut():
        n=askstring("동작 이름","이름",parent=outer)
        if not n:return
        v=capture_shortcut(outer)
        if v:
            try:select_registered(control.add(n,"keys",v))
            except (OSError,ValueError) as e:messagebox.showerror("등록",str(e),parent=outer)
    def select_registered(aid):
        refresh_actions()
        if mode.get()=="pet":return
        choice=next((label for label,value in actions.items() if value==aid),"")
        if choice:
            combos[0].set(choice)
            name.set(action_rows[aid]["label"])
            primary_changed()
            hold_pick.set("자동 닫기" if auto_close_id(action_rows[aid]) else "사용 안 함")
            note.set("등록 완료 · 버튼 적용 또는 저장 및 동기화")
    def register_path(path,parent):
        if not path:return False
        n=askstring("동작 이름","이름",initialvalue=Path(path).stem,parent=parent)
        if not n:return False
        try:
            aid=control.add(n,"app",path);select_registered(aid);return True
        except (OSError,ValueError) as e:messagebox.showerror("등록",str(e),parent=parent);return False
    def register_direct():
        register_path(choose_program(outer),outer)
    def register_app():
        win=popup(outer);win.title("설치 프로그램 검색");win.geometry("510x420");win.transient(outer.winfo_toplevel());win.grab_set()
        entries=installed_apps();query=tk.StringVar()
        ttk.Label(win.body,text="바탕화면 · 시작 메뉴 · 설치 앱 이름으로 검색").pack(anchor="w",padx=12,pady=(8,0))
        entry=ttk.Entry(win.body,textvariable=query);entry.pack(fill="x",padx=12,pady=8);entry.focus_set()
        view=tk.Listbox(win.body);view.pack(fill="both",expand=True,padx=12,pady=4);shown=[]
        def filter_apps(*_):
            shown[:]=[a for a in entries if query.get().lower() in (a[0]+" "+a[1]).lower()]
            view.delete(0,"end")
            for n,p in shown:view.insert("end",n+"  ·  "+p)
        query.trace_add("write",filter_apps);filter_apps()
        def register(path):
            if register_path(path,win):win.destroy()
        ttk.Button(win.body,text="선택 등록",style="Accent.TButton",command=lambda:register(shown[view.curselection()[0]][1]) if view.curselection() else None).pack(pady=4)
        view.bind("<Double-Button-1>",lambda _:register(shown[view.curselection()[0]][1]) if view.curselection() else None)
        ttk.Button(win.body,text="바탕화면 / EXE·LNK 직접 선택",command=lambda:register(choose_program(win))).pack(pady=4)
        center_dialog(win,outer)
    picker.bind("<<ComboboxSelected>>",select_device);page_pick.bind("<<ComboboxSelected>>",select_page)
    # No device list reads while the window is hidden or the dashboard is updated.
    name.trace_add("write",refresh_sample)
    for c in combos[1:]:c.bind("<<ComboboxSelected>>",lambda _:refresh_sample())
    refresh_actions();refresh_pages();draw()
    def follow_app():
        nonlocal records
        # An obscured page remains mapped to avoid Windows repaint flicker.
        # Its background work must be gated by the selected navigation page.
        if active() and outer.winfo_viewable():
            refresh_preview_metrics()
            records=devices()
            update_device_picker()
            if current_id and not dirty and saved_form==form_signature():set_status(sync_note())
            if saved_form==form_signature() and not has_open_action_row():
                refresh_changed_actions()
                if current_id and not dirty:
                    try:
                        row=layouts.get(current_id,revision,current_id)
                        check_device_revision(row)
                    except (OSError,ValueError,KeyError,TypeError):set_status("기기 설정 읽기 실패")
        outer.after(3000,follow_app)
    outer.after(3000,follow_app)
    return outer,refresh_devices
