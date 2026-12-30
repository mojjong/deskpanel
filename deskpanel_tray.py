"""Windows notification-area agent UI. Server remains alive while the icon runs."""
import ctypes
import json
import os
from pathlib import Path
import queue
import sys
import threading
from urllib.parse import quote, urlsplit

def app_pair_link(url):
    """Native deep link for one-time pairing; old/no-auth URLs stay web-only."""
    if urlsplit(url).fragment.startswith("pair="):
        return "deskpanel://pair?url=" + quote(url, safe="")
    return url


def set_console(show):
    if os.name != "nt":
        return
    ctypes.windll.kernel32.GetConsoleWindow.restype=ctypes.c_void_p
    ctypes.windll.user32.ShowWindow.argtypes=[ctypes.c_void_p,ctypes.c_int]
    hwnd=ctypes.windll.kernel32.GetConsoleWindow()
    if hwnd:
        # Never hide another application's terminal (e.g. PowerShell).
        pids=(ctypes.c_ulong*16)()
        count=ctypes.windll.kernel32.GetConsoleProcessList(pids,16)
        if show or count<=2:
            ctypes.windll.user32.ShowWindow(hwnd,5 if show else 0)

def run_tray(data_dir, stop, server, pair_urls, original_args, health_file=None, sampler=None, *, hidden=False, instance=None, connection_urls=(), paired_count=lambda:0, control=None, devices=lambda:[], layouts=None, rename_device=lambda did,name:False, revoke_device=lambda did:False, routes=lambda:[]):
    import tkinter as tk
    from deskpanel_dialog import RoundedCombobox, popup, askstring, configure_theme, messagebox, center_dialog
    from tkinter import ttk
    import pystray
    from PIL import ImageTk
    from deskpanel_icon import make_icon
    from deskpanel_startup import get_startup, set_startup, initialize_startup
    import qrcode
    from deskpanel_window import build_dashboard, BG, PANEL, TEXT, MUTED, FONT
    from deskpanel_desktop import LOG
    from deskpanel_update import VERSION, SIGNER_SHA256, available_update, fetch_update, launch_update
    from deskpanel_studio import display_names

    root=tk.Tk()
    root.withdraw()
    configure_theme(root)
    root_photo=ImageTk.PhotoImage(make_icon(44), master=root)
    events=queue.Queue()
    settings=Path(data_dir)/"agent-settings.json"
    settings.parent.mkdir(parents=True,exist_ok=True)
    try:
        auto=json.loads(settings.read_text(encoding="utf-8")).get("auto_update",True) is not False
    except (OSError,ValueError,AttributeError):
        auto=True
    can_update=bool(getattr(sys,"frozen",False) and SIGNER_SHA256)
    # Test/custom data directories must never register a runner or dev copy at login.
    can_startup=bool(getattr(sys,"frozen",False) and not any(a=="--data-dir" or a.startswith("--data-dir=") for a in original_args))
    startup=False
    if can_startup:
        try:
            startup=initialize_startup(sys.executable,data_dir)
        except OSError as exc:
            print("Startup registration failed:",exc,flush=True)
    busy=False
    latest_version=""
    driver_busy=False
    bridge_busy=False
    firewall_busy=False
    permission_marker=Path(data_dir)/'sensor-permission-prompted-v1'
    driver_marker=Path(data_dir)/'sensor-driver-prompted'
    qr_window=None
    log_window=None
    control_window=None
    exiting=False
    web_preview=None
    web_enabled=os.name=='nt' and os.environ.get('DESKPANEL_STUDIO_WEBVIEW2',os.environ.get('DESKPANEL_STUDIO_WEBVIEW2_PREVIEW','1'))!='0' and layouts is not None and control is not None

    def post(fn):
        events.put(fn)

    def notify(text):
        try: icon.notify(text,"DeskPanel Studio")
        except Exception: pass

    def toggle():
        nonlocal auto
        auto=not auto
        tmp=settings.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps({"auto_update":auto}),encoding="utf-8")
            os.replace(tmp,settings)
        except OSError:
            auto=not auto
            notify("설정을 저장할 수 없습니다.")
        icon.update_menu()

    def toggle_startup():
        nonlocal startup
        try:
            next_state=get_startup() is None
            set_startup(next_state,sys.executable)
            (Path(data_dir)/"startup-configured").write_text("1",encoding="ascii")
            startup=get_startup() is not None
            notify("Windows 로그인 자동 실행 " + ("ON" if startup else "OFF"))
        except OSError:
            try: startup=get_startup() is not None
            except OSError: pass
            notify("자동 실행 설정을 변경할 수 없습니다.")
        icon.update_menu()

    def quit_agent():
        nonlocal exiting
        if exiting: return
        from deskpanel_native_dialog_owner import file_dialog_active
        if file_dialog_active(root):
            notify("파일 선택 창에서 선택 또는 취소한 뒤 종료해 주세요.")
            return
        exiting=True
        stop.set()
        if web_preview is not None:web_preview.close()
        icon.stop()
        root.quit()

    def web_commands():
        def auto_desired(desired):
            if can_update and auto!=desired:toggle()
        def startup_desired(desired):
            if can_startup and startup!=desired:toggle_startup()
        return {"pair":show_pair,"control":show_control,"logs":show_logs,"gpu":show_gpu_settings,
                "check_update":lambda:check(True) if can_update else None,
                "permission":lambda:setup_permission(True) if can_startup else None,
                "driver":lambda:setup_driver(True) if can_startup else None,
                "remove_permission":lambda:setup_permission(True,True) if can_startup else None,
                "firewall":setup_firewall,"auto_on":lambda:auto_desired(True),"auto_off":lambda:auto_desired(False),
                "startup_on":lambda:startup_desired(True),"startup_off":lambda:startup_desired(False)}
    def fallback_studio():
        nonlocal web_preview,web_enabled
        web_preview=None;web_enabled=False
        show_dashboard()

    def show_dashboard():
        nonlocal web_preview,web_enabled
        if web_enabled:
            try:
                if web_preview is None:
                    from deskpanel_webview_studio import PreviewHost,StudioBridge
                    web_preview=PreviewHost(root,data_dir,StudioBridge(layouts,control,devices,root),fallback_studio, commands=web_commands())
                web_preview.show()
                return
            except Exception as exc:
                print("WebView2 startup failed:",type(exc).__name__,flush=True)
                web_enabled=False;web_preview=None
                notify("최신 Studio를 열 수 없어 기존 Studio로 실행합니다.")
        root.deiconify()
        root.lift()
        root.focus_force()

    def native_dialog(fn):
        # Tray actions do not discard any draft in the optional preview.
        if web_preview is None:show_dashboard()
        fn()

    def hide_dashboard():
        if control_window is not None and control_window.winfo_exists(): control_window.destroy()
        if qr_window is not None and qr_window.winfo_exists(): qr_window.destroy()
        if log_window is not None and log_window.winfo_exists(): log_window.destroy()
        root.withdraw()

    def show_logs():
        nonlocal log_window
        if log_window is not None and log_window.winfo_exists():
            log_window.lift()
            from deskpanel_native_dialog_owner import present_popup
            present_popup(log_window,root)
            return
        log_window=popup(root)
        log_window.title("DeskPanel · 진단 로그")
        log_window.geometry("720x400")
        output=tk.Text(log_window.body,bg=BG,fg=TEXT,font=("Consolas",10),wrap="word")
        output.pack(fill="both",expand=True,padx=8,pady=8)
        def refresh_log():
            output.configure(state="normal")
            output.delete("1.0","end")
            output.insert("1.0",LOG.snapshot() or "아직 기록된 로그가 없습니다.")
            output.insert("end","\n\n[기기 동기화 진단]\n")
            for d in devices():
                try: rev=layouts.get(d["id"])["revision"] if layouts else "-"
                except (OSError,ValueError,KeyError,TypeError): rev="?"
                output.insert("end",f'{d["name"]} · {d["id"]} · PC r{rev} / 앱 r{d.get("ack",-1)}\n')
            output.insert("end",f'CPU 센서: {getattr(sampler,"cpu_temp_source","unavailable")}\n')
            for g in getattr(sampler,"gpus",[]):
                temp=g.get("temp_c")
                source=g.get("temp_source") or ("nvidia-smi" if g["id"].startswith("nvidia:") else "LHM")
                info=f"{temp:.1f}°C ({source})" if temp is not None else ("미지원 / LHM·WDDM" if g.get("vendor")=="amd" else "미지원")
                output.insert("end",f'GPU 센서: {g["name"]} · {info}\n')
            for candidate in getattr(sampler,"gpu_wddm_diagnostics",[]):
                names=" / ".join(candidate["names"]) or "이름 없음"
                temp=candidate.get("temp_c")
                output.insert("end",f'WDDM 조회: {names} · {str(temp)+"°C" if temp is not None else "온도 미제공"}\n')
            output.configure(state="disabled")
            output.see("end")
        ttk.Button(log_window.body,text="새로 고침",command=refresh_log).pack(pady=(0,8))
        refresh_log();center_dialog(log_window,root)

    def show_control():
        nonlocal control_window
        if not control: return
        if control_window is not None and control_window.winfo_exists():
            control_window.lift()
            from deskpanel_native_dialog_owner import present_popup
            present_popup(control_window,root);return
        from tkinter import filedialog, simpledialog
        win=popup(root);control_window=win
        win.title("DeskPanel · PC 제어 권한")
        win.geometry("710x630")
        if root.winfo_viewable():win.transient(root)
        ttk.Label(win.body,text="원격 제어 허용 기기",font=("Segoe UI",13,"bold")).pack(anchor="w",padx=14,pady=(14,4))
        ttk.Label(win.body,text="신뢰하는 기기만 선택하세요. LAN HTTP는 암호화되지 않습니다.",wraplength=510).pack(anchor="w",padx=14)
        peers=tk.Listbox(win.body,selectmode="multiple",height=5,exportselection=False)
        peers.pack(fill="x",padx=14,pady=8)
        records=[]
        def refresh_peers(preserve=False):
            from datetime import datetime
            selected={records[i]["id"] for i in peers.curselection()} if preserve else set(control.config["approved"])
            records[:]=devices()
            peers.delete(0,"end")
            names=display_names(records)
            for n,d in enumerate(records):
                seen=" · 최근 연결 "+datetime.fromtimestamp(d["last_seen"]).strftime("%m/%d %H:%M") if not d.get("live") and d.get("last_seen") else ""
                live="연결됨" if d.get("live") else "연결 대기"
                approved="제어 허용" if d["id"] in control.config["approved"] else "제어 권한 필요"
                peers.insert("end",f"{live} · {names[d['id']]} · {approved}{seen}")
                if d.get("live") and approved=="제어 권한 필요":peers.itemconfig(n,fg="#a05a00")
                if d["id"] in selected:peers.selection_set(n)
        refresh_peers()
        def selected_peer():
            indices=peers.curselection()
            if len(indices)!=1:
                messagebox.showinfo("기기 관리","관리할 기기 한 개만 선택하세요.",parent=win)
                return None
            return records[indices[0]]
        def rename_peer():
            d=selected_peer()
            if not d:return
            name=askstring("기기 이름","별칭 (빈칸은 모델명 사용)",initialvalue=d["name"],parent=win)
            if name is not None:
                try:rename_device(d["id"],name);refresh_peers(True)
                except OSError as e:messagebox.showerror("기기 이름",str(e),parent=win)
        def remove_peer():
            d=selected_peer()
            if not d or not messagebox.askyesno("페어링 해제",f"{display_names(records)[d['id']]} 연결을 해제할까요? 다시 QR 연결이 필요합니다. PC의 버튼 설정 파일은 보존됩니다.",parent=win):return
            try:
                revoke_device(d["id"])
                control.set_approved([i for i in control.config["approved"] if i!=d["id"]],control.config["foreground"])
                refresh_peers(True)
            except OSError as e:messagebox.showerror("페어링 해제",str(e),parent=win)
        manage=ttk.Frame(win.body);manage.pack(fill="x",padx=14)
        ttk.Button(manage,text="새로고침",command=lambda:refresh_peers(True)).pack(side="left")
        ttk.Button(manage,text="이름 변경",command=rename_peer).pack(side="left",padx=5)
        ttk.Button(manage,text="선택 기기 페어링 해제",command=remove_peer).pack(side="left")
        def live_refresh():
            if win.winfo_exists():
                refresh_peers(True);win.after(3000,live_refresh)
        win.after(3000,live_refresh)
        fg=tk.BooleanVar(value=control.config["foreground"])
        ttk.Checkbutton(win.body,text="승인 기기에 현재 프로그램 이름 보내기 (자동 프로필용)",variable=fg).pack(anchor="w",padx=12)
        def save_control():
            try:
                control.set_approved([records[i]["id"] for i in peers.curselection() if any(d["id"]==records[i]["id"] for d in devices())],fg.get())
                refresh_peers()
                messagebox.showinfo("PC 제어","권한 저장 완료",parent=win)
            except Exception as e: messagebox.showerror("PC 제어",str(e),parent=win)
        ttk.Button(win.body,text="기기 승인 저장",style="Accent.TButton",command=save_control).pack(anchor="w",padx=14,pady=7)
        ttk.Separator(win.body).pack(fill="x",padx=14,pady=4)
        ttk.Label(win.body,text="PC에서 승인한 사용자 동작",font=("Segoe UI",12,"bold")).pack(anchor="w",padx=14,pady=5)
        acts=tk.Listbox(win.body,height=6,exportselection=False);acts.pack(fill="both",expand=True,padx=14,pady=4)
        def refresh():
            acts.delete(0,"end")
            names=display_names(control.config["actions"],"동작","label")
            for a in control.config["actions"]: acts.insert("end",names[a["id"]]+" · "+({"app":"프로그램","keys":"단축키","website":"웹사이트","file":"파일","folder":"폴더","app_close":"프로그램 닫기"}.get(a["kind"],"동작")))
        def add(kind):
            if kind=="website":
                from deskpanel_studio import choose_website
                row=choose_website(win)
                if row:
                    try:control.add(row[0],kind,row[1]);refresh()
                    except (OSError,ValueError) as e:messagebox.showerror("동작 등록",str(e),parent=win)
                return
            label=askstring("동작 이름","버튼 이름",parent=win)
            if not label:return
            from deskpanel_studio import choose_program, capture_shortcut
            if kind=="file":val=filedialog.askopenfilename(parent=win)
            elif kind=="folder":val=filedialog.askdirectory(parent=win)
            elif kind=="app_close":val=filedialog.askopenfilename(parent=win,filetypes=[("프로그램","*.exe")])
            else:val=choose_program(win) if kind=="app" else capture_shortcut(win)
            if not val:return
            try: control.add(label,kind,val);refresh()
            except Exception as e:messagebox.showerror("동작 등록",str(e),parent=win)
        def remove():
            sel=acts.curselection()
            if sel:control.remove(control.config["actions"][sel[0]]["id"]);refresh()
        buttons=ttk.Frame(win.body);buttons.pack(fill="x",padx=14,pady=(4,14))
        ttk.Button(buttons,text="프로그램 등록",command=lambda:add("app")).pack(side="left")
        ttk.Button(buttons,text="단축키 등록",command=lambda:add("keys")).pack(side="left",padx=5)
        ttk.Button(buttons,text="웹사이트 등록",command=lambda:add("website")).pack(side="left",padx=5)
        ttk.Button(buttons,text="삭제",command=remove).pack(side="left")
        extra=ttk.Frame(win.body);extra.pack(fill="x",padx=14,pady=(0,10))
        for kind,label in (("file","파일 등록"),("folder","폴더 등록"),("app_close","프로그램 닫기 등록")):
            ttk.Button(extra,text=label,command=lambda k=kind:add(k)).pack(side="left",padx=(0,5))
        refresh();center_dialog(win,root)

    def setup_firewall():
        nonlocal firewall_busy
        if firewall_busy:return
        port=server.server_address[1]
        if not messagebox.askyesno("USB 방화벽 설정",
            f"활성 USB 테더링 어댑터의 TCP {port}만 허용합니다.\n"
            "USB 로컬 서브넷과 Public/Private 프로필로 제한하며 다른 방화벽 규칙이나 인터넷 경로는 변경하지 않습니다.\n"
            "Windows 관리자 승인 화면을 표시할까요?",parent=root):return
        firewall_busy=True
        def task():
            try:
                from deskpanel_usb_firewall import setup_usb_firewall
                setup_usb_firewall(port)
                post(lambda:firewall_done(None))
            except Exception as exc:
                error=str(exc)
                post(lambda:firewall_done(error))
        threading.Thread(target=task,daemon=True,name="usb-firewall-setup").start()

    def firewall_done(error):
        nonlocal firewall_busy
        firewall_busy=False
        if exiting:return
        from deskpanel_routes import log_line
        if error:
            log_line("USB 방화벽 설정 실패/취소: "+error)
            messagebox.showerror("USB 방화벽",error,parent=root)
        else:
            log_line(f"USB 방화벽 설정 완료 · TCP {server.server_address[1]} · USB 로컬 서브넷")
            messagebox.showinfo("USB 방화벽","설정 완료. 앱에서 USB LIVE로 전환되는지 확인하세요.",parent=root)

    def show_pair():
        nonlocal qr_window
        if qr_window is not None and qr_window.winfo_exists():
            qr_window.lift()
            from deskpanel_native_dialog_owner import present_popup
            present_popup(qr_window,root);return
        urls=pair_urls()
        if not urls: return
        win=popup(root)
        qr_window=win
        win.title("DeskPanel · PC 연결")
        if root.winfo_viewable():win.transient(root)
        win.configure(bg=BG)
        win.iconphoto(True,root_photo)
        win.resizable(False,False)
        tk.Label(win.body,text="DeskPanel 앱 → PC 연결 설정 → QR 스캔",bg=BG,fg=TEXT,font=(FONT,11,"bold")).pack(padx=16,pady=(12,4))
        tk.Label(win.body,text="일회용 페어링 코드는 발급 후 5분간 유효합니다.",bg=BG,fg=MUTED,font=(FONT,10)).pack(padx=16,pady=4)
        selected=tk.StringVar(value=urls[0])
        picker=RoundedCombobox(win.body,textvariable=selected,values=urls,state="readonly",width=48)
        picker.pack(padx=16,pady=6)
        mode=tk.StringVar(value="app")
        modes=ttk.Frame(win.body)
        modes.pack(padx=16,pady=4)
        ttk.Radiobutton(modes,text="앱 연결",variable=mode,value="app").pack(side="left",padx=8)
        ttk.Radiobutton(modes,text="브라우저 연결",variable=mode,value="web").pack(side="left",padx=8)
        image=tk.Label(win.body)
        image.pack(padx=16,pady=8)
        def redraw(*_):
            qr=qrcode.QRCode(box_size=5,border=4)
            qr.add_data(app_pair_link(selected.get()) if mode.get()=="app" else selected.get())
            qr.make(fit=True)
            im=qr.make_image().convert("RGB")
            image.photo=ImageTk.PhotoImage(im)
            image.configure(image=image.photo)
        picker.bind("<<ComboboxSelected>>",redraw)
        mode.trace_add("write",redraw)
        redraw()
        def copy():
            win.clipboard_clear(); win.clipboard_append(selected.get())
        ttk.Button(win.body,text="웹 주소 복사",style="Accent.TButton",command=copy).pack(pady=6)
        def refresh():
            new=pair_urls()
            picker.configure(values=new)
            selected.set(new[0])
            redraw()
        ttk.Button(win.body,text="새 페어링 코드",command=refresh).pack(pady=(0,6))
        ttk.Button(win.body,text="USB 방화벽 설정",command=setup_firewall).pack(pady=(0,6))
        ttk.Button(win.body,text="연결 기기 관리 / 제어 승인",command=show_control).pack(pady=(0,12))
        center_dialog(win,root);win.lift()

    def check(manual=False):
        nonlocal busy
        if not can_update:
            if manual: messagebox.showinfo("DeskPanel","배포용 서명된 EXE에서 자동 업데이트를 사용할 수 있습니다.",parent=root)
            return
        if busy:
            if manual: notify("업데이트 확인 중입니다.")
            return
        busy=True
        def task():
            try:
                blocked=None
                if not manual:
                    try: blocked=(Path(data_dir)/"update-blocked.txt").read_text(encoding="utf-8").strip()
                    except OSError: pass
                choice=available_update()
                tag=choice[0] if choice else ""
                post(lambda: set_latest(tag))
                result=fetch_update(data_dir,blocked,choice=choice) if choice and (auto or manual) else None
                post(lambda: complete(result,manual,None))
            except Exception as exc:
                error=str(exc)
                post(lambda: complete(None,manual,error))
        threading.Thread(target=task,daemon=True).start()

    def set_latest(tag):
        nonlocal latest_version
        latest_version=tag

    def complete(result,manual,error):
        nonlocal busy
        busy=False
        if exiting: return
        if error:
            if manual: messagebox.showerror("DeskPanel 업데이트",error,parent=root)
            else: print("Update check failed:",error,flush=True)
            return
        if not result:
            if manual: messagebox.showinfo("DeskPanel",f"현재 버전 {VERSION} · 업데이트 없음",parent=root)
            return
        if not auto and not manual: return
        staged,envelope=result
        if manual and not messagebox.askyesno("DeskPanel 업데이트",f"{envelope['manifest']['version']} 설치 후 자동 재실행할까요?",parent=root):
            return
        try:
            launch_update(staged,envelope,data_dir,original_args)
            notify("업데이트 후 자동으로 다시 실행됩니다.")
            quit_agent()
        except Exception as exc:
            if manual: messagebox.showerror("DeskPanel 업데이트",str(exc),parent=root)
            else: print("Update start failed:",exc,flush=True)

    def setup_driver(manual=False):
        nonlocal driver_busy
        if not can_startup or sampler is None or not sampler.cpu_driver_needed():
            if manual:
                from deskpanel_sensors import driver_installed
                state = driver_installed()
                messagebox.showinfo("CPU 온도", ("PawnIO 드라이버가 이미 등록되어 있습니다. 중복 설치하지 않습니다." if state is True else "추가 드라이버 설치가 필요하지 않거나 아직 센서를 확인 중입니다.") + "\n센서 상태: " + (str(sampler.sensor_status) if sampler else "unknown"),parent=root)
            return
        if driver_busy: return
        if not manual and driver_marker.exists(): return
        try: driver_marker.write_text("1", encoding="ascii")
        except OSError:
            if not manual: return
        if not messagebox.askyesno("CPU 온도 센서",
                "CPU 온도 센서 접근에 공식 PawnIO 드라이버가 필요합니다.\n"
                "공식 설치 파일을 다운로드하고 Windows 관리자 승인 화면을 표시할까요?\n"
                "설치하지 않아도 PC 모니터는 계속 작동합니다.",parent=root):
            return
        driver_busy=True
        def task():
            try:
                from deskpanel_sensors import install_driver
                install_driver()
                sampler.sensor_reader.restart()
                post(lambda: driver_done(None))
            except Exception as exc:
                error=str(exc)
                post(lambda: driver_done(error))
        threading.Thread(target=task,daemon=True).start()

    def driver_done(error):
        nonlocal driver_busy
        driver_busy=False
        if exiting: return
        if error: messagebox.showerror("CPU 온도 드라이버", error,parent=root)
        else: notify("드라이버 설치 완료. CPU 온도를 다시 확인합니다.")

    def setup_permission(manual=False, remove=False):
        nonlocal bridge_busy
        if not can_startup or sampler is None or bridge_busy:
            return
        from deskpanel_sensors import driver_installed
        if not remove and driver_installed() is not True:
            if manual: setup_driver(True)
            return
        if not manual and (sampler.sensor_status != "permission_required" or sampler.cpu_temp_source == "lhm" or permission_marker.exists()):
            return
        try: permission_marker.write_text("1",encoding="ascii")
        except OSError:
            if not manual: return
        msg = ("자동 CPU 온도 수집 작업을 제거할까요? 관리자 승인이 필요합니다." if remove else
               "CPU 온도 수집 전용 모듈을 Program Files에 설치하고 로그인 시 자동 실행합니다.\n"
               "최초 1회 관리자 승인이 필요하며 DeskPanel 네트워크 서버는 일반 권한으로 유지됩니다.\n"
               "현재 로그인한 관리자 계정으로 승인해 주세요. 진행할까요?")
        if not messagebox.askyesno("CPU 온도 권한",msg,parent=root): return
        bridge_busy=True
        def task():
            try:
                from deskpanel_sensor_bridge import setup_bridge
                setup_bridge(remove)
                sampler.sensor_reader.restart()
                post(lambda: bridge_done(None, remove))
            except Exception as exc:
                error=str(exc)
                post(lambda: bridge_done(error, remove))
        threading.Thread(target=task,daemon=True).start()

    def bridge_done(error, remove):
        nonlocal bridge_busy
        bridge_busy=False
        if exiting: return
        if error: messagebox.showerror("CPU 온도 권한", error,parent=root)
        else: notify("CPU 온도 자동 수집 해제" if remove else "CPU 온도 권한 설정 완료. 센서를 확인합니다.")

    def check_driver():
        if exiting: return
        if can_startup:
            if not driver_marker.exists():
                setup_driver()
            setup_permission()
            root.after(15000,check_driver)

    def show_sensor_licenses():
        p=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))/"sensors"/"licenses"
        if p.is_dir():
            os.startfile(str(p))
        else:
            messagebox.showinfo("DeskPanel", "라이선스는 GitHub 저장소 sensor/licenses에서 확인하세요.",parent=root)

    connection = "\n".join(f"{label}  {url}" for label,url in connection_urls if label in ("Tailscale","LAN")) or "\n".join(url for _,url in connection_urls[:1])
    # Limit the dashboard to two addresses; the QR selector lists all adapters.
    connection="\n".join(connection.splitlines()[:2])
    def show_gpu_settings():
        if sampler is None:return
        with sampler.lock:
            rows=[dict(g) for g in sampler.gpus];selected=sampler.gpu_display_ids
        if not rows:
            messagebox.showinfo("GPU 표시 설정","아직 감지된 GPU가 없습니다. 잠시 후 다시 확인하세요.",parent=root);return
        win=popup(root);win.title("GPU 표시 설정")
        if root.winfo_viewable():win.transient(root)
        ttk.Label(win.body,text="앱에 표시할 GPU를 선택하세요. 발열 감지는 모든 GPU를 사용합니다.",padding=12,wraplength=460).pack()
        area=ttk.Frame(win.body);area.pack(fill="both",expand=True,padx=14,pady=4)
        checks=[]
        for g in rows:
            var=tk.BooleanVar(win,value=selected is None or g["id"] in selected)
            checks.append((g["id"],var))
            name=g["name"]
            ttk.Checkbutton(area,text=name,variable=var).pack(anchor="w",pady=3)
        def save_selection(ids):
            try:sampler.set_gpu_display(ids)
            except (OSError,ValueError) as e:messagebox.showerror("GPU 표시 설정",str(e),parent=win);return
            win.destroy()
        footer=ttk.Frame(win.body);footer.pack(pady=12)
        ttk.Button(footer,text="모두 자동 표시",command=lambda:save_selection(None)).pack(side="left",padx=4)
        ttk.Button(footer,text="선택 적용",style="Accent.TButton",command=lambda:save_selection([gid for gid,var in checks if var.get()])).pack(side="left",padx=4)
        ttk.Button(footer,text="취소",command=win.destroy).pack(side="left",padx=4)
        center_dialog(win,root);win.grab_set()

    dashboard=build_dashboard(root,VERSION,root_photo,show_pair=show_pair,check_update=lambda:check(True),
        toggle_auto=toggle,toggle_startup=toggle_startup,setup_permission=lambda:setup_permission(True),
        setup_driver=lambda:setup_driver(True),remove_permission=lambda:setup_permission(True,True),
        show_logs=show_logs,show_control=show_control,quit_agent=quit_agent,hide=hide_dashboard,can_update=can_update,can_startup=can_startup,layouts=layouts,control=control,devices=devices,setup_firewall=setup_firewall,show_gpu_settings=show_gpu_settings)
    def refresh_dashboard():
        if exiting: return
        if root.state()!="withdrawn" or (web_preview is not None and web_preview.visible):
            source=getattr(sampler,"cpu_temp_source","unavailable")
            state=getattr(sampler,"sensor_status","waiting")
            if source=="embedded_lhm": detail="내장 CPU 센서 · 정상 측정 중"
            elif source in ("lhm","wmi","psutil"): detail="CPU 온도 · 정상 측정 중"
            elif state=="permission_required": detail="최초 1회 CPU 온도 권한 설정 필요"
            elif state=="driver_missing": detail="PawnIO 드라이버 설치 필요"
            else: detail="측정 대기 / 사용 불가"
            active_routes=routes()
            labels={"usb":"USB","lan":"LAN","tailscale":"Tailscale"}
            live_addresses="\n".join(f'{labels.get(r["kind"],r["kind"])}  http://{r["ip"]}:{server.server_address[1]}/' for r in active_routes[:3])
            render=web_preview.update if web_preview is not None else dashboard
            render(sampler.snapshot() if sampler else None,connection=live_addresses or connection,paired=paired_count(),
                      auto=auto,startup=startup,sensor=detail,busy=busy,latest=latest_version,**({"can_update":can_update,"can_startup":can_startup} if web_preview is not None else {}))
        root.after(1000,refresh_dashboard)

    img=make_icon(64)
    def item(label,fn,**kw):
        return pystray.MenuItem(label,lambda *_:post(fn),**kw)
    icon=pystray.Icon("DeskPanelStudio",img,f"DeskPanel Studio {VERSION}",
        pystray.Menu(item("관리 화면 열기",show_dashboard,default=True),
                     item("PC 연결 / QR",lambda:native_dialog(show_pair)),
                     item("PC 제어 권한 설정",lambda:native_dialog(show_control)),
                     item("USB 방화벽 설정",lambda:native_dialog(setup_firewall)),
                     item("지금 업데이트 확인",lambda:check(True),enabled=can_update),
                     item("자동 업데이트",toggle,checked=lambda _: auto,enabled=can_update),
                     item("Windows 로그인 시 자동 실행",toggle_startup,checked=lambda _: startup,enabled=can_startup),
                     item("CPU 온도 드라이버 설정",lambda:setup_driver(True),enabled=can_startup),
                     item("CPU 온도 권한 설정",lambda:setup_permission(True),enabled=can_startup),
                     item("CPU 온도 자동 수집 해제",lambda:setup_permission(True,True),enabled=can_startup),
                     item("센서 오픈소스 라이선스",show_sensor_licenses),
                     item("진단 로그",lambda:native_dialog(show_logs)),
                     item("종료",quit_agent)))
    def drain():
        if exiting:return
        try:
            while True:
                fn=events.get_nowait()
                try: fn()
                except Exception as exc: notify(str(exc))
        except queue.Empty: pass
        if instance and instance.requested():
            show_dashboard()
        if not exiting: root.after(120,drain)
    def scheduled():
        if exiting:return
        check()
        root.after(6*60*60*1000,scheduled)
    def ready(tray):
        tray.visible=True
        def finish():
            if not hidden: show_dashboard()
            else: root.withdraw()
            refresh_dashboard()
            if health_file: Path(health_file).write_text("ready",encoding="utf-8")
            root.after(15000,scheduled)
            root.after(15000,check_driver)
        post(finish)
    try:
        icon.run_detached(setup=ready)
        root.after(100,drain)
        root.mainloop()
    finally:
        if web_preview is not None:web_preview.close()
        icon.stop()
        root.destroy()


