"""End-to-end localhost smoke test for source or packaged Windows executable."""
import argparse
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def request(base, path, data=None, token=None, model=None):
    headers = {}
    if model: headers["X-DeskPanel-Model"]=base64.urlsafe_b64encode(model.encode()).decode()
    if data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def stop(proc):
    if proc.poll() is not None:
        return
    children = []
    if os.name == "nt":
        # PyInstaller has a bootloader parent and an application child. Wait for
        # both, otherwise Windows can still hold startup-test.log after taskkill.
        import psutil
        try: children = psutil.Process(proc.pid).children(recursive=True)
        except psutil.NoSuchProcess: pass
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
    if children:
        _, alive = psutil.wait_procs(children, timeout=5)
        for child in alive:
            try: child.kill()
            except psutil.NoSuchProcess: pass
        _, alive = psutil.wait_procs(alive, timeout=5)
        if alive: raise RuntimeError("Agent subprocess did not exit")


class SmokeDirectory(tempfile.TemporaryDirectory):
    def cleanup(self):
        # Antivirus/indexing or a just-terminated process may briefly lock a
        # file. Retry actual cleanup, never suppress a persistent failure.
        for attempt in range(20):
            try:
                import shutil
                if attempt == 0: super().cleanup()
                elif Path(self.name).exists(): shutil.rmtree(self.name)
                return
            except PermissionError:
                if os.name != "nt" or attempt == 19: raise
                time.sleep(.25)


def launch(command, data_dir, tray=False):
    health = data_dir / 'tray-health'
    health.unlink(missing_ok=True)
    mode = ['--update-health-file', str(health)] if tray else ['--console']
    log = data_dir / "startup-test.log"
    log.unlink(missing_ok=True)
    proc = subprocess.Popen(
        [*command, "--bind", "127.0.0.1", "--port", "0", "--no-gpu", *mode,
         "--lhm-url", "", "--data-dir", str(data_dir), "--diagnostic-output",str(log)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Agent exited with status {proc.returncode} before listening")
            try: output=log.read_text(encoding="utf-8",errors="replace")
            except OSError: output=""
            match = re.search(r"(http://127\.0\.0\.1:\d+)/#pair=([A-Z0-9]+)", output)
            if match and (not tray or health.exists()):
                return proc, match.group(1), match.group(2)
            time.sleep(.2)
        raise RuntimeError("Agent did not signal readiness: "+output[-1500:])
    except BaseException:
        stop(proc)
        raise


def check_desktop(command, data_dir, base, token, proc):
    # Find only windows owned by this test process tree, not the user's
    # installed Studio or the intentionally withdrawn legacy fallback.
    import ctypes
    from ctypes import wintypes
    import psutil
    user32=ctypes.windll.user32
    user32.IsWindowVisible.argtypes=[wintypes.HWND]
    user32.IsWindowVisible.restype=wintypes.BOOL
    user32.IsWindow.argtypes=[wintypes.HWND]
    user32.IsWindow.restype=wintypes.BOOL
    user32.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    callback=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    user32.EnumWindows.argtypes=[callback,wintypes.LPARAM]
    def visible_studio():
        try:pids={proc.pid,*[p.pid for p in psutil.Process(proc.pid).children(recursive=True)]}
        except psutil.NoSuchProcess:return None
        found=[]
        @callback
        def visit(hwnd,_):
            pid=wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value in pids and user32.IsWindowVisible(hwnd):
                title=ctypes.create_unicode_buffer(120);user32.GetWindowTextW(hwnd,title,len(title))
                if title.value=="DeskPanel Studio":found.append(hwnd)
            return True
        user32.EnumWindows(visit,0)
        return found[0] if found else None
    def wait_visibility(expected):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            hwnd=visible_studio()
            if bool(hwnd)==expected:return hwnd
            time.sleep(.2)
        raise RuntimeError(f"Dashboard visibility did not become {expected}")
    hwnd=wait_visibility(True)
    if os.environ.get("DESKPANEL_STUDIO_REQUIRE_WEBVIEW2")=="1" or os.environ.get("DESKPANEL_STUDIO_REQUIRE_TK")=="1":
        user32.GetClassNameW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
        name=ctypes.create_unicode_buffer(160);user32.GetClassNameW(hwnd,name,len(name))
        if os.environ.get("DESKPANEL_STUDIO_REQUIRE_WEBVIEW2")=="1":
            assert name.value.startswith("WindowsForms10"), "WebView2 did not become the default renderer"
        if os.environ.get("DESKPANEL_STUDIO_REQUIRE_TK")=="1":
            assert name.value.startswith("Tk"), "Legacy Tk fallback did not become visible"
    user32.PostMessageW(hwnd,0x0010,0,0)
    wait_visibility(False)
    wait_metrics(base,token)
    duplicate=subprocess.Popen([*command,"--data-dir",str(data_dir)],cwd=ROOT)
    try:
        duplicate.wait(timeout=30)
        assert duplicate.returncode==0
        wait_visibility(True)
        wait_metrics(base,token)
    finally:
        stop(duplicate)
    print("PASS native dashboard X hides to tray, duplicate launch reopens, metrics remain LIVE")


def wait_metrics(base, token):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        status, body = request(base, "/api/v1/metrics", token=token)
        if status == 200:
            result = json.loads(body)
            assert result["v"] == 1
            assert isinstance(result["cpu"]["usage_pct"], (int, float))
            assert result["gpus"] == []
            assert result["gpu_status"] == "disabled"
            return result
        assert status == 503, f"Unexpected metrics status: {status}"
        time.sleep(0.25)
    raise RuntimeError("Metrics sampler did not become ready")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--tray", action="store_true")
    args = parser.parse_args()
    if args.exe and os.name=="nt":
        import struct
        with args.exe.open("rb") as exe_file:
            exe_file.seek(0x3c)
            pe=struct.unpack("<I",exe_file.read(4))[0]
            exe_file.seek(pe+24+68)
            subsystem=struct.unpack("<H",exe_file.read(2))[0]
            assert subsystem==2, "Expected Windows GUI subsystem, not console EXE"
    cmd = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "deskpanel_agent.py")]
    with SmokeDirectory(prefix="deskpanel-smoke-") as tmp:
        data_dir = Path(tmp)
        proc, base, pair = launch(cmd, data_dir, args.tray)
        try:
            status, page = request(base, "/")
            assert status == 200 and page == (ROOT / "index.html").read_bytes()
            assert request(base, "/api/v1/metrics")[0] == 401
            status, body = request(base, "/api/v1/pair", {"code": pair, "device_name": "ci-smoke-test"})
            assert status == 200
            token = json.loads(body)["token"]
            nonce = "ab" * 16
            secret = hashlib.sha256(token.encode()).digest()
            mac = lambda value: hmac.new(secret, value.encode(), hashlib.sha256).hexdigest()
            route_path = "/api/v1/route?nonce=" + nonce + "&proof="
            assert request(base, route_path + "00"*32)[0] == 401
            status, route_body = request(base, route_path + mac("deskpanel-route-request:" + nonce))
            assert status == 200
            signed = json.loads(route_body)
            assert signed["mac"] == mac("deskpanel-route-response:" + signed["payload"])
            info = json.loads(signed["payload"])
            assert info["nonce"] == nonce and info["ip"] == "127.0.0.1"
            print("PASS authenticated alternate route challenge without bearer")
            assert request(base, "/api/v1/control")[0] == 401
            assert request(base, "/api/v1/control",token=token)[0] == 200
            assert json.loads(request(base, "/api/v1/control",token=token)[1])["allowed"] is False
            assert request(base, "/api/v1/control",{"id":"test1","actions":["mute"]},token)[0] == 403
            assert request(base, "/api/v1/pair", {"code": pair})[0] == 403
            data = (data_dir / "devices.json").read_text(encoding="utf-8")
            assert token not in data
            assert hashlib.sha256(token.encode()).hexdigest() in data
            assert request(base, "/api/v1/layout")[0]==401
            assert request(base, "/api/v1/icon?id=custom_0123456789abcdef&digest="+"a"*64)[0]==401
            assert request(base, "/api/v1/icon?id=custom_0123456789abcdef&digest="+"a"*64,token=token)[0]==403
            first_layout=json.loads(request(base,"/api/v1/layout",token=token)[1])
            assert first_layout["revision"]==0 and first_layout["layout"] is None
            payload={"revision":0,"layout":{"pages":[{"name":"CI","buttons":[{"ids":["mute"],"label":"Control"}],"hybrid":[{"ids":["next"],"label":"Hybrid"}]}]}}
            status,body=request(base,"/api/v1/layout",payload,token)
            assert status==200 and json.loads(body)["revision"]==1
            assert request(base,"/api/v1/layout",payload,token)[0]==409
            row=json.loads(request(base,"/api/v1/layout?rev=1&device="+first_layout["device"],token=token)[1])
            assert "layout" not in row and row["revision"]==1
            assert request(base,"/api/v1/layout?rev=1&ack=1&device="+first_layout["device"],token=token)[0]==200
            assert request(base,"/api/v1/metrics",token=token,model="Samsung SM-G991N")[0] in (200,503)
            rec=json.loads((data_dir/"devices.json").read_text(encoding="utf-8"))["devices"][0]
            assert rec["model"]=="Samsung SM-G991N" and rec["last_seen"]>0
            first = wait_metrics(base, token)
            time.sleep(1.2)
            second = wait_metrics(base, token)
            assert second["seq"] > first["seq"]
            print("PASS bundled HTML, auth required, single-use pairing, hash-only persistence, live metrics")
            if args.tray and args.exe and os.name=="nt":
                check_desktop(cmd,data_dir,base,token,proc)
        finally:
            stop(proc)
        proc, base, new_pair = launch(cmd, data_dir, args.tray)
        try:
            wait_metrics(base, token)
            assert json.loads(request(base,"/api/v1/layout",token=token)[1])["layout"]["pages"][0]["name"]=="CI"
            new_token=json.loads(request(base,"/api/v1/pair",{"code":new_pair,"device_name":"second-device"})[1])["token"]
            assert json.loads(request(base,"/api/v1/layout",token=new_token)[1])["layout"] is None
            print("PASS persistent token after agent restart")
        finally:
            stop(proc)
        subprocess.run([*cmd, "--data-dir", str(data_dir), "--revoke-devices", "--diagnostic-output", str(data_dir/"revoke-test.log")],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        proc, base, _ = launch(cmd, data_dir, args.tray)
        try:
            assert request(base, "/api/v1/metrics", token=token)[0] == 401
            assert request(base, "/api/v1/layout", token=token)[0] == 401
            print("PASS server-side credential revocation")
        finally:
            stop(proc)


if __name__ == "__main__":
    main()

