"""Native support popups: exact address/route, refresh, diagnostic and GPU semantics.

GUI tests use only TEST-NET addresses, injected callback data and no real
paired device, network, Windows service, update, clipboard, or driver action.
Optional --screenshots PATH captures the real synthetic Tk dialogs.
"""
import argparse
from pathlib import Path
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageGrab
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.studio.dialog import popup, configure_theme, center_dialog
from deskpanel.studio.tray import app_pair_link
import deskpanel.studio.support_dialogs as ui

URLS=["http://192.0.2.10:8765/#pair=DEMO-ONE","http://192.0.2.11:8765/#pair=DEMO-ONE"]
NEW=["http://192.0.2.11:8765/#pair=DEMO-TWO"]
GPUS=[{"id":"nvidia:1","name":"NVIDIA GeForce RTX 4070","vendor":"nvidia","temp_c":45.0},
      {"id":"intel:2","name":"Intel UHD Graphics 770","vendor":"intel","temp_c":39.0,"temp_source":"LHM"}]
DEVICES=[{"id":"dev-demo-a","name":"예시 태블릿","ack":12},{"id":"dev-demo-b","name":"예시 휴대폰","ack":7}]
SAMPLER=SimpleNamespace(cpu_temp_source="embedded_lhm",gpus=GPUS,
                        gpu_wddm_diagnostics=[{"names":["예시 GPU"],"temp_c":None}],lock=threading.Lock())
class Layouts:
    def get(self,device):
        return {"revision":12 if device=="dev-demo-a" else 8}

def pure_checks():
    visible=ui.pair_display_options(URLS,{URLS[0].split("#")[0]:"LAN"})
    assert visible[0].startswith("LAN") and all("DEMO-" not in value for value in visible)
    duplicates=ui.pair_display_options([URLS[0],URLS[0].replace("ONE","TWO")])
    assert len(set(duplicates))==2,duplicates
    assert ui.pair_payload(URLS[0],"app",app_pair_link)==app_pair_link(URLS[0])
    assert ui.pair_payload(URLS[0],"web",app_pair_link)==URLS[0]
    legacy="http://192.0.2.12:8765/#token=DEMO-LEGACY"
    assert ui.pair_payload(legacy,"app",app_pair_link)==legacy
    peers,sensors=ui.diagnostic_text(lambda:DEVICES,Layouts(),SAMPLER)
    for value in ("예시 태블릿","dev-demo-a","PC r12 / 앱 r12","PC r8 / 앱 r7"):
        assert value in peers,peers
    for value in ("CPU 센서: embedded_lhm","45.0°C (nvidia-smi)","39.0°C (LHM)","WDDM 조회: 예시 GPU · 온도 미제공"):
        assert value in sensors,sensors
    class BrokenLayouts:
        def get(self,_):raise OSError("synthetic")
    assert "PC r?" in ui.diagnostic_text(lambda:DEVICES,BrokenLayouts(),None)[0]
    assert "연결 기기가 없습니다." in ui.diagnostic_text(lambda:[],None,None)[0]
    amd=SimpleNamespace(gpus=[{"id":"amd:1","name":"예시 AMD","vendor":"amd","temp_c":None}])
    assert "미지원 / LHM·WDDM" in ui.diagnostic_text(lambda:[],None,amd)[1]
    status=ui.cpu_status_details(SimpleNamespace(sensor_status="ok",cpu_temp=46.0,cpu_temp_source="embedded_lhm"),True)
    assert ("CPU 온도","46.0°C") in status and ("수집 방식","embedded_lhm") in status
    assert not any(key=="CPU 온도" for key,_ in ui.cpu_status_details(None,None))
    print("PASS pure URL safety/mapping, app/web/legacy payload, complete diagnostic data/error/empty, cached CPU status")

def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)

def text(widget):
    try:return str(widget.cget("text"))
    except tk.TclError:return ""

def button(win,name):
    return next(w for w in walk(win) if hasattr(w,"invoke") and text(w)==name)

def screenshot(win,folder,name):
    if not folder:return
    # Own only the synthetic popup, no unrelated desktop region is saved.
    win.lift();win.update_idletasks();win.update()
    l,t=win.winfo_rootx(),win.winfo_rooty()
    w,h=win.winfo_width(),win.winfo_height()
    assert w>300 and h>150,(name,w,h)
    ImageGrab.grab(bbox=(l,t,l+w,t+h)).save(folder/name)
    print("Rendered",name,w,h)

def gui_checks(folder):
    if os.name!="nt" and not os.environ.get("DISPLAY"):
        print("SKIP graphical tests: no display");return
    if folder:folder.mkdir(parents=True,exist_ok=True)
    root=tk.Tk();root.withdraw();configure_theme(root)
    copies=[];qr_data=[];calls=[];refreshes=[]
    def qr(payload):
        qr_data.append(payload)
        try:return ui.make_qr_image(payload)
        except ImportError:
            # qrcode is a packaged dependency on Windows. Minimal CI may omit it;
            # keep the injection visibly synthetic while testing layout/behavior.
            fake=Image.new("RGB",(220,220),"white");draw=ImageDraw.Draw(fake)
            for y in range(4,40):
                for x in range(4,40):
                    if (x*x+3*y*y+x*y)%11<5:draw.rectangle((x*5,y*5,x*5+4,y*5+4),fill="black")
            draw.rectangle((72,96,148,124),fill="white")
            draw.text((82,104),"DEMO",fill="black")
            return fake
    def renew():
        refreshes.append(True)
        return NEW if len(refreshes)==1 else []
    try:
        win=popup(root);win.title("DeskPanel · PC 연결");win.resizable(False,False)
        pair=ui.build_pair_dialog(win,URLS,renew,app_pair_link,lambda:calls.append("firewall"),
                 lambda:calls.append("control"),route_labels={URLS[0].split("#")[0]:"LAN"},
                 qr_image=qr,copy_url=copies.append)
        center_dialog(win,root);root.update()
        screenshot(win,folder,"native-pair.png")
        assert pair["selected_url"]()==URLS[0] and qr_data[-1]==app_pair_link(URLS[0])
        assert not refreshes and not copies and not calls
        button(win,"브라우저 연결").invoke();root.update()
        assert pair["mode"].get()=="web" and qr_data[-1]==URLS[0]
        pair["picker"].current(1);pair["picker"].event_generate("<<ComboboxSelected>>");root.update()
        assert pair["selected_url"]()==URLS[1] and qr_data[-1]==URLS[1]
        button(win,"웹 주소 복사").invoke();assert copies==[URLS[1]]
        button(win,"USB 방화벽 설정").invoke();button(win,"연결 기기 관리 / 제어 승인").invoke();assert calls==["firewall","control"]
        button(win,"새 페어링 코드").invoke();root.update();assert pair["selected_url"]()==NEW[0] and qr_data[-1]==NEW[0] and len(refreshes)==1
        button(win,"새 페어링 코드").invoke();root.update();assert not pair["selected_url"]() and len(refreshes)==2
        assert button(win,"웹 주소 복사").instate(("disabled",))
        win.destroy();root.update()
        logs=["[NET] 연결 경로 목록: LAN\n[INFO] CPU Temp source: embedded_lhm"]
        win=popup(root);win.title("DeskPanel · 진단 로그")
        logui=ui.build_logs_dialog(win,lambda:logs[-1],lambda:DEVICES,Layouts(),SAMPLER)
        center_dialog(win,root);root.update()
        screenshot(win,folder,"native-diagnostics.png")
        assert "PC r12 / 앱 r12" in logui["peers"].get("1.0","end")
        assert "GPU 센서:" in logui["sensors"].get("1.0","end")
        assert logs[0] in logui["logs"].get("1.0","end")
        assert all(t.cget("state")=="disabled" for t in (logui["peers"],logui["sensors"],logui["logs"]))
        logs.append("updated synthetic log");button(win,"새로 고침").invoke();root.update()
        assert "updated synthetic log" in logui["logs"].get("1.0","end")
        win.destroy()
        saved=[]
        def save(ids):
            if ids==[]:raise ValueError("선택할 GPU가 필요합니다.")
            saved.append(ids)
        win=popup(root);win.title("GPU 표시 설정")
        gpu=ui.build_gpu_dialog(win,GPUS,[GPUS[0]["id"]],save);center_dialog(win,root);win.grab_set();root.update()
        screenshot(win,folder,"native-gpu-settings.png")
        checks=gpu["checks"];assert [v.get() for _,v in checks]==[True,False]
        checkbox=next(w for w in walk(win) if isinstance(w,ttk.Checkbutton) and text(w)==GPUS[0]["name"])
        checkbox.invoke();root.update()
        with patch.object(ui.messagebox,"showerror") as error:
            button(win,"선택 적용").invoke();root.update();assert error.called and not saved and win.winfo_exists()
        checkbox2=next(w for w in walk(win) if isinstance(w,ttk.Checkbutton) and text(w)==GPUS[1]["name"])
        checkbox2.invoke();root.update()
        assert not saved
        button(win,"선택 적용").invoke();root.update()
        assert saved==[[GPUS[1]["id"]]] and not win.winfo_exists()
        win=popup(root);ui.build_gpu_dialog(win,GPUS,None,save);root.update()
        button(win,"모두 자동 표시").invoke();root.update();assert saved[-1] is None
        win=popup(root);ui.build_gpu_dialog(win,GPUS,None,save);root.update()
        previous=list(saved);button(win,"취소").invoke();root.update();assert saved==previous
        print("PASS GUI pairing mode/route/renew/full URL copy/callback; diagnostic refresh/read only; GPU checked/empty error/explicit apply/auto/cancel")
    finally:
        root.destroy()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    pure_checks();gui_checks(args.screenshots)
