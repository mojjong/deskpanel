"""Opt-in, per-device, locally approved Windows controls. No shell or remote paths."""
import ctypes
import json
import os
from pathlib import Path
import re
import secrets
import hmac
import subprocess
import threading
import time
import uuid
from deskpanel.control.app_icon import extract_icon, digest
from deskpanel.control.programs import resolve_program, local_path, validate_arguments
from deskpanel.control.pointer import PointerSessions, inject_mouse
from deskpanel.control.power import execute_power
from deskpanel.control.websites import website_fields, open_website, extract_favicon
from deskpanel.studio.button_icons import file_icon
from deskpanel.control.local_targets import target_fields, open_local, close_program, target_icon, CloseRequestError, auto_close_id, track_launch, close_automatic

BASE = {
    "volume_up": ("볼륨 업", "+", (0xAF,)),
    "volume_down": ("볼륨 다운", "−", (0xAE,)),
    "mute": ("음소거", "♫", (0xAD,)),
    "previous": ("이전 곡", "⏮", (0xB1,)),
    "play_pause": ("재생 / 정지", "▶", (0xB3,)),
    "next": ("다음 곡", "⏭", (0xB0,)),
}
EXTRA = {
    "desktop": ("바탕화면", "⊞", (0x5B, 0x44)),
    "capture": ("화면 캡처", "▣", (0x5B, 0x10, 0x53)),
    "desktop_left": ("이전 데스크톱", "←", (0x5B, 0x11, 0x25)),
    "desktop_right": ("다음 데스크톱", "→", (0x5B, 0x11, 0x27)),
    "desktop_create": ("새 데스크톱", "+", (0x5B, 0x11, 0x44)),
    "desktop_close": ("데스크톱 닫기", "×", (0x5B, 0x11, 0x73)),
    "desktop_view": ("작업 보기", "▣", (0x5B, 0x09)),
}
POWER = {
    "power_shutdown": ("PC 종료", "⏻", "shutdown"),
    "power_restart": ("PC 재시작", "↻", "restart"),
    "power_sleep": ("PC 절전", "☾", "sleep"),
    "power_lock": ("PC 잠금", "▣", "lock"),
}
CONFIRM_POWER = {"power_shutdown","power_restart"}
CONFIRM_TTL = 30
ID = re.compile(r"^[a-z0-9_]{1,48}$")
MODIFIERS = {"CTRL":0x11,"ALT":0x12,"SHIFT":0x10,"WIN":0x5B}
KEYS = {**MODIFIERS,
        **{chr(k): k for k in range(0x41,0x5B)}, **{str(k):0x30+k for k in range(10)},
        **{"F"+str(k):0x6f+k for k in range(1,13)},
        **{"NUM"+str(k):0x60+k for k in range(10)},
        "NUMMULTIPLY":0x6A,"NUMADD":0x6B,"NUMSUBTRACT":0x6D,"NUMDECIMAL":0x6E,"NUMDIVIDE":0x6F,
        "BACKSPACE":0x08,"TAB":0x09,"ENTER":0x0D,"ESC":0x1B,"SPACE":0x20,
        "PAGEUP":0x21,"PAGEDOWN":0x22,"END":0x23,"HOME":0x24,
        "LEFT":0x25,"UP":0x26,"RIGHT":0x27,"DOWN":0x28,"INSERT":0x2D,"DELETE":0x2E}
KEY_NAMES = {v:k for k,v in KEYS.items()}
EXTENDED_KEYS = {0x21,0x22,0x23,0x24,0x25,0x26,0x27,0x28,0x2D,0x2E,0x5B,0x6F}

def parse_shortcut(text):
    parts=[p.strip().upper() for p in text.split("+")]
    aliases={"CONTROL":"CTRL","RETURN":"ENTER","ESCAPE":"ESC","PGUP":"PAGEUP","PGDN":"PAGEDOWN","DEL":"DELETE"}
    parts=[aliases.get(p,p) for p in parts]
    if not 1 <= len(parts) <= 4 or len(set(parts))!=len(parts) or not all(p in KEYS for p in parts):
        raise ValueError("지원 키: A~Z, 0~9, F1~F12, 방향키, NUM0~9 등")
    if any(p not in MODIFIERS for p in parts[:-1]) or parts[-1] in MODIFIERS:
        raise ValueError("보조키 없이 일반 키 하나 또는 보조키 + 일반 키")
    mods=set(parts[:-1]);last=parts[-1]
    if "WIN" in mods or ("ALT" in mods and last in ("F4","F2")) or ({"CTRL","ALT"}<=mods and last=="DELETE") or ({"CTRL","SHIFT"}<=mods and last=="ESC") or ("CTRL" in mods and last=="ESC"):
        raise ValueError("Windows 키 및 시스템 보안/종료 단축키는 지원하지 않습니다.")
    return [MODIFIERS[m] for m in ("CTRL","ALT","SHIFT") if m in mods]+[KEYS[last]]

def normal_windows():
    if os.name!="nt": return False
    try: return not bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError: return False

def send_keys(keys):
    u=ctypes.windll.user32
    pushed=[]
    try:
        for key in keys:
            u.keybd_event(key,0,1 if key in EXTENDED_KEYS else 0,0); pushed.append(key)
    finally:
        for key in reversed(pushed):
            u.keybd_event(key,0,2 | (1 if key in EXTENDED_KEYS else 0),0)

def execute(action):
    if not normal_windows(): raise RuntimeError("Windows 일반 권한 실행 필요")
    if action["kind"]=="keys":
        if action.get("target_process") and foreground()!=action["target_process"]:
            raise ValueError("대상 프로그램이 활성화되지 않았습니다.")
        send_keys(action["keys"])
    elif action["kind"] in ("file","folder"):
        open_local(action)
    elif action["kind"]=="auto_close":
        return close_automatic(action["target"])
    elif action["kind"]=="app_close":
        return close_program(action["path"])
    elif action["kind"]=="power":
        execute_power(action["operation"])
    elif action["kind"]=="website":
        open_website(action)
    elif action["kind"]=="app":
        p=local_path(action["path"],".exe")
        args=validate_arguments(p,action.get("arguments",""))
        cwd=local_path(action["cwd"],directory=True) if action.get("cwd") else p.parent
        # Use the exact locally approved Windows argument string; no shell, no remote argument input.
        command=subprocess.list2cmdline([str(p)])+(" "+args if args else "")
        proc=subprocess.Popen(command,executable=str(p),cwd=str(cwd),shell=False,
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if action.get("id"):track_launch(action,proc.pid)
    else: raise ValueError("unknown_action")

def foreground():
    if os.name!="nt": return ""
    try:
        import psutil
        u=ctypes.windll.user32
        u.GetForegroundWindow.restype=ctypes.c_void_p
        pid=ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()),ctypes.byref(pid))
        return psutil.Process(pid.value).name().lower()[:100]
    except Exception: return ""

class ControlService:
    def __init__(self,data_dir,runner=execute,available=normal_windows,icon_extractor=extract_icon, favicon_extractor=extract_favicon, pointer_runner=inject_mouse):
        self.path=Path(data_dir)/"control.json"
        self.runner=runner
        self.icon_extractor=icon_extractor
        self.favicon_extractor=favicon_extractor
        self.icon_lock=threading.Lock()
        self.available=available
        self.lock=threading.RLock()
        self.last=0.0
        self.seen={}
        self.confirmations={}
        self.pointer=PointerSessions()
        self.pointer_runner=pointer_runner
        self.config={"approved":[],"actions":[],"foreground":False}
        try:
            cfg=json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(cfg,dict):
                self.config["approved"]=[x for x in cfg.get("approved",[]) if isinstance(x,str)][:100]
                self.config["foreground"]=cfg.get("foreground") is True
                for a in cfg.get("actions",[])[:50]:
                    if isinstance(a,dict) and ID.fullmatch(str(a.get("id",""))) and a.get("kind") in ("keys","app","website","file","folder","app_close"):
                        self.config["actions"].append(a)
        except (OSError,ValueError,TypeError,AttributeError): pass

    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.config,ensure_ascii=False,indent=2),encoding="utf-8")
        os.replace(tmp,self.path)

    def approved(self,device):
        return bool(device and self.available() and device.get("id") in self.config["approved"])

    def set_approved(self,ids,foreground_enabled):
        with self.lock:
            self.confirmations.clear()
            self.pointer.clear()
            self.config["approved"]=list(dict.fromkeys(ids))[:100]
            self.config["foreground"]=bool(foreground_enabled)
            self.save()

    def add(self,name,kind,value):
        program=resolve_program(value) if kind=="app" else None
        website=website_fields(value) if kind=="website" else None
        target=target_fields(kind,value) if kind in ("file","folder","app_close") else None
        if program and Path(program["path"]).name.casefold()=="shutdown.exe":
            raise ValueError("PC 종료/재시작 기본 동작을 선택하세요.")
        with self.lock:
            if len(self.config["actions"])>=50: raise ValueError("최대 50개 등록")
            name=str(name).strip()[:35]
            if not name: raise ValueError("이름을 입력하세요.")
            a={"id":"custom_"+uuid.uuid4().hex[:16],"label":name,"icon":"◇","kind":kind}
            if kind=="keys": a["keys"]=parse_shortcut(value)
            elif kind=="app":
                a.update(program)
            elif kind=="website":
                a.update(website);a["icon"]="◎"
            elif target is not None:
                a.update(target);a["icon"]="×" if kind=="app_close" else "▣"
                if kind in ("file","folder"):
                    data=target_icon(kind,a["path"])
                    if data:a.update(icon_data=data,icon_digest=digest(data))
            else: raise ValueError("지원되지 않는 등록 형식")
            self.config["actions"].append(a)
            try:self.save()
            except Exception:
                self.config["actions"].remove(a)
                raise
        if kind=="website":
            # Network I/O must never block the local editor or the control lock.
            threading.Thread(target=self.fill_icons,kwargs={"action_id":a["id"],"wait":True},daemon=True).start()
        elif kind=="app":
            if self.icon_lock.locked():
                threading.Thread(target=self.fill_icons,kwargs={"action_id":a["id"],"wait":True},daemon=True).start()
            else:
                self.fill_icons(action_id=a["id"],wait=True)
        return a["id"]

    def fill_icons(self,action_id=None,wait=False):
        """Migrate missing icons; one worker, extraction outside the control lock."""
        if not self.icon_lock.acquire(blocking=wait):
            return 0
        try:
            with self.lock:
                pending=[(a["id"],a["kind"],a.get("url","") if a["kind"]=="website" else a.get("path","")) for a in self.config["actions"]
                         if a["kind"] in ("app","website","file","folder") and (action_id is None or a["id"]==action_id)
                         and not a.get("icon_data")]
            count=0
            for aid,kind,path in pending:
                try: data=target_icon(kind,path) if kind in ("file","folder") else (self.favicon_extractor if kind=="website" else self.icon_extractor)(path)
                except Exception: continue
                if not isinstance(data,str) or not data.startswith("data:image/png;base64,") or len(data)>33000:continue
                with self.lock:
                    current=next((a for a in self.config["actions"] if a["id"]==aid and a["kind"]==kind and a.get("url" if kind=="website" else "path")==path),None)
                    if current is not None and not current.get("icon_data"):
                        current["icon_data"]=data;current["icon_digest"]=digest(data)
                        try:self.save()
                        except OSError:
                            current.pop("icon_data",None);current.pop("icon_digest",None);continue
                        count+=1
            return count
        finally:self.icon_lock.release()

    def app_icon(self,device,aid,expected,visible_ids=()):
        with self.lock:
            if not self.approved(device) and (not device or aid not in visible_ids):
                return 403,{"error":"control_not_approved"}
            a=self.actions().get(aid)
            if not a or a.get("kind") not in ("app","website","file","folder") or not a.get("icon_data") or a.get("icon_digest")!=expected:
                return 404,{"error":"icon_not_found"}
            return 200,{"id":aid,"digest":expected,"image":a["icon_data"]}

    def remove(self,aid):
        with self.lock:
            self.config["actions"]=[a for a in self.config["actions"] if a["id"]!=aid]
            self.save()

    def actions(self):
        result={k:{"id":k,"label":v[0],"icon":v[1],"kind":"keys","keys":list(v[2])}
                for k,v in {**BASE,**EXTRA}.items()}
        result.update({k:{"id":k,"label":v[0],"icon":v[1],"kind":"power","operation":v[2]} for k,v in POWER.items()})
        result.update({a["id"]:a for a in self.config["actions"] if a["id"].startswith("custom_")})
        for row in list(result.values()):
            aid=auto_close_id(row)
            if aid:result[aid]={"id":aid,"label":("자동 닫기 · "+row["label"])[:35],"icon":"×","kind":"auto_close","target":row}
        return result

    def status(self,device,visible_ids=()):
        with self.lock:
            allowed=self.approved(device)
            return {"allowed":allowed,"available":self.available(),
                    **({"pointer_v":1,"pointer_gestures_v":1,"pointer_clock_v":1} if allowed else {}),
                    "device":device["id"] if device else "",
                    "actions":[{**{k:a[k] for k in ("id","label","icon")}, "kind":a["kind"], "file_icon":file_icon(a.get("path","")) if a["kind"]=="file" else "", "preset":bool(a.get("target_process")), "auto_close_id":auto_close_id(a), "automatic":a["kind"]=="auto_close", "pro":a["id"].startswith("custom_") and a["kind"]=="keys", "icon_digest":a.get("icon_digest","") if a["kind"] in ("app","website","file","folder") else ""} for a in self.actions().values() if a["kind"]!="auto_close" and (allowed or (device and a["id"] in visible_ids and a["kind"] in ("app","website","file","folder")))],
                    "foreground_enabled":bool(allowed and self.config["foreground"]),
                    "foreground":foreground() if allowed and self.config["foreground"] else ""}

    def run(self,device,body,pc_session=None):
        if isinstance(body,dict) and "pointer" in body:
            if not self.lock.acquire(blocking=False): return 429,{"error":"busy"}
            try:
                if not self.approved(device): return 403,{"error":"control_not_approved"}
                return self.pointer.run(device["id"],body,pc_session,int(time.monotonic()*1000),self.pointer_runner)
            finally: self.lock.release()
        if not isinstance(body,dict) or set(body) not in ({"id","actions"},{"id","actions","confirmation"}):
            return 400,{"error":"invalid_request"}
        rid=body["id"]; ids=body["actions"]; confirmation=body.get("confirmation")
        if "confirmation" in body and (not isinstance(confirmation,str) or not re.fullmatch(r"[0-9a-f]{48}",confirmation)):
            return 400,{"error":"invalid_confirmation"}
        if not isinstance(rid,str) or not ID.fullmatch(rid) or not isinstance(ids,list) or not 1<=len(ids)<=5 or not all(isinstance(a,str) and ID.fullmatch(a) for a in ids):
            return 400,{"error":"invalid_request"}
        if not self.lock.acquire(blocking=False): return 429,{"error":"busy"}
        try:
            if not self.approved(device): return 403,{"error":"control_not_approved"}
            actions=self.actions()
            if any(a not in actions for a in ids): return 400,{"error":"unknown_action"}
            if len(ids)!=1 and any(actions[a]["kind"]=="auto_close" for a in ids):return 400,{"error":"close_must_be_single"}
            if any(actions[a].get("target_process") and actions[a]["target_process"]!=foreground() for a in ids):
                return 409,{"error":"wrong_program"}
            if any(actions[a]["kind"]=="app" and Path(actions[a].get("path","")).name.casefold()=="shutdown.exe" for a in ids):
                return 400,{"error":"use_builtin_power"}
            # Never allow a power action to execute as part of a macro.
            power=any(a in POWER for a in ids)
            if power and len(ids)!=1: return 400,{"error":"power_must_be_single"}
            key=(device["id"],rid)
            if key in self.seen: return 409,{"error":"duplicate_request"}
            now=time.monotonic()
            self.confirmations={k:v for k,v in self.confirmations.items() if v[2]>now}
            if ids[0] in CONFIRM_POWER:
                if confirmation is None:
                    prior=self.confirmations.get(key)
                    if prior and prior[0]!=ids[0]:return 409,{"error":"confirmation_mismatch"}
                    if prior is None:
                        if len(self.confirmations)>=128:return 429,{"error":"busy"}
                        prior=(ids[0],secrets.token_hex(24),now+CONFIRM_TTL)
                        self.confirmations[key]=prior
                    return 428,{"error":"confirmation_required","confirmation":prior[1],"expires_in":int(prior[2]-now)}
                prior=self.confirmations.get(key)
                if not prior or prior[0]!=ids[0] or not hmac.compare_digest(prior[1],confirmation):
                    return 403,{"error":"confirmation_invalid"}
            elif confirmation is not None:
                return 400,{"error":"unexpected_confirmation"}
            if now-self.last<.35: return 429,{"error":"busy"}
            self.confirmations.pop(key,None)
            self.last=now
            self.seen[key]=now
            if len(self.seen)>256: self.seen.pop(next(iter(self.seen)))
            outcome={"ok":True}
            try:
                for a in ids:
                    result=self.runner(actions[a])
                    if actions[a]["kind"] in ("app_close","auto_close") and isinstance(result,dict):
                        for k in ("close_requested","close_failed"):outcome[k]=outcome.get(k,0)+result.get(k,0)
                    if len(ids)>1: time.sleep(.12)
            except CloseRequestError as e:return (403 if e.code=="close_blocked" else 409),{"error":e.code}
            except Exception: return 500,{"error":"action_failed"}
            return 200,outcome
        finally: self.lock.release()
