"""Real Windows EXE icon extraction plus migration and per-device permissions."""
import base64
import io
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from deskpanel.control.app_icon import extract_icon, png_data, digest, MAX_PNG_BYTES
from deskpanel.control.service import ControlService

def validate(data):
    assert data.startswith("data:image/png;base64,")
    raw=base64.b64decode(data.split(",",1)[1],validate=True)
    assert 0<len(raw)<=MAX_PNG_BYTES
    with Image.open(io.BytesIO(raw)) as im:
        assert 0<im.width<=128 and 0<im.height<=128 and im.mode=="RGBA"
        assert im.getchannel("A").getextrema()[1]>0

im=Image.new("RGBA",(128,128),(0,0,0,0))
im.paste((70,120,245,255),(16,16,112,112))
data=png_data(im);validate(data)
assert Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))).getpixel((0,0))[3]==0
if os.name=="nt":
    real=extract_icon(sys.executable)
    if not real:
        real=extract_icon(str(Path(os.environ["SystemRoot"])/"System32"/"notepad.exe"))
    validate(real)
    print("PASS Windows executable icon extraction (no launch), valid PNG and alpha")
else:
    assert extract_icon(sys.executable)==""

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/"program.exe";p.write_bytes(b"not an exe")
    assert extract_icon(str(p))==""
    d={"id":"dev-00000001"};other={"id":"dev-00000002"}
    old=ControlService(tmp,available=lambda:True,icon_extractor=lambda p:"")
    aid=old.add("Old app","app",str(p))
    old.set_approved([d["id"]],False)
    s=ControlService(tmp,available=lambda:True,icon_extractor=lambda p:data)
    assert s.fill_icons()==1 and s.fill_icons()==0
    row=s.status(d)["actions"][-1]
    assert row["id"]==aid and row["icon_digest"]==digest(data)
    assert "icon_data" not in row and "path" not in row
    assert s.app_icon(other,aid,digest(data))[0]==403
    assert s.app_icon(d,aid,"a"*64)[0]==404
    code,result=s.app_icon(d,aid,digest(data))
    assert code==200 and result["image"]==data
    new=s.add("New app","app",str(p))
    assert s.actions()[new]["icon_data"]==data
    persisted=ControlService(tmp,available=lambda:True,icon_extractor=lambda p:"")
    assert persisted.app_icon(d,aid,digest(data))[1]["image"]==data
print("PASS legacy icon migration, new app auto extraction, deduplication, persistence, authorization")
