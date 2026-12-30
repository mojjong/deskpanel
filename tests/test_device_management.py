"""Legacy pairing migration, identity, visibility and isolated revocation."""
import base64
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import deskpanel.agent as a
from deskpanel.config.layout import LayoutStore
from deskpanel.control.service import ControlService
from deskpanel.control.app_icon import png_data,digest
from PIL import Image

with TemporaryDirectory() as tmp:
    d,t=a.add_device(tmp,"DeskPanel Android")
    other,ot=a.add_device(tmp,"Old phone")
    model=a.device_model(base64.urlsafe_b64encode("Samsung SM-G991N".encode()).decode())
    assert model=="Samsung SM-G991N" and a.device_model("%%")==""
    with patch.object(a.time,"time",return_value=1000):
        a.touch_device(tmp,d,model,"100.69.40.81")
        assert a.remembered_peers(a.load_devices(tmp))==["100.69.40.81"]
        rows=a.device_records(tmp)
        assert rows[0]["id"]==d["id"] and rows[0]["live"] and rows[0]["name"]==model
        assert rows[1]["live"] is False and "token_hash" not in rows[0] and "route_peers" not in rows[0]
        assert a.rename_device(tmp,d["id"],"Desk phone")
        assert a.device_records(tmp)[0]["name"]=="Desk phone"
        assert a.find_device_by_token(tmp,t)["model"]==model
    with patch.object(a.time,"time",return_value=1016):
        assert not a.device_records(tmp)[0]["live"]
        assert a.device_records(tmp)[0]["last_seen"]==1000
    layouts=LayoutStore(tmp)
    image=png_data(Image.new("RGBA",(2,2),(1,200,3,255)))
    exe=Path(tmp)/"demo.exe";exe.write_bytes(b"test")
    calls=[]
    control=ControlService(tmp,runner=calls.append,available=lambda:True,icon_extractor=lambda p:image)
    aid=control.add("Demo","app",str(exe))
    assert layouts.save(d["id"],0,{"pages":[{"name":"Main","buttons":[{"ids":[aid],"label":"Demo"}]}]})[0]
    ids=a.layout_icon_ids(layouts,d["id"])
    assert ids=={aid} and not a.layout_icon_ids(layouts,other["id"])
    status=control.status(d,ids)
    assert not status["allowed"] and status["actions"][0]["icon_digest"]==digest(image)
    assert "path" not in status["actions"][0]
    assert control.app_icon(d,aid,digest(image),ids)[0]==200
    assert control.app_icon(other,aid,digest(image),a.layout_icon_ids(layouts,other["id"]))[0]==403
    assert control.run(d,{"id":"test","actions":[aid]})[0]==403 and not calls
    assert a.revoke_device(tmp,d["id"])
    assert a.find_device_by_token(tmp,t) is None and a.find_device_by_token(tmp,ot)
    assert not a.remembered_peers(a.load_devices(tmp))
    assert layouts.get(d["id"])["revision"]==1
    # Stale in-flight requests may not resurrect a deleted pairing.
    a.touch_device(tmp,d,model)
    assert a.find_device_by_token(tmp,t) is None
print("PASS device identity migration, LIVE/OFFLINE, alias, scoped pre-approval icons, isolated revoke, retained layout")
