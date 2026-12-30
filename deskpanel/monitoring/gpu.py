"""Read-only, non-elevated GPU sampler and NVIDIA compatibility fallback."""
import ctypes as C
import json
import math
import os
import re
import subprocess
import threading
import sys
import time
from pathlib import Path
from deskpanel.monitoring.sensors import helper_paths

def value(x, low, high):
    return float(x) if type(x) in (int,float) and math.isfinite(x) and low<=x<=high else None

def parse_gpu_rows(line):
    try:
        obj=json.loads(line)
        raw=obj["gpus"]
        if not isinstance(raw,list):return None
        rows=[];seen=set()
        for g in raw[:32]:
            if not isinstance(g,dict):continue
            ident=g.get("id");name=g.get("name");vendor=g.get("vendor")
            if not isinstance(ident,str) or not 0<len(ident)<=120 or not ident.isprintable() or ident in seen or not isinstance(name,str) or not name.strip() or vendor not in ("amd","nvidia","intel"):continue
            seen.add(ident)
            rows.append({"id":ident,"name":name[:120],"vendor":vendor,"usage_pct":value(g.get("usage_pct"),0,100),"temp_c":value(g.get("temp_c"),1,125)})
        return rows
    except (ValueError,TypeError,KeyError):return None

def normalized_name(s):
    s=re.sub(r"\((?:r|tm)\)","",s.lower())
    return re.sub(r"[^a-z0-9]","",s.replace("nvidia","").replace("corporation",""))

def merge_gpus(lhm,nvidia):
    """Use LHM identity first, fill missing NVIDIA values without double-counting."""
    result=[dict(g) for g in lhm]; remaining=[dict(g) for g in nvidia]
    nv=[r for r in result if r.get("vendor")=="nvidia"]
    unmatched=[]
    for g in nv:
        matches=[i for i,n in enumerate(remaining) if normalized_name(n["name"])==normalized_name(g["name"])]
        if len(matches)==1 and sum(normalized_name(x["name"])==normalized_name(g["name"]) for x in nv)==1:
            n=remaining.pop(matches[0])
            for k in ("usage_pct","temp_c"):
                if g.get(k) is None:
                    g[k]=n.get(k)
                    if k=="temp_c" and g[k] is not None:g["temp_source"]="nvidia-smi"
        else:unmatched.append(g)
    # One remaining card on each side can safely be matched even if branding differs.
    if len(unmatched)==len(remaining)==1 and len(nv)==1:
        for k in ("usage_pct","temp_c"):
            if unmatched[0].get(k) is None:
                unmatched[0][k]=remaining[0].get(k)
                if k=="temp_c" and unmatched[0][k] is not None:unmatched[0]["temp_source"]="nvidia-smi"
        remaining=[]
    # Ambiguous multiple unmatched adapters: never invent a cross-device pairing.
    # If there are no unmatched LHM rows, the remaining NVIDIA cards are new devices.
    if not unmatched or not nv:result.extend(remaining)
    return result

# Windows SDK d3dkmthk.h, WDDM 2.4+: read-only adapter performance query.
# Fixed-width fields and explicit padding reproduce the x64 SDK ABI (no driver install).
class _Adapter(C.Structure):
    _fields_=[("handle",C.c_uint32),("luid_low",C.c_uint32),("luid_high",C.c_int32),
              ("sources",C.c_uint32),("precise",C.c_int32)]

class _EnumAdapters(C.Structure):
    _fields_=[("count",C.c_uint32),("adapters",C.POINTER(_Adapter))]

class _Query(C.Structure):
    _fields_=[("handle",C.c_uint32),("kind",C.c_uint32),("data",C.c_void_p),("size",C.c_uint32)]

class _PerfData(C.Structure):
    _fields_=[("physical_index",C.c_uint32),("_pad",C.c_uint32),
              ("memory_frequency",C.c_uint64),("max_memory_frequency",C.c_uint64),
              ("max_memory_frequency_oc",C.c_uint64),("memory_bandwidth",C.c_uint64),
              ("pcie_bandwidth",C.c_uint64),("fan_rpm",C.c_uint32),("power",C.c_uint32),
              ("temperature",C.c_uint32),("power_state_override",C.c_uint8)]

class _DeviceIds(C.Structure):
    _fields_=[(k,C.c_uint32) for k in ("physical_index","vendor_id","device_id","sub_vendor_id",
                                        "subsystem_id","revision_id","bus_type")]

class _Close(C.Structure):
    _fields_=[("handle",C.c_uint32)]

def _utf16_string(buf):
    return bytes(buf).decode("utf-16-le",errors="replace").split("\x00",1)[0].strip()

def _temperature_deci_c(raw):
    return raw/10 if type(raw) is int and 10<=raw<=1250 else None

def _query_wddm_amd(gdi):
    enum=gdi.D3DKMTEnumAdapters2
    query=gdi.D3DKMTQueryAdapterInfo
    close=gdi.D3DKMTCloseAdapter
    for fn,typ in ((enum,_EnumAdapters),(query,_Query),(close,_Close)):
        fn.argtypes=[C.POINTER(typ)];fn.restype=C.c_int32
    def get(handle,kind,data):
        q=_Query(handle,kind,C.addressof(data),C.sizeof(data))
        return query(C.byref(q))==0

    # Use a bounded preallocated array rather than passing a null buffer.
    adapters=(_Adapter*64)()
    request=_EnumAdapters(len(adapters),adapters)
    rows=[]
    try:
        if enum(C.byref(request))!=0 or request.count>len(adapters):return []
        seen=set()
        for a in adapters[:request.count]:
            luid=(a.luid_low,a.luid_high)
            if not a.handle or luid in seen:continue
            seen.add(luid)
            # A linked adapter can represent multiple physical GPUs. Do not guess.
            count=C.c_uint32()
            if not get(a.handle,30,count) or count.value!=1:continue
            ids=_DeviceIds()
            if not get(a.handle,31,ids) or ids.vendor_id!=0x1002:continue
            registry=(C.c_uint16*(260*4))()
            desc=(C.c_uint16*4096)()
            names=[]
            if get(a.handle,8,registry):
                names.append(_utf16_string(registry))
            if get(a.handle,65,desc):
                names.append(_utf16_string(desc))
            names=list(dict.fromkeys(n for n in names if n))
            perf=_PerfData()
            temp=None
            if get(a.handle,62,perf):temp=_temperature_deci_c(perf.temperature)
            # Keep unavailable adapters in the candidate set so duplicates cannot be mistaken.
            rows.append({"names":names,"temp_c":temp})
        return rows
    finally:
        for a in adapters:
            if a.handle:close(C.byref(_Close(a.handle)))

def read_wddm_amd():
    # This ABI is used by our x64 Windows distribution. Unsupported OS/drivers stay null.
    if sys.platform!="win32" or C.sizeof(C.c_void_p)!=8:return []
    try:
        return _query_wddm_amd(C.WinDLL("gdi32.dll",use_last_error=True))
    except (OSError,AttributeError,ValueError,OverflowError):return []

def _amd_name(name):
    name=re.sub(r"\((?:tm|r)\)","",name.lower())
    return re.sub(r"[^a-z0-9]","",name)

def fill_amd_temperatures(rows,candidates):
    """Keep LHM IDs, usage and valid temperatures; fill only an unambiguous AMD match."""
    result=[dict(g) for g in rows]
    amd=[g for g in result if g.get("vendor")=="amd"]
    for g in amd:
        if g.get("temp_c") is not None:continue
        name=_amd_name(g["name"])
        if not name or sum(_amd_name(x["name"])==name for x in amd)!=1:continue
        matched=[x for x in candidates if name in {_amd_name(n) for n in x["names"]}]
        if len(matched)!=1:continue
        # Multiple different LHM names must not consume the same WDDM adapter.
        aliases={_amd_name(n) for n in matched[0]["names"]}
        if sum(_amd_name(x["name"]) in aliases for x in amd)!=1:continue
        temp=value(matched[0].get("temp_c"),1,125)
        if temp is not None:
            g["temp_c"]=temp
            g["temp_source"]="wddm"
    return result

def load_display_selection(path):
    try:
        raw=json.loads(Path(path).read_text(encoding="utf-8"))
        return [x for x in raw if isinstance(x,str) and 0<len(x)<=120][:32] if isinstance(raw,list) else None
    except (OSError,ValueError):return None

def save_display_selection(path, selected):
    path=Path(path);tmp=path.with_suffix(".tmp")
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        tmp.write_text(json.dumps(selected),encoding="utf-8");os.replace(tmp,path)
    finally:
        try:tmp.unlink(missing_ok=True)
        except OSError:pass

class GpuReader:
    def __init__(self,paths=None):
        self.paths=list(helper_paths() if paths is None else paths)
        self.index=0;self.empty_samples=0;self.proc=None;self.latest=[];self.received=0.;self.next_start=0.;self.started=0.
        self.lock=threading.Lock();self.closed=False
    def _lines(self,proc):
        try:
            for line in proc.stdout:
                rows=parse_gpu_rows(line)
                if rows is not None:
                    with self.lock:
                        if self.proc is not proc:return
                        self.latest=rows;self.received=time.monotonic();self.empty_samples=0 if rows else self.empty_samples+1
        except (OSError,ValueError):pass
        finally:
            try:proc.stdout.close()
            except OSError:pass
    def _stop_locked(self):
        proc,self.proc=self.proc,None
        if proc is not None:
            try:proc.terminate();proc.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):
                try:proc.kill()
                except OSError:pass
        self.latest=[];self.received=0.;self.empty_samples=0
    def read(self):
        with self.lock:
            if self.closed or not self.paths:return []
            now=time.monotonic()
            if self.proc is not None and (self.proc.poll() is not None or (now-(self.received or self.started)>20) or (self.empty_samples>=3 and self.index+1<len(self.paths))):
                self._stop_locked();self.index=(self.index+1)%len(self.paths);self.next_start=now+4
            if self.proc is None and now>=self.next_start:
                try:
                    self.proc=subprocess.Popen([str(self.paths[self.index]),"--gpu-parent",str(os.getpid())],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                    self.started=now
                    threading.Thread(target=self._lines,args=(self.proc,),daemon=True).start()
                except OSError:
                    self.index=(self.index+1)%len(self.paths);self.next_start=now+15
            return [dict(g) for g in self.latest] if self.received and now-self.received<=15 else []
    def close(self):
        with self.lock:self.closed=True;self._stop_locked()
