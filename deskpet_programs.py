"""Local Windows program discovery and read-only shortcut registration."""
import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess

# CSIDL values for the actual folders, including redirected / OneDrive desktops.
def known_folder(code):
    if os.name!="nt":return None
    buf=ctypes.create_unicode_buffer(32768)
    fn=ctypes.windll.shell32.SHGetFolderPathW
    fn.argtypes=[wintypes.HWND,ctypes.c_int,wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR]
    fn.restype=ctypes.c_long
    if fn(None,code,None,0,buf)==0 and buf.value:return Path(buf.value)
    return None

def desktop_folder():
    path=known_folder(0x10)
    if path and path.is_dir():return str(path)
    fallback=Path.home()/"Desktop"
    return str(fallback if fallback.is_dir() else Path.home())

def program_folders():
    return [(label,p,recursive) for code,label,recursive in (
        (0x10,"바탕화면",False),(0x19,"공용 바탕화면",False),
        (0x02,"시작 메뉴",True),(0x17,"공용 시작 메뉴",True))
        if (p:=known_folder(code)) is not None]

def discover_shortcuts(folders=None):
    """List only shortcut filenames; resolve only the one the user selects."""
    found={}
    for source,folder,recursive in program_folders() if folders is None else folders:
        try:
            iterator=folder.rglob("*") if recursive else folder.iterdir()
            for p in iterator:
                if len(found)>=1500:return list(found.values())
                if p.suffix.lower()==".lnk" and p.is_file():
                    found.setdefault(str(p).casefold(),(p.stem+" ["+source+"]",str(p)))
        except OSError:continue
    return list(found.values())

def local_path(value,suffix=None,directory=False):
    p=Path(value)
    # No UNC, device paths or remote drive targets.
    if not p.is_absolute() or str(p).startswith(("\\\\","//")) or (suffix and p.suffix.lower()!=suffix):
        raise ValueError("로컬 Windows 실행 파일(.exe) 또는 바로가기(.lnk)를 선택하세요.")
    if os.name=="nt":
        fn=ctypes.windll.kernel32.GetDriveTypeW
        fn.argtypes=[wintypes.LPCWSTR];fn.restype=wintypes.UINT
        if fn(p.anchor) not in (2,3,5,6):raise ValueError("네트워크 또는 접근할 수 없는 드라이브는 지원하지 않습니다.")
    try:p=p.resolve(strict=True)
    except OSError as exc:raise ValueError("바로가기 대상 또는 시작 위치를 찾을 수 없습니다. 프로그램이 설치되어 있는지 확인해 주세요.") from exc
    if str(p).startswith(("\\\\","//")):raise ValueError("네트워크 경로는 지원하지 않습니다.")
    if os.name=="nt" and fn(p.anchor) not in (2,3,5,6):raise ValueError("네트워크 드라이브는 지원하지 않습니다.")
    if directory:
        if not p.is_dir():raise ValueError("시작 위치가 폴더가 아닙니다.")
    elif not p.is_file() or (suffix and p.suffix.lower()!=suffix):
        raise ValueError("실행 파일을 찾을 수 없습니다.")
    return p

_READ_LINK=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$s=New-Object -ComObject WScript.Shell
$l=$s.CreateShortcut($env:DESKPANEL_SHORTCUT)
[pscustomobject]@{target=$l.TargetPath;arguments=$l.Arguments;cwd=$l.WorkingDirectory} | ConvertTo-Json -Compress
"""

def read_shortcut(path):
    """Windows Shell shortcut metadata only. Does not call Run, Save or Resolve."""
    if os.name!="nt":raise ValueError("Windows에서만 바로가기를 읽을 수 있습니다.")
    powershell=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    env=dict(os.environ,DESKPANEL_SHORTCUT=str(path))
    try:
        result=subprocess.run([str(powershell),"-NoLogo","-NoProfile","-NonInteractive","-EncodedCommand",base64.b64encode(_READ_LINK.encode("utf-16le")).decode("ascii")],
                              env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        row=json.loads(result.stdout.decode("utf-8-sig"))
        if not isinstance(row,dict):raise ValueError("invalid")
        return row
    except (OSError,subprocess.SubprocessError,ValueError) as exc:
        raise ValueError("바로가기를 읽을 수 없습니다. 실행 파일을 직접 선택해 주세요.") from exc

# Local shortcut arguments are snapshotted, not accepted over the network.
# Reject script/command-interpreter shortcuts to preserve the no-shell policy.
_COMMAND_HOSTS={"cmd.exe","powershell.exe","pwsh.exe","wscript.exe","cscript.exe","mshta.exe","rundll32.exe","regsvr32.exe","msiexec.exe","schtasks.exe","forfiles.exe","bash.exe","wsl.exe","wt.exe","python.exe","pythonw.exe","py.exe","node.exe"}
def validate_arguments(path,arguments):
    if not isinstance(arguments,str) or len(arguments)>8192 or any(ord(c)<32 for c in arguments):
        raise ValueError("지원되지 않는 바로가기 실행 옵션입니다.")
    if arguments and path.name.casefold() in _COMMAND_HOSTS:
        raise ValueError("명령줄·스크립트 실행 바로가기는 등록할 수 없습니다.")
    return arguments

def resolve_program(value,reader=read_shortcut):
    p=Path(value)
    if p.suffix.lower()!=".lnk":
        return {"path":str(local_path(p,".exe"))}
    link=local_path(p,".lnk")
    row=reader(link)
    target=row.get("target","")
    if not isinstance(target,str) or not target.strip():
        raise ValueError("실행 파일을 찾을 수 없는 바로가기입니다. Microsoft Store 앱 등은 직접 등록되지 않을 수 있습니다.")
    exe=local_path(os.path.expandvars(target),".exe")
    arguments=validate_arguments(exe,row.get("arguments") or "")
    cwd=row.get("cwd") or ""
    if not isinstance(cwd,str):raise ValueError("바로가기 시작 위치가 올바르지 않습니다.")
    work=local_path(os.path.expandvars(cwd),directory=True) if cwd else exe.parent
    return {"path":str(exe),"arguments":arguments,"cwd":str(work)}

def windows_choose_file(parent,initialdir):
    """Win32 Explorer picker with OFN_NODEREFERENCELINKS to preserve selected .lnk."""
    class OpenFileName(ctypes.Structure):
        _fields_=[("lStructSize",wintypes.DWORD),("hwndOwner",wintypes.HWND),("hInstance",wintypes.HINSTANCE),
          ("lpstrFilter",wintypes.LPCWSTR),("lpstrCustomFilter",wintypes.LPWSTR),("nMaxCustFilter",wintypes.DWORD),
          ("nFilterIndex",wintypes.DWORD),("lpstrFile",wintypes.LPWSTR),("nMaxFile",wintypes.DWORD),
          ("lpstrFileTitle",wintypes.LPWSTR),("nMaxFileTitle",wintypes.DWORD),("lpstrInitialDir",wintypes.LPCWSTR),
          ("lpstrTitle",wintypes.LPCWSTR),("Flags",wintypes.DWORD),("nFileOffset",wintypes.WORD),("nFileExtension",wintypes.WORD),
          ("lpstrDefExt",wintypes.LPCWSTR),("lCustData",wintypes.LPARAM),("lpfnHook",ctypes.c_void_p),
          ("lpTemplateName",wintypes.LPCWSTR),("pvReserved",ctypes.c_void_p),("dwReserved",wintypes.DWORD),("FlagsEx",wintypes.DWORD)]
    buf=ctypes.create_unicode_buffer(32768)
    filt=ctypes.create_unicode_buffer("프로그램 및 바로가기\0*.exe;*.lnk\0실행 파일\0*.exe\0바로가기\0*.lnk\0\0")
    ofn=OpenFileName()
    ofn.lStructSize=ctypes.sizeof(ofn)
    if parent is not None:
        ancestor=ctypes.windll.user32.GetAncestor
        ancestor.argtypes=[wintypes.HWND,wintypes.UINT];ancestor.restype=wintypes.HWND
        hwnd=parent.winfo_toplevel().winfo_id()
        ofn.hwndOwner=ancestor(hwnd,2) or hwnd
    ofn.lpstrFilter=ctypes.cast(filt,wintypes.LPCWSTR)
    ofn.nFilterIndex=1
    ofn.lpstrFile=ctypes.cast(buf,wintypes.LPWSTR);ofn.nMaxFile=len(buf)
    ofn.lpstrInitialDir=initialdir;ofn.lpstrTitle="실행 파일 또는 바탕화면 바로가기 선택"
    # EXPLORER | NODEREFERENCELINKS | FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR | HIDEREADONLY
    ofn.Flags=0x80000|0x100000|0x1000|0x800|0x8|0x4
    fn=ctypes.windll.comdlg32.GetOpenFileNameW
    fn.argtypes=[ctypes.POINTER(OpenFileName)];fn.restype=wintypes.BOOL
    if fn(ctypes.byref(ofn)):return buf.value
    if ctypes.windll.comdlg32.CommDlgExtendedError():raise OSError("Windows 파일 선택 창을 열 수 없습니다.")
    return ""
