"""Opt-in Studio WebView2 preview. The tablet HTTP server is never involved."""
import copy
import json
import os
import queue
import re
import subprocess
import sys
import threading
from tkinter import TclError
from pathlib import Path
from deskpanel.resources import asset_root
from deskpanel.config.layout import default_layout, normalize_layout, default_button, DEVICE_ID
from deskpanel.studio.dialog_owner import register_owner,clear_owner,dismiss_popups,file_dialog_parent

LIMIT = 3_500_000
REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
SAFE_JS_INTEGER = (1 << 53) - 1
REGISTER_KINDS = {"shortcut":"keys", "program":"app"}

class StudioBridge:
    """Allowlisted local editor operations and paired layout CAS. Never runs actions."""
    def __init__(self, layouts, control, devices, root=None):
        self.layouts, self.control, self.devices, self.root = layouts, control, devices, root
        self.watched_device=None;self.watched_revision=None

    def rows(self):
        rows=[]
        for d in self.devices():
            if not isinstance(d,dict) or not isinstance(d.get("id"),str):continue
            ack=d.get("ack")
            rows.append({"id":d["id"],"name":str(d.get("name") or "기기")[:80],"live":bool(d.get("live")),
                         "ack":ack if type(ack) is int and 0<=ack<=SAFE_JS_INTEGER else -1})
        return rows

    def snapshot(self, sample, settings):
        # A bounded view model, not config records, pairing tokens or execution paths.
        hardware=(sample or {}).get("hardware") or {}
        from deskpanel.studio.window import inventory_label
        def metric(name,data,model=""):
            return {"name":name,"usage":data.get("usage_pct"),"temp":data.get("temp_c"),"model":model}
        result=[metric("CPU",(sample or {}).get("cpu") or {},inventory_label(hardware.get("cpu")))]
        result += [metric(str(g.get("name") or "GPU")[:70],g) for g in ((sample or {}).get("gpus") or [])[:4]]
        if len(result)==1:result.append(metric("GPU",{}))
        result.append(metric("RAM",(sample or {}).get("memory") or {},inventory_label(hardware.get("memory"))))
        from deskpanel.studio.window import inventory_label
        devices=self.rows()
        hint=None
        # Read just the selected paired device. Unchanged revision avoids copying
        # the full layout and never sends that layout with periodic metrics.
        if self.watched_device in {d["id"] for d in devices}:
            try:
                row=self.layouts.get(self.watched_device,self.watched_revision,self.watched_device)
                self.watched_revision=row["revision"]
                hint={"device":self.watched_device,"revision":self.watched_revision}
            except (OSError,ValueError,KeyError,TypeError):pass
        return {"type":"snapshot","metrics":result,"devices":devices,"settings":settings,
                "board":inventory_label(hardware.get("boards")),"layout_revision":hint}

    def actions(self):
        from deskpanel.studio.button_icons import action_icon,auto_image
        rows=[]
        with self.control.lock:
            for a in self.control.actions().values():
                if a["kind"]=="auto_close":continue
                icon=action_icon({"ids":[a["id"]],"label":a["label"]},a)
                image=auto_image({"icon_mode":"auto"},a)
                rows.append({"id":a["id"],"label":a["label"],"icon":a.get("icon","◇"),"kind":a["kind"],
                             "icon_key":icon,"image":image if isinstance(image,str) and len(image)<=33000 and image.startswith("data:image/png;base64,") else ""})
        return rows

    def register_action(self,msg):
        """Collect a new local action through a native dialog, never execute it.

        The request cannot provide a key sequence, filesystem path, or command.
        Only the selected paired device and the currently loaded layout revision
        are accepted; the editor retains ownership of its unsaved slot draft.
        """
        dev,revision,request_id,kind=(msg.get(k) for k in ("device","revision","request_id","kind"))
        if (not isinstance(dev,str) or not DEVICE_ID.fullmatch(dev) or
                type(revision) is not int or not 0<=revision<=SAFE_JS_INTEGER or
                not isinstance(request_id,str) or not REQUEST_ID.fullmatch(request_id)):
            return {"type":"error","message":"잘못된 요청"}
        def result(status,message,**extra):
            return {"type":"action_registered","device":dev,"revision":revision,
                    "request_id":request_id,"status":status,"message":message,**extra}
        if (set(msg)!={"type","device","revision","request_id","kind"} or
                not isinstance(kind,str) or kind not in REGISTER_KINDS or self.root is None):
            return result("error","지원하지 않는 동작 등록 요청입니다.")
        stale="편집 대상 또는 설정이 변경되었습니다. 다시 선택하세요."
        def valid_target():
            return (self.watched_device==dev and dev in {d["id"] for d in self.rows()}
                    and self.layouts.get(dev,revision,dev)["revision"]==revision)
        try:
            if not valid_target():return result("error",stale)
            from deskpanel.studio.control_dialog import register_action
            aid=register_action(self.root,self.control,kind,validate=valid_target)
            if aid is None:return result("cancelled","동작 등록 취소")
            # A phone may change its revision during a native picker or icon
            # extraction. Never assign a newly registered action to a stale slot.
            if not valid_target():
                return result("error","동작은 등록되었지만 설정이 변경되어 버튼에 추가하지 않았습니다.")
            actions=self.actions()
            if not isinstance(aid,str) or not aid.startswith("custom_") or not any(
                    a["id"]==aid and a["kind"]==REGISTER_KINDS[kind] for a in actions):
                return result("error","등록한 동작을 확인할 수 없습니다.")
            return result("ok","동작 등록 완료 · 저장 및 동기화 필요",id=aid,actions=actions)
        except (OSError,ValueError,KeyError,TypeError,TclError):
            # Do not forward arbitrary native exceptions (which may include paths).
            return result("error","동작을 등록할 수 없습니다. 설정을 확인해 주세요.")

    def auxiliary(self,msg):
        from deskpanel.config.presets import PRESETS,UserPresetStore,create_preset
        from deskpanel.config.profiles import make_backup,write_json,read_json,plan_restore,commit_actions
        from tkinter import filedialog
        dev=msg["device"]; typ=msg["type"]
        store=UserPresetStore(self.control.path.parent)
        def result(kind,**kw):return {"type":kind,"device":dev,**kw}
        if typ=="actions_refresh" and set(msg)=={"type","device"}:return result("action_list",actions=self.actions())
        if typ=="asset_validate" and set(msg)=={"type","device","image"}:
            from deskpanel.config.layout import image_data
            return result("image_valid",image=image_data(msg["image"]))
        if typ=="presets" and set(msg)=={"type","device"}:
            return result("presets",items=[
                {"id":k,"kind":"builtin","name":v[0],"targets":list(v[1]),"count":len(v[2])}
                for k,v in PRESETS.items()]+[
                {"id":k,"kind":"user","name":v["name"],"targets":[],"count":len(v.get("buttons",v.get("page",{}).get("buttons",[]))),"process":v.get("process",""),"recipe":v.get("buttons",[]) if "process" in v else []}
                for k,v in store.list().items()])
        if typ=="preset_add" and set(msg)=={"type","device","kind","id","process","layout"}:
            current=normalize_layout(msg["layout"])
            if len(current["pages"])>=12:raise ValueError("페이지 최대 12개")
            if msg["kind"]=="builtin":
                chosen=create_preset(self.control,msg["id"],msg["process"])
            elif msg["kind"]=="user" and msg["process"]=="":
                chosen=store.create_page(msg["id"],self.control)
            else:raise ValueError("프리셋 종류")
            normalized=normalize_layout({**current,"pages":current["pages"]+[chosen]})
            return result("preset_page",page=normalized["pages"][-1],actions=self.actions())
        if typ=="preset_save" and set(msg)=={"type","device","name","page"}:
            store.save(msg["name"],msg["page"])
            return result("notice",message="사용자 프리셋 저장 완료",refresh="presets")
        if typ=="preset_save" and set(msg)=={"type","device","name","process","buttons","id"}:
            key=msg["id"] or None
            store.save_program(msg["name"],msg["process"],msg["buttons"],key)
            return result("notice",message="프로그램 프리셋 저장 완료",refresh="presets")
        if typ=="preset_save" and set(msg)=={"type","device","id","name"}:
            row=store.list().get(msg["id"])
            if not row:raise ValueError("프리셋 없음")
            if "process" in row:store.save_program(msg["name"],row["process"],row["buttons"],msg["id"])
            else:store.save(msg["name"],row["page"],msg["id"])
            return result("notice",message="프리셋 이름 변경 완료",refresh="presets")
        if typ=="preset_delete" and set(msg)=={"type","device","id"}:
            store.delete(msg["id"])
            return result("notice",message="프리셋 삭제 완료",refresh="presets")
        if typ=="backup" and set(msg)=={"type","device","layout"} and self.root is not None:
            clean=normalize_layout(msg["layout"])
            with file_dialog_parent(self.root) as owner:
                p=filedialog.asksaveasfilename(parent=owner,defaultextension=".json",filetypes=[("DeskPanel 프로필","*.json")])
            if not p:return result("notice",message="백업 취소")
            target=Path(p).resolve();data=self.control.path.parent.resolve()
            if target.parent==data and target.name.casefold() in {"devices.json","control.json","agent-settings.json","user-presets.json"} or (data/"layouts") in target.parents:
                raise ValueError("기존 설정 파일에 백업을 덮어쓸 수 없습니다.")
            with self.control.lock:
                actions=copy.deepcopy(self.control.config["actions"])
            bundle=make_backup(clean,actions)
            write_json(p,bundle)
            return result("notice",message="프로필 백업 완료 · 페어링/기기 권한은 포함하지 않음")
        if typ=="restore" and set(msg)=={"type","device","revision"} and self.root is not None:
            from deskpanel.studio.editor import review_import
            if type(msg["revision"]) is not int or self.layouts.get(dev)["revision"]!=msg["revision"]:
                raise ValueError("다른 기기에서 설정이 변경되었습니다.")
            with file_dialog_parent(self.root) as owner:
                p=filedialog.askopenfilename(parent=owner,filetypes=[("DeskPanel 프로필","*.json")])
            if not p:return result("notice",message="복원 취소")
            plan=plan_restore(read_json(p),self.control)
            if not review_import(self.root,plan.additions):return result("notice",message="복원 취소")
            if dev not in {d["id"] for d in self.rows()} or self.layouts.get(dev)["revision"]!=msg["revision"]:
                raise ValueError("기기 설정이 변경되었습니다.")
            commit_actions(self.control,plan.additions)
            if plan.additions:
                threading.Thread(target=self.control.fill_icons,daemon=True,name="restored-icons").start()
            return result("restored",layout=plan.layout,actions=self.actions(),warnings=plan.warnings)
        raise ValueError("잘못된 요청")

    def handle(self, msg):
        if not isinstance(msg,dict):return {"type":"error","message":"잘못된 요청"}
        dev=msg.get("device"); typ=msg.get("type")
        if typ=="register_action":return self.register_action(msg)
        if typ not in ("request","save","presets","preset_add","preset_save","preset_delete","backup","restore","asset_validate","actions_refresh") or not isinstance(dev,str):
            return {"type":"error","message":"잘못된 요청"}
        if dev not in {d["id"] for d in self.rows()}:
            return {"type":"error","device":dev,"message":"등록된 기기가 아닙니다"}
        try:
            if typ=="request":
                if set(msg)!={"type","device"}:raise ValueError("잘못된 요청")
                row=self.layouts.get(dev)
                self.watched_device=dev;self.watched_revision=row["revision"]
                actions=self.actions()
                return {"type":"layout","device":dev,"revision":row["revision"],
                        "layout":normalize_layout(row["layout"] or default_layout()),"actions":actions,
                        "defaults":[default_button(i) for i in range(15)]}
            if typ!="save":return self.auxiliary(msg)
            if set(msg)!={"type","device","revision","layout"}:raise ValueError("잘못된 요청")
            clean=normalize_layout(msg["layout"])
            ok,row=self.layouts.save(dev,msg["revision"],clean)
            if not ok:return {"type":"error","device":dev,"message":"다른 기기에서 설정이 변경되었습니다. 현재 초안을 유지합니다."}
            if self.watched_device==dev:self.watched_revision=row["revision"]
            return {"type":"saved","device":dev,"revision":row["revision"],"layout":row["layout"]}
        except (OSError,ValueError,KeyError,TypeError,TclError):
            return {"type":"error","device":dev,"message":"설정을 확인해 주세요. 현재 초안을 유지합니다."}


class PreviewHost:
    """Own one renderer child; JSON line I/O stays off the Tk event loop."""
    def __init__(self, root, data_dir, bridge, fallback, commands=None):
        self.root,self.bridge,self.fallback=root,bridge,fallback
        self.commands=commands or {}
        base=asset_root()
        host=base/"studio"/"DeskPanelStudioHost.exe"
        if not host.is_file() and not getattr(sys,"frozen",False):host=base/"build"/"studio"/"DeskPanelStudioHost.exe"
        assets=base/"studio_webview"/"assets"
        # Do not share browser data with other profiles or use it as layout storage.
        # Each test data directory gets a different cache; packaged installs reuse
        # their own cache even when PyInstaller extracts to a different folder.
        cache=Path(data_dir)/"studio-webview-cache-v1"
        minimum=root.minsize()
        if minimum[0]<320 or minimum[1]<240:minimum=(1100,620)
        zoomed=root.state()=="zoomed"
        # build_dashboard already measured the original Tk requested client
        # geometry, including the editor's widest controls and system fonts.
        # If starting from a visible resized legacy window, inherit that size.
        measured=(root.winfo_width(),root.winfo_height()) if root.winfo_viewable() and not zoomed else minimum
        desired=(max(minimum[0],measured[0]),max(721,minimum[1],measured[1]))
        args=[str(host),"--assets",str(assets),"--cache",str(cache),
              "--client-size",f"{desired[0]}x{desired[1]}",
              "--minimum-client-size",f"{minimum[0]}x{minimum[1]}","--owner-pid",str(os.getpid())]
        if zoomed:args.append("--maximized")
        self.proc=subprocess.Popen(args,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            encoding="utf-8",errors="strict",bufsize=1,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self.inbox=queue.Queue(maxsize=64)
        self.outbox=queue.Queue(maxsize=32)
        self.snapshot_pending=None
        self.visible=True;self.ready=False;self.closed=False;self.failed=False
        self.tick=None
        import time
        self.deadline=time.monotonic()+25
        threading.Thread(target=self._read,daemon=True).start()
        threading.Thread(target=self._write,daemon=True).start()
        # Schedule first poll after the owning tray has assigned this host.
        self.tick=self.root.after(0,self._poll)

    def _read(self):
        try:
            while True:
                line=self.proc.stdout.readline(LIMIT+1)
                if not line or len(line)>LIMIT:break
                try:self.inbox.put(json.loads(line),timeout=.25)
                except (ValueError,queue.Full):break
        except (OSError,UnicodeError):pass
        finally:self.failed=True

    def _write(self):
        try:
            while True:
                msg=self.outbox.get()
                if msg is None:break
                self.proc.stdin.write(msg+"\n");self.proc.stdin.flush()
        except (OSError,ValueError):self.failed=True

    def send(self,msg):
        if self.closed:return
        try:
            line=json.dumps(msg,ensure_ascii=True,allow_nan=False,separators=(",",":"))
            if len(line)>LIMIT:raise ValueError("message limit")
            self.outbox.put_nowait(line)
        except (ValueError,queue.Full):self.failed=True

    def _poll(self):
        import time
        self.tick=None
        if self.closed:return
        if self.failed or self.proc.poll() is not None or not self.ready and time.monotonic()>self.deadline:
            self.close();self.fallback();return
        for _ in range(16):
            try:msg=self.inbox.get_nowait()
            except queue.Empty:break
            if not isinstance(msg,dict):continue
            kind=msg.get("type")
            if kind=="ready" and set(msg)=={"type","hwnd"} and not self.ready:
                if register_owner(self.root,msg["hwnd"],self.proc.pid):self.ready=True
                else:self.failed=True
            elif kind=="hidden" and set(msg)=={"type"}:self.visible=False;dismiss_popups(self.root)
            elif kind=="failed":self.failed=True
            elif kind=="action" and set(msg)=={"type","name"} and self.ready:
                name=msg["name"]
                if name=="legacy":self.close();self.fallback();return
                if isinstance(name,str) and name in self.commands:
                    try:self.commands[name]();self.send({"type":"notice","message":"처리 완료","native":True})
                    except Exception:self.send({"type":"notice","message":"설정을 처리할 수 없습니다.","native":True})
            elif kind in ("request","save","presets","preset_add","preset_save","preset_delete","backup","restore","asset_validate","actions_refresh","register_action") and self.ready:
                self.send(self.bridge.handle(msg))
        if self.ready and self.snapshot_pending is not None:
            self.send(self.snapshot_pending);self.snapshot_pending=None
        self.tick=self.root.after(100,self._poll)

    def update(self,sample,**settings):
        self.snapshot_pending=self.bridge.snapshot(sample,settings)

    def show(self):
        self.visible=True;self.send({"type":"show"})

    def hide(self):
        self.visible=False;dismiss_popups(self.root);self.send({"type":"hide"})

    def close(self):
        if self.closed:return
        self.closed=True
        if self.tick is not None:self.root.after_cancel(self.tick);self.tick=None
        # Let WebView flush its own cache; bounded wait on our renderer only.
        try:
            self.outbox.put_nowait('{"type":"quit"}')
            self.outbox.put_nowait(None)
            self.proc.wait(timeout=0.7)
        except (queue.Full,subprocess.TimeoutExpired,OSError):
            try:self.proc.terminate();self.proc.wait(timeout=0.3)
            except (OSError,subprocess.TimeoutExpired):pass
        if self.proc.poll() is None:return
        for stream in (self.proc.stdin,self.proc.stdout):
            try:stream.close()
            except OSError:pass
