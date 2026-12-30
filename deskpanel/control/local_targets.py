"""Explicitly registered local documents/folders and graceful program closing."""
import ctypes
import os
from pathlib import Path
from deskpanel.control.programs import local_path

DOCUMENT_EXTENSIONS={".xlsx",".xls",".docx",".doc",".pptx",".ppt",".pdf",".csv",".txt",".hwp",".hwpx",".png",".jpg",".jpeg",".gif",".webp",".bmp",".odt",".ods",".odp"}
def target_fields(kind,value,verify=True):
    if kind not in ("file","folder","app_close"):raise ValueError("대상 형식 오류")
    if not isinstance(value,str) or not value or len(value)>32767 or any(ord(c)<32 for c in value):raise ValueError("로컬 경로를 선택하세요.")
    p=Path(value)
    if not p.is_absolute() or value.startswith(("\\\\","//")):raise ValueError("로컬 경로만 허용")
    if kind=="file" and p.suffix.lower() not in DOCUMENT_EXTENSIONS:raise ValueError("지원하는 문서·이미지 파일만 등록하세요.")
    if kind=="app_close" and p.suffix.lower()!=".exe":raise ValueError("등록된 프로그램만 닫을 수 있습니다.")
    if verify:p=local_path(p,".exe" if kind=="app_close" else None,directory=kind=="folder")
    if kind=="file" and p.suffix.lower() not in DOCUMENT_EXTENSIONS:raise ValueError("지원하지 않는 파일 형식")
    return {"path":str(p)}

def open_local(action):
    path=target_fields(action["kind"],action["path"])["path"]
    os.startfile(path)  # No arguments, scripts, UNC paths or generated shell commands.

class CloseRequestError(RuntimeError):
    def __init__(self,code):
        super().__init__(code)
        self.code=code

def visible_program_windows():
    """Enumerate visible top-level windows and exact process executable paths."""
    import psutil
    from ctypes import wintypes as w
    u=ctypes.WinDLL("user32",use_last_error=True)
    enum_cb=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    u.GetWindowThreadProcessId.restype=w.DWORD
    u.IsWindowVisible.argtypes=[w.HWND]
    u.IsWindowVisible.restype=w.BOOL
    windows=[]
    @enum_cb
    def visit(hwnd,_):
        try:
            if not u.IsWindowVisible(hwnd):return True
            pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if not pid.value or pid.value==os.getpid():return True
            exe=psutil.Process(pid.value).exe()
            if exe:windows.append((hwnd,pid.value,exe))
        except (OSError,psutil.Error,ValueError):pass
        return True
    u.EnumWindows.argtypes=[enum_cb,w.LPARAM]
    u.EnumWindows.restype=w.BOOL
    if not u.EnumWindows(visit,0):raise OSError("EnumWindows failed")
    return windows

def same_executable(a,b):
    if os.path.normcase(os.path.realpath(a))==os.path.normcase(os.path.realpath(b)):return True
    try:return os.path.samefile(a,b)
    except OSError:return False

def post_window_close(hwnd,pid,path):
    import psutil
    from ctypes import wintypes as w
    u=ctypes.WinDLL("user32",use_last_error=True)
    u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    u.GetWindowThreadProcessId.restype=w.DWORD
    current=w.DWORD()
    if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(current)) or current.value!=pid:return False
    try:
        if not same_executable(psutil.Process(pid).exe(),path):return False
    except (OSError,psutil.Error):return False
    u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
    u.PostMessageW.restype=w.BOOL
    return bool(u.PostMessageW(hwnd,0x0010,0,0))

def close_program(path):
    """Request normal close, never terminate a process or send global Alt+F4."""
    try:target=target_fields("app_close",path)["path"]
    except (OSError,ValueError) as e:raise CloseRequestError("close_target_unavailable") from e
    matches=[(hwnd,pid) for hwnd,pid,exe in visible_program_windows() if same_executable(exe,target)]
    if not matches:raise CloseRequestError("program_not_running")
    sent=sum(bool(post_window_close(hwnd,pid,target)) for hwnd,pid in matches)
    if not sent:raise CloseRequestError("close_blocked")
    return {"close_requested":sent,"close_failed":len(matches)-sent}

def target_icon(kind,path):
    """Compact original file-type illustration, cached by the same PNG transport."""
    from PIL import Image,ImageDraw
    from deskpanel.control.app_icon import png_data
    im=Image.new("RGBA",(128,128));d=ImageDraw.Draw(im)
    if kind=="folder":
        d.rounded_rectangle((10,35,118,112),radius=12,fill="#e5af53")
        d.rounded_rectangle((10,21,62,57),radius=8,fill="#e5af53")
        d.rounded_rectangle((16,48,118,112),radius=10,fill="#f6cc75")
    else:
        ext=Path(path).suffix.lower()
        color="#31875b" if ext in (".xlsx",".xls",".csv",".ods") else "#cc534d" if ext==".pdf" else "#d4773d" if ext in (".ppt",".pptx",".odp") else "#4375af"
        d.polygon([(26,9),(82,9),(105,32),(105,119),(26,119)],fill=color)
        d.polygon([(82,9),(82,32),(105,32)],fill="#ffffff")
        for y in (53,69,85):d.rounded_rectangle((39,y,92,y+7),radius=3,fill="#e9f5f2")
    return png_data(im)

# Runtime evidence for launchers. Never infer a target from window title/basename alone.
import threading
import time
import subprocess
import base64

_AUTO_CLOSE_KINDS = ("app","folder","file")
_TRACKED = {}
_TRACK_LOCK = threading.Lock()

def auto_close_id(action):
    if action.get("kind") in _AUTO_CLOSE_KINDS and str(action.get("id","")).startswith("custom_"):
        return "close_"+action["id"]
    return ""

def track_launch(action, pid):
    """Observe descendants of the exact launched process, with PID creation times."""
    import psutil
    if type(pid) is not int:return
    try:root=psutil.Process(pid);born=root.create_time()
    except (psutil.Error,OSError):return
    aid=action["id"]
    record={pid:born}
    with _TRACK_LOCK:_TRACKED[aid]=record
    def observe():
        # Continue observing known children even after the original launcher exits.
        for _ in range(60):
            with _TRACK_LOCK:
                if _TRACKED.get(aid) is not record:return
                known=list(record.items())
            for p,created in known:
                try:
                    proc=psutil.Process(p)
                    if proc.create_time()!=created:continue
                    for child in proc.children(recursive=True):
                        when=child.create_time()
                        with _TRACK_LOCK:
                            if len(record)<128:record[child.pid]=when
                except (psutil.Error,OSError):continue
            time.sleep(.1)
    threading.Thread(target=observe,daemon=True).start()

def observed_pids(aid):
    import psutil
    with _TRACK_LOCK:records=dict(_TRACKED.get(aid,{}))
    result=set()
    for pid,born in records.items():
        try:
            if psutil.Process(pid).create_time()==born:result.add(pid)
        except (psutil.Error,OSError):pass
    return result

def app_close_candidates(action, windows, tracked):
    """Prefer observed children, limited to the registered installation directory.
    A common launcher layout is <folder>/name.exe -> <folder>/bin/name.exe.
    Only an existing exact sibling path is eligible; no global name matching.
    """
    target=Path(action["path"])
    sibling=target.parent/"bin"/target.name
    def inside(path):
        try:return Path(path).resolve().is_relative_to(target.parent.resolve())
        except (OSError,ValueError):return False
    direct=[w for w in windows if same_executable(w[2],target)]
    children=[w for w in windows if w[1] in tracked and inside(w[2])]
    bin_windows=[w for w in windows if sibling.is_file() and same_executable(w[2],sibling)]
    # The bin GUI wins over its launcher. If any other observed GUI is present,
    # ambiguity is handled by the caller rather than closing a random window.
    if bin_windows:
        return list(dict.fromkeys(bin_windows+[w for w in children if w not in direct]))
    return children or direct

def close_launched_app(action):
    try:target_fields("app_close",action["path"])
    except (ValueError,OSError) as exc:raise CloseRequestError("close_target_unavailable") from exc
    windows=app_close_candidates(action,visible_program_windows(),observed_pids(action["id"]))
    if not windows:raise CloseRequestError("program_not_running")
    if len(windows)!=1:raise CloseRequestError("close_ambiguous")
    hwnd,pid,exe=windows[0]
    if not post_window_close(hwnd,pid,exe):raise CloseRequestError("close_blocked")
    return {"close_requested":1,"close_failed":0}

# A fixed script, not user shell code. The target is passed only as an environment
# value. No arbitrary executable, arguments or script can be supplied remotely.
_PRECISE_CLOSE_PS = r"""
$ErrorActionPreference='Stop'
function Result([string]$s) { [Console]::WriteLine($s); exit 0 }
function SamePath([string]$a) {
  try { return [String]::Equals([IO.Path]::GetFullPath($a).TrimEnd('\'),$target,[StringComparison]::OrdinalIgnoreCase) }
  catch { return $false }
}
try {
  $target=[IO.Path]::GetFullPath($env:DESKPANEL_CLOSE_TARGET).TrimEnd('\')
  if ($env:DESKPANEL_CLOSE_KIND -eq 'folder') {
    $shell=New-Object -ComObject Shell.Application
    $all=@($shell.Windows() | Where-Object { $_ -and $_.FullName -and [IO.Path]::GetFileName($_.FullName) -ieq 'explorer.exe' })
    $matches=@($all | Where-Object { try { SamePath $_.Document.Folder.Self.Path } catch { $false } })
    if ($matches.Count -eq 0) { Result 'program_not_running' }
    if ($matches.Count -ne 1) { Result 'close_ambiguous' }
    $w=$matches[0]; $handle=[IntPtr][long]$w.HWND
    if ($handle -eq [IntPtr]::Zero) { Result 'close_ambiguous' }
    if (@($all | Where-Object { [long]$_.HWND -eq $handle.ToInt64() }).Count -ne 1) { Result 'close_ambiguous' }
    # Win11 Explorer can share HWNDs between tabs, even if ShellWindows only
    # exposes the selected one. Require one UIA tab on tab-capable builds.
    $build=[int](Get-ItemPropertyValue 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -Name CurrentBuildNumber)
    if ($build -ge 22000) {
      Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
      $root=[Windows.Automation.AutomationElement]::FromHandle($handle)
      $condition=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::TabItem)
      $tabs=$root.FindAll([Windows.Automation.TreeScope]::Descendants,$condition)
      if ($tabs.Count -ne 1) { Result 'close_ambiguous' }
    }
    if (!(SamePath $w.Document.Folder.Self.Path) -or [long]$w.HWND -ne $handle.ToInt64()) { Result 'close_ambiguous' }
    $w.Quit(); Result 'ok'
  }
  if ($env:DESKPANEL_CLOSE_KIND -ne 'file') { Result 'close_unsupported' }
  $ext=[IO.Path]::GetExtension($target).ToLowerInvariant()
  if ($ext -in @('.xlsx','.xls','.csv')) {
    try { $app=[Runtime.InteropServices.Marshal]::GetActiveObject('Excel.Application') } catch { Result 'program_not_running' }
    $docs=@($app.Workbooks | Where-Object { SamePath $_.FullName })
    if ($docs.Count -eq 0) { Result 'program_not_running' }
    if ($docs.Count -ne 1) { Result 'close_ambiguous' }
    if (!$docs[0].Saved -or !$app.DisplayAlerts) { Result 'close_unsaved' }
    if (!(SamePath $docs[0].FullName)) { Result 'close_ambiguous' }
    $docs[0].Close(); Result 'ok'
  }
  if ($ext -in @('.docx','.doc')) {
    try { $app=[Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application') } catch { Result 'program_not_running' }
    $docs=@($app.Documents | Where-Object { SamePath $_.FullName })
    if ($docs.Count -eq 0) { Result 'program_not_running' }
    if ($docs.Count -ne 1) { Result 'close_ambiguous' }
    if (!$docs[0].Saved -or $app.DisplayAlerts -eq 0) { Result 'close_unsaved' }
    if (!(SamePath $docs[0].FullName)) { Result 'close_ambiguous' }
    $docs[0].Close(-2); Result 'ok'
  }
  Result 'close_unsupported'
} catch { Result 'close_blocked' }
"""

def close_precise_local(action):
    kind=action["kind"]
    if kind not in ("file","folder"):raise CloseRequestError("close_unsupported")
    try:path=target_fields(kind,action["path"])["path"]
    except (ValueError,OSError) as exc:raise CloseRequestError("close_target_unavailable") from exc
    if kind=="file" and Path(path).suffix.lower() not in (".xlsx",".xls",".csv",".docx",".doc"):
        raise CloseRequestError("close_unsupported")
    ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32/WindowsPowerShell/v1.0/powershell.exe"
    env=dict(os.environ,DESKPANEL_CLOSE_TARGET=path,DESKPANEL_CLOSE_KIND=kind)
    encoded=base64.b64encode(_PRECISE_CLOSE_PS.encode("utf-16-le")).decode("ascii")
    try:
        result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-STA","-EncodedCommand",encoded],
                              shell=False,env=env,capture_output=True,text=True,errors="replace",
                              timeout=6,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as exc:raise CloseRequestError("close_timeout") from exc
    except OSError as exc:raise CloseRequestError("close_blocked") from exc
    code=result.stdout.strip()
    if result.returncode==0 and code=="ok":return {"close_requested":1,"close_failed":0}
    if code not in ("program_not_running","close_ambiguous","close_unsaved","close_unsupported","close_blocked"):code="close_blocked"
    raise CloseRequestError(code)

def close_automatic(action):
    if action["kind"]=="app":return close_launched_app(action)
    return close_precise_local(action)
