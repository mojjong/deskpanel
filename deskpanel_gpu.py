"""Read-only, non-elevated GPU sampler and NVIDIA compatibility fallback."""
import json
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from deskpanel_sensors import helper_paths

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
                if g.get(k) is None:g[k]=n.get(k)
        else:unmatched.append(g)
    # One remaining card on each side can safely be matched even if branding differs.
    if len(unmatched)==len(remaining)==1 and len(nv)==1:
        for k in ("usage_pct","temp_c"):
            if unmatched[0].get(k) is None:unmatched[0][k]=remaining[0].get(k)
        remaining=[]
    # Ambiguous multiple unmatched adapters: never invent a cross-device pairing.
    # If there are no unmatched LHM rows, the remaining NVIDIA cards are new devices.
    if not unmatched or not nv:result.extend(remaining)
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
