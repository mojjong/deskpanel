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

def close_program(path):
    """Post WM_CLOSE to visible top-level windows of this exact executable.
    Never terminate/kill processes, never send a global Alt+F4.
    """
    import psutil
    from ctypes import wintypes as w
    target=os.path.normcase(target_fields("app_close",path)["path"])
    u=ctypes.windll.user32
    enum_cb=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    u.IsWindowVisible.argtypes=[w.HWND]
    u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
    sent=[]
    @enum_cb
    def visit(hwnd,_):
        try:
            if not u.IsWindowVisible(hwnd):return True
            pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value==os.getpid():return True
            exe=psutil.Process(pid.value).exe()
            if os.path.normcase(str(Path(exe).resolve()))==target:
                if u.PostMessageW(hwnd,0x0010,0,0):sent.append(hwnd)
        except (OSError,psutil.Error,ValueError):pass
        return True
    u.EnumWindows.argtypes=[enum_cb,w.LPARAM]
    u.EnumWindows(visit,0)
    return len(sent)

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
