"""Windows notification-area agent UI. Server remains alive while the icon runs."""
import ctypes
import json
import os
from pathlib import Path
from deskpanel.resources import asset_root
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
    from deskpanel.studio.dialog import popup, configure_theme, messagebox, center_dialog
    from deskpanel.studio.support_dialogs import build_pair_dialog, build_logs_dialog, build_gpu_dialog, cpu_status_details
    import pystray
    from PIL import ImageTk
    from deskpanel.studio.branding import make_icon
    from deskpanel.windows.startup import get_startup, set_startup, initialize_startup
    from deskpanel.studio.window import build_dashboard
    from deskpanel.windows.desktop import LOG
    from deskpanel.windows.update import VERSION, SIGNER_SHA256, available_update, fetch_update, launch_update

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
        from deskpanel.studio.dialog_owner import file_dialog_active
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
                    from deskpanel.studio.webview import PreviewHost,StudioBridge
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
        from deskpanel.studio.dialog_owner import file_dialog_active
        if file_dialog_active(root):return
        if control_window is not None and control_window.winfo_exists(): control_window.destroy()
        if qr_window is not None and qr_window.winfo_exists(): qr_window.destroy()
        if log_window is not None and log_window.winfo_exists(): log_window.destroy()
        root.withdraw()

    def show_logs():
        nonlocal log_window
        if log_window is not None and log_window.winfo_exists():
            log_window.lift()
            from deskpanel.studio.dialog_owner import present_popup
            present_popup(log_window,root)
            return
        log_window=popup(root)
        log_window.title("DeskPanel · 진단 로그")
        if root.winfo_viewable():log_window.transient(root)
        build_logs_dialog(log_window,LOG.snapshot,devices,layouts,sampler)
        center_dialog(log_window,root)

    def show_control():
        nonlocal control_window
        if not control: return
        if control_window is not None and control_window.winfo_exists():
            control_window.lift()
            from deskpanel.studio.dialog_owner import present_popup
            present_popup(control_window,root);return
        from deskpanel.studio.control_dialog import build_control_dialog
        win=popup(root);control_window=win
        win.title("DeskPanel · PC 제어 권한")
        if root.winfo_viewable():win.transient(root)
        build_control_dialog(win,control,devices,rename_device,revoke_device)
        center_dialog(win,root)

    def setup_firewall():
        nonlocal firewall_busy
        if firewall_busy:return
        port=server.server_address[1]
        if not messagebox.askyesno("USB 방화벽 설정",
            f"활성 USB 테더링 어댑터의 TCP {port}만 허용합니다.\n"
            "USB 로컬 서브넷과 Public/Private 프로필로 제한하며 다른 방화벽 규칙이나 인터넷 경로는 변경하지 않습니다.\n"
            "Windows 관리자 승인 화면을 표시할까요?",parent=root,heading="USB 테더링 연결 허용",
            details=(("네트워크","활성 USB 테더링"),("허용 포트",f"TCP {port}"),("주소 범위","USB 로컬 서브넷"),("네트워크 프로필","Public / Private")),
            affirmative="승인 화면 열기",negative="취소",tone="warning"):return
        firewall_busy=True
        def task():
            try:
                from deskpanel.network.usb_firewall import setup_usb_firewall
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
        from deskpanel.network.routes import log_line
        if error:
            log_line("USB 방화벽 설정 실패/취소: "+error)
            messagebox.showerror("USB 방화벽",error,parent=root,heading="설정을 완료하지 못했습니다")
        else:
            log_line(f"USB 방화벽 설정 완료 · TCP {server.server_address[1]} · USB 로컬 서브넷")
            messagebox.showinfo("USB 방화벽","설정 완료. 앱에서 USB LIVE로 전환되는지 확인하세요.",parent=root,heading="USB 방화벽 설정 완료",tone="success")

    def show_pair():
        nonlocal qr_window
        if qr_window is not None and qr_window.winfo_exists():
            qr_window.lift()
            from deskpanel.studio.dialog_owner import present_popup
            present_popup(qr_window,root);return
        urls=pair_urls()
        if not urls: return
        win=popup(root)
        qr_window=win
        win.title("DeskPanel · PC 연결")
        if root.winfo_viewable():win.transient(root)
        win.iconphoto(True,root_photo)
        win.resizable(False,False)
        route_labels={url.split("#",1)[0]:label for label,url in connection_urls}
        build_pair_dialog(win,urls,pair_urls,app_pair_link,setup_firewall,show_control,route_labels=route_labels)
        center_dialog(win,root);win.lift()

    def check(manual=False):
        nonlocal busy
        if not can_update:
            if manual: messagebox.showinfo("DeskPanel","배포용 서명된 EXE에서 자동 업데이트를 사용할 수 있습니다.",parent=root,heading="자동 업데이트를 사용할 수 없습니다",tone="info")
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
            if manual: messagebox.showerror("DeskPanel 업데이트",error,parent=root,heading="업데이트를 완료하지 못했습니다")
            else: print("Update check failed:",error,flush=True)
            return
        if not result:
            if manual: messagebox.showinfo("DeskPanel",f"현재 버전 {VERSION} · 업데이트 없음",parent=root,heading="현재 최신 버전입니다",tone="success")
            return
        if not auto and not manual: return
        staged,envelope=result
        if manual and not messagebox.askyesno("DeskPanel 업데이트",f"{envelope['manifest']['version']} 설치 후 자동 재실행할까요?",parent=root,
                heading="새 업데이트 설치",details=(("현재 버전",VERSION),("설치 예정",envelope["manifest"]["version"])),
                affirmative="설치 및 재실행",negative="나중에",tone="info"):
            return
        try:
            launch_update(staged,envelope,data_dir,original_args)
            notify("업데이트 후 자동으로 다시 실행됩니다.")
            quit_agent()
        except Exception as exc:
            if manual: messagebox.showerror("DeskPanel 업데이트",str(exc),parent=root,heading="업데이트를 완료하지 못했습니다")
            else: print("Update start failed:",exc,flush=True)

    def setup_driver(manual=False):
        nonlocal driver_busy
        if not can_startup or sampler is None or not sampler.cpu_driver_needed():
            if manual:
                from deskpanel.monitoring.sensors import driver_installed
                state = driver_installed()
                messagebox.showinfo("CPU 온도", ("PawnIO 드라이버가 이미 등록되어 있습니다. 중복 설치하지 않습니다." if state is True else "추가 드라이버 설치가 필요하지 않거나 아직 센서를 확인 중입니다.") + "\n센서 상태: " + (str(sampler.sensor_status) if sampler else "unknown"),parent=root,
                    heading="CPU 온도 센서 상태",details=cpu_status_details(sampler,state),tone="info")
            return
        if driver_busy: return
        if not manual and driver_marker.exists(): return
        try: driver_marker.write_text("1", encoding="ascii")
        except OSError:
            if not manual: return
        if not messagebox.askyesno("CPU 온도 센서",
                "CPU 온도 센서 접근에 공식 PawnIO 드라이버가 필요합니다.\n"
                "공식 설치 파일을 다운로드하고 Windows 관리자 승인 화면을 표시할까요?\n"
                "설치하지 않아도 PC 모니터는 계속 작동합니다.",parent=root,heading="CPU 온도 센서 드라이버",
                details=(("공식 드라이버","PawnIO"),("Windows 관리자 승인","필요")),affirmative="드라이버 설치",negative="나중에",tone="warning"):
            return
        driver_busy=True
        def task():
            try:
                from deskpanel.monitoring.sensors import install_driver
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
        if error: messagebox.showerror("CPU 온도 드라이버", error,parent=root,heading="드라이버 설치를 완료하지 못했습니다")
        else: notify("드라이버 설치 완료. CPU 온도를 다시 확인합니다.")

    def setup_permission(manual=False, remove=False):
        nonlocal bridge_busy
        if not can_startup or sampler is None or bridge_busy:
            return
        from deskpanel.monitoring.sensors import driver_installed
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
        if not messagebox.askyesno("CPU 온도 권한",msg,parent=root,
                heading="CPU 온도 자동 수집 해제" if remove else "CPU 온도 자동 수집 권한",
                details=(("자동 CPU 온도 수집","해제"),("관리자 승인","필요")) if remove else
                        (("전용 모듈","Program Files"),("자동 실행","로그인 시"),("네트워크 서버","일반 권한 유지")),
                affirmative="자동 수집 해제" if remove else "권한 설정",negative="취소",tone="warning"): return
        bridge_busy=True
        def task():
            try:
                from deskpanel.monitoring.sensor_bridge import setup_bridge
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
        if error: messagebox.showerror("CPU 온도 권한", error,parent=root,heading="CPU 온도 권한 설정을 완료하지 못했습니다")
        else: notify("CPU 온도 자동 수집 해제" if remove else "CPU 온도 권한 설정 완료. 센서를 확인합니다.")

    def check_driver():
        if exiting: return
        if can_startup:
            if not driver_marker.exists():
                setup_driver()
            setup_permission()
            root.after(15000,check_driver)

    def show_sensor_licenses():
        p=asset_root()/"sensors"/"licenses"
        if p.is_dir():
            os.startfile(str(p))
        else:
            messagebox.showinfo("DeskPanel", "라이선스는 GitHub 저장소 sensor/licenses에서 확인하세요.",parent=root,heading="센서 라이선스",tone="info")

    connection = "\n".join(f"{label}  {url}" for label,url in connection_urls if label in ("Tailscale","LAN")) or "\n".join(url for _,url in connection_urls[:1])
    # Limit the dashboard to two addresses; the QR selector lists all adapters.
    connection="\n".join(connection.splitlines()[:2])
    def show_gpu_settings():
        if sampler is None:return
        with sampler.lock:
            rows=[dict(g) for g in sampler.gpus];selected=sampler.gpu_display_ids
        if not rows:
            messagebox.showinfo("GPU 표시 설정","아직 감지된 GPU가 없습니다. 잠시 후 다시 확인하세요.",parent=root,heading="GPU를 아직 감지하지 못했습니다",tone="info");return
        win=popup(root);win.title("GPU 표시 설정")
        if root.winfo_viewable():win.transient(root)
        build_gpu_dialog(win,rows,selected,sampler.set_gpu_display)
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


