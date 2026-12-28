"""Fixed local Windows power operations. No shell or caller-supplied arguments."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess

def shutdown_command(restart=False):
    buf=ctypes.create_unicode_buffer(32768)
    fn=ctypes.windll.kernel32.GetSystemDirectoryW
    fn.argtypes=[wintypes.LPWSTR,wintypes.UINT];fn.restype=wintypes.UINT
    n=fn(buf,len(buf))
    if not 0<n<len(buf):raise OSError("Windows system directory unavailable")
    return [str(Path(buf.value)/"shutdown.exe"),"/r" if restart else "/s","/t","0"]

def suspend():
    # Enable only the shutdown privilege already present in the current user's
    # token (no UAC/elevation), and restore its previous state after the call.
    class LUID(ctypes.Structure):
        _fields_=[("LowPart",wintypes.DWORD),("HighPart",wintypes.LONG)]
    class LUID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_=[("Luid",LUID),("Attributes",wintypes.DWORD)]
    class TOKEN_PRIVILEGES(ctypes.Structure):
        _fields_=[("PrivilegeCount",wintypes.DWORD),("Privileges",LUID_AND_ATTRIBUTES*1)]
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    adv=ctypes.WinDLL("advapi32",use_last_error=True)
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
    adv.OpenProcessToken.argtypes=[wintypes.HANDLE,wintypes.DWORD,ctypes.POINTER(wintypes.HANDLE)]
    adv.OpenProcessToken.restype=wintypes.BOOL
    adv.LookupPrivilegeValueW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR,ctypes.POINTER(LUID)]
    adv.LookupPrivilegeValueW.restype=wintypes.BOOL
    adv.AdjustTokenPrivileges.argtypes=[wintypes.HANDLE,wintypes.BOOL,ctypes.POINTER(TOKEN_PRIVILEGES),wintypes.DWORD,ctypes.POINTER(TOKEN_PRIVILEGES),ctypes.POINTER(wintypes.DWORD)]
    adv.AdjustTokenPrivileges.restype=wintypes.BOOL
    token=wintypes.HANDLE()
    if not adv.OpenProcessToken(kernel.GetCurrentProcess(),0x20|0x8,ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        requested=TOKEN_PRIVILEGES();requested.PrivilegeCount=1
        if not adv.LookupPrivilegeValueW(None,"SeShutdownPrivilege",ctypes.byref(requested.Privileges[0].Luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        requested.Privileges[0].Attributes=2
        previous=TOKEN_PRIVILEGES();size=wintypes.DWORD()
        ctypes.set_last_error(0)
        if not adv.AdjustTokenPrivileges(token,False,ctypes.byref(requested),ctypes.sizeof(previous),ctypes.byref(previous),ctypes.byref(size)) or ctypes.get_last_error()!=0:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            fn=ctypes.WinDLL("powrprof",use_last_error=True).SetSuspendState
            fn.argtypes=[ctypes.c_ubyte]*3;fn.restype=ctypes.c_ubyte
            # Sleep, not hibernate; do not disable wake events.
            if not fn(0,0,0):raise OSError("Windows sleep request failed")
        finally:
            if previous.PrivilegeCount:adv.AdjustTokenPrivileges(token,False,ctypes.byref(previous),0,None,None)
    finally:
        kernel.CloseHandle(token)

def execute_power(action):
    if action in ("shutdown","restart"):
        subprocess.run(shutdown_command(action=="restart"),shell=False,check=True,timeout=5,
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    elif action=="sleep":
        suspend()
    elif action=="lock":
        fn=ctypes.windll.user32.LockWorkStation
        fn.argtypes=[];fn.restype=wintypes.BOOL
        if not fn():raise OSError("Windows lock request failed")
    else:
        raise ValueError("unknown power operation")
