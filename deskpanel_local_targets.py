"""Explicitly registered local documents/folders and graceful program closing."""
import ctypes
import os
from pathlib import Path
from deskpanel_programs import local_path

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
    from deskpanel_app_icon import png_data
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
