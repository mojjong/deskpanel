"""Extract an existing local Windows EXE icon without starting the application."""
from pathlib import Path
import base64
import ctypes
import hashlib
import io
import os

SIZE=128
MAX_PNG_BYTES=24*1024

def png_data(im):
    from PIL import Image
    im=im.convert("RGBA")
    if not im.getbbox():
        return ""
    for size in (SIZE,112,96,80,64,48,32):
        out=io.BytesIO()
        im.resize((size,size),Image.Resampling.LANCZOS).save(out,format="PNG",optimize=True)
        raw=out.getvalue()
        if len(raw)<=MAX_PNG_BYTES:
            return "data:image/png;base64,"+base64.b64encode(raw).decode("ascii")
    return ""

def digest(data):
    return hashlib.sha256(data.encode("ascii")).hexdigest() if data else ""

def extract_icon(path):
    """Best effort. Never loads/runs executable code or accesses an online service."""
    p=Path(path)
    if os.name!="nt" or not p.is_absolute() or p.suffix.lower()!=".exe" or not p.is_file():
        return ""
    try:
        with p.open("rb") as f:
            if f.read(2)!=b"MZ":return ""
        return png_data(_windows_image(str(p)))
    except Exception:
        return ""

def _windows_image(path):
    from ctypes import wintypes as w
    from PIL import Image
    user=ctypes.WinDLL("user32",use_last_error=True)
    gdi=ctypes.WinDLL("gdi32",use_last_error=True)
    shell=ctypes.WinDLL("shell32",use_last_error=True)
    H=ctypes.c_void_p
    U=ctypes.c_uint
    I=ctypes.c_int
    def api(lib,name,restype,*args):
        f=getattr(lib,name);f.restype=restype;f.argtypes=list(args);return f
    destroy=api(user,"DestroyIcon",w.BOOL,H)
    draw=api(user,"DrawIconEx",w.BOOL,H,I,I,H,I,I,U,H,U)
    create_dc=api(gdi,"CreateCompatibleDC",H,H)
    delete_dc=api(gdi,"DeleteDC",w.BOOL,H)
    delete_obj=api(gdi,"DeleteObject",w.BOOL,H)
    select_obj=api(gdi,"SelectObject",H,H,H)
    flush=api(gdi,"GdiFlush",w.BOOL)
    class Header(ctypes.Structure):
        _fields_=[("biSize",w.DWORD),("biWidth",w.LONG),("biHeight",w.LONG),("biPlanes",w.WORD),("biBitCount",w.WORD),
                  ("biCompression",w.DWORD),("biSizeImage",w.DWORD),("biXPelsPerMeter",w.LONG),("biYPelsPerMeter",w.LONG),
                  ("biClrUsed",w.DWORD),("biClrImportant",w.DWORD)]
    class Info(ctypes.Structure):
        _fields_=[("bmiHeader",Header),("bmiColors",w.DWORD*1)]
    dib=api(gdi,"CreateDIBSection",H,H,ctypes.POINTER(Info),U,ctypes.POINTER(H),H,w.DWORD)
    hicon=H();icon_id=U()
    # PrivateExtractIcons supports requested size; ExtractIconEx provides a
    # fallback for Windows environments with no large icon resource.
    try:
        private=api(user,"PrivateExtractIconsW",U,w.LPCWSTR,I,I,I,ctypes.POINTER(H),ctypes.POINTER(U),U,U)
        ok=private(path,0,SIZE,SIZE,ctypes.byref(hicon),ctypes.byref(icon_id),1,0)
        if ok!=1 and hicon:
            destroy(hicon);hicon=H()
    except (AttributeError,OSError):
        pass
    if not hicon:
        fallback=api(shell,"ExtractIconExW",U,w.LPCWSTR,I,ctypes.POINTER(H),ctypes.POINTER(H),U)
        fallback(path,0,ctypes.byref(hicon),None,1)
    if not hicon:
        raise ValueError("No icon")
    dc=None;bitmap=None;previous=None
    try:
        dc=create_dc(None)
        if not dc:raise OSError("CreateCompatibleDC")
        info=Info();info.bmiHeader=Header(ctypes.sizeof(Header),SIZE,-SIZE,1,32,0,SIZE*SIZE*4,0,0,0,0)
        pixels=H()
        bitmap=dib(dc,ctypes.byref(info),0,ctypes.byref(pixels),None,0)
        if not bitmap or not pixels:raise OSError("CreateDIBSection")
        previous=select_obj(dc,bitmap)
        if not previous or previous==ctypes.c_void_p(-1).value:raise OSError("SelectObject")
        results=[]
        for background in (0,255):
            ctypes.memset(pixels,background,SIZE*SIZE*4)
            if not draw(dc,0,0,hicon,SIZE,SIZE,0,None,3):raise OSError("DrawIconEx")
            flush()
            results.append(ctypes.string_at(pixels,SIZE*SIZE*4))
        # Reconstruct transparency from black/white composites. This also
        # handles legacy mask icons which don't provide a meaningful alpha byte.
        black,white=results
        rgba=bytearray(SIZE*SIZE*4)
        for i in range(0,len(rgba),4):
            delta=sum(max(0,min(255,white[i+c]-black[i+c])) for c in range(3))
            a=max(0,min(255,255-round(delta/3)))
            if a:
                rgba[i:i+4]=bytes((min(255,round(black[i+2]*255/a)),min(255,round(black[i+1]*255/a)),min(255,round(black[i]*255/a)),a))
        return Image.frombytes("RGBA",(SIZE,SIZE),bytes(rgba))
    finally:
        if dc and previous and previous!=ctypes.c_void_p(-1).value:select_obj(dc,previous)
        if bitmap:delete_obj(bitmap)
        if dc:delete_dc(dc)
        destroy(hicon)
