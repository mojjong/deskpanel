"""Per-paired-device, revisioned button layouts. No credentials or executable paths."""
import base64
import binascii
import copy
import io
import json
import os
import re
import threading
from pathlib import Path
from deskpanel.control.service import BASE, ID, POWER
from deskpanel.studio.button_icons import CATALOG, SCALES

MAX_LAYOUT_BYTES = 512 * 1024
DEVICE_ID = re.compile(r"dev-[0-9a-f]{8}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")

HYBRID_WIDGETS = ("clock", "monitor", "touchpad")


def normalize_hybrid_panel(panel):
    """Canonical device-wide hybrid widgets. No executable or per-button settings."""
    if not isinstance(panel, dict):
        raise ValueError("하이브리드 위젯 설정 형식 오류")
    order = panel.get("order", list(HYBRID_WIDGETS))
    hidden = panel.get("hidden", ["touchpad"])
    if (not isinstance(order, list) or len(order) != len(HYBRID_WIDGETS)
            or any(w not in order for w in HYBRID_WIDGETS)):
        raise ValueError("각 위젯을 순서에 한 번씩 지정하세요.")
    if (not isinstance(hidden, list) or any(w not in HYBRID_WIDGETS for w in hidden)
            or len(set(hidden)) != len(hidden) or len(hidden) >= len(order)):
        raise ValueError("표시할 위젯을 한 개 이상 선택하세요.")
    width = panel.get("width", 38)
    side = panel.get("side", "left")
    sensitivity = panel.get("sensitivity", 1)
    if type(width) is not int or not 30 <= width <= 60:
        raise ValueError("위젯 영역 너비는 30~60% 정수만 지정할 수 있습니다.")
    if side not in ("left", "right"):
        raise ValueError("위젯 위치는 왼쪽 또는 오른쪽이어야 합니다.")
    if type(sensitivity) not in (int, float) or not 0.5 <= sensitivity <= 3:
        raise ValueError("터치패드 감도는 0.5~3배로 지정하세요.")
    return {"order": order[:], "hidden": [w for w in HYBRID_WIDGETS if w in hidden],
            "width": width, "side": side, "sensitivity": sensitivity}


def default_layout():
    return {"pages":[{"name":"기본","profile":"","buttons":[],"hybrid":[]}]}

def default_button(index):
    if index >= len(BASE):
        return {"empty":True}
    key, (label, icon, _) = list(BASE.items())[index]
    return {"label":label,"icon":icon,"ids":[key],"image":"","color":""}

def image_data(value):
    if not value:
        return ""
    if not isinstance(value,str) or len(value)>100000:
        raise ValueError("아이콘은 64KB 이하")
    try:
        header,encoded=value.split(",",1)
        if header not in ("data:image/png;base64","data:image/gif;base64"):
            raise ValueError("PNG/GIF만 허용")
        raw=base64.b64decode(encoded,validate=True)
        if not 0<len(raw)<=65536:
            raise ValueError("아이콘은 64KB 이하")
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != ("PNG" if "png" in header else "GIF") or not (0<im.width<=160 and 0<im.height<=160):
                raise ValueError("이미지는 160×160 이하")
            frames=getattr(im,"n_frames",1)
            if frames>30 or (im.format=="PNG" and frames!=1):
                raise ValueError("GIF 최대 30프레임, PNG 정지 이미지")
            for i in range(frames):
                im.seek(i)
                if frames>1 and im.info.get("duration",0)<70:
                    raise ValueError("GIF 프레임 간격 70ms 이상")
                im.load()
    except Exception as e:
        raise ValueError("유효한 160×160 PNG/GIF (64KB, 30프레임, 15fps 이하) 필요") from e
    return value

def normalize_button(b):
    if b is None:
        return None
    if not isinstance(b,dict):
        raise ValueError("버튼 형식 오류")
    if b.get("empty") is True:
        return {"empty":True}
    ids=b.get("ids")
    if not isinstance(ids,list) or not 1<=len(ids)<=5 or not all(isinstance(i,str) and ID.fullmatch(i) for i in ids):
        raise ValueError("동작 ID 형식 오류")
    if len(ids)!=1 and any(i in POWER for i in ids):
        raise ValueError("전원 동작은 단독 버튼으로 등록하세요.")
    color=b.get("color","")
    if not isinstance(color,str) or (color and not COLOR.fullmatch(color)):
        raise ValueError("색상 형식 오류")
    label=b.get("label","동작"); icon=b.get("icon","◇")
    if not isinstance(label,str) or not isinstance(icon,str):
        raise ValueError("버튼 이름 형식 오류")
    mode=b.get("icon_mode","auto")
    if mode not in ("auto","glyph","library"): raise ValueError("아이콘 표시 방식 오류")
    result={"label":label[:35],"icon":icon[:4],"ids":ids[:],"image":image_data(b.get("image","")),"color":color.lower(),"icon_mode":mode}
    if mode=="library":
        key=b.get("icon_key")
        if not isinstance(key,str) or key not in CATALOG:raise ValueError("지원하지 않는 기본 아이콘")
        result["icon_key"]=key
    tint=b.get("icon_tint","")
    if not isinstance(tint,str) or (tint and not COLOR.fullmatch(tint)):raise ValueError("아이콘 색상 형식 오류")
    if tint:result["icon_tint"]=tint.lower()
    scale=b.get("icon_scale","normal")
    if not isinstance(scale,str) or scale not in SCALES:raise ValueError("아이콘 크기 오류")
    if scale!="normal":result["icon_scale"]=scale
    if b.get("hold_disabled") is True:result["hold_disabled"]=True
    hold=b.get("hold_id","")
    if hold and not result.get("hold_disabled"):
        if not isinstance(hold,str) or not ID.fullmatch(hold) or hold in POWER or any(i in POWER for i in ids):
            raise ValueError("길게 누르기에는 전원 동작을 지정할 수 없습니다.")
        result["hold_id"]=hold
    return result

def normalize_layout(data):
    if not isinstance(data,dict) or not isinstance(data.get("pages"),list) or not 1<=len(data["pages"])<=12:
        raise ValueError("페이지는 1~12개")
    # Limit raw JSON before decoding/validating any images.
    if len(json.dumps(data,ensure_ascii=False).encode("utf-8"))>MAX_LAYOUT_BYTES-1024:
        raise ValueError("전체 버튼 설정은 512KB 이하")
    pages=[]
    for p in data["pages"]:
        if not isinstance(p,dict):
            raise ValueError("페이지 형식 오류")
        name=p.get("name","기본");profile=p.get("profile","")
        if not isinstance(name,str) or not isinstance(profile,str):
            raise ValueError("페이지 이름 형식 오류")
        buttons=p.get("buttons",[])
        hybrid=p.get("hybrid",buttons[:9] if isinstance(buttons,list) else [])
        if not isinstance(buttons,list) or len(buttons)>15 or not isinstance(hybrid,list) or len(hybrid)>9:
            raise ValueError("버튼 개수 초과")
        pages.append({"name":name[:24] or "기본","profile":profile[:100].lower(),
                      "buttons":[normalize_button(b) for b in buttons],
                      "hybrid":[normalize_button(b) for b in hybrid]})
    result={"pages":pages}
    if "hybrid_panel" in data:
        panel = normalize_hybrid_panel(data["hybrid_panel"])
        # Keep beta.55 layouts and no-op saves byte-compatible at defaults.
        if panel != normalize_hybrid_panel({}):
            result["hybrid_panel"] = panel
    default=data.get("default_page",0)
    if type(default) is not int or not 0<=default<len(pages):raise ValueError("기본 프로필 범위 오류")
    if default:result["default_page"]=default
    if "auto_profile" in data:
        if type(data["auto_profile"]) is not bool:raise ValueError("자동 프로필 전환 설정 오류")
        result["auto_profile"]=data["auto_profile"]
    if len(json.dumps(result,ensure_ascii=False).encode("utf-8"))>MAX_LAYOUT_BYTES-1024:
        raise ValueError("전체 버튼 설정은 512KB 이하")
    return result

class LayoutStore:
    def __init__(self,data_dir):
        self.directory=Path(data_dir)/"layouts"
        self.lock=threading.RLock()
    def _path(self,device):
        if not isinstance(device,str) or not DEVICE_ID.fullmatch(device):
            raise ValueError("잘못된 기기 ID")
        return self.directory/(device+".json")
    def get(self,device,revision=None,known_device=None):
        with self.lock:
            p=self._path(device)
            try:
                row=json.loads(p.read_text(encoding="utf-8"))
                rev=row["revision"]; layout=row["layout"]
                if type(rev) is not int or rev<1: raise ValueError("revision")
            except FileNotFoundError:
                rev=0;layout=None
            # A corrupt file is not silently replaced by an empty layout.
            result={"device":device,"revision":rev}
            if known_device!=device or revision!=rev:
                result["layout"]=copy.deepcopy(layout)
            return result
    def save(self,device,revision,layout):
        if type(revision) is not int or revision<0:
            raise ValueError("revision")
        with self.lock:
            current=self.get(device)
            if current["revision"]!=revision:
                return False,current
            clean=normalize_layout(layout)
            if current["layout"]==clean:
                return True,current
            row={"revision":revision+1,"layout":clean}
            self.directory.mkdir(parents=True,exist_ok=True)
            path=self._path(device);tmp=path.with_suffix(".tmp")
            tmp.write_text(json.dumps(row,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
            os.replace(tmp,path)
            return True,{"device":device,**row}
