"""Layout storage, mode independence, conflict handling, validation and isolation."""
import tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel_layout import LayoutStore, default_layout, normalize_layout
from deskpanel_studio import swap_slots, slot_value, set_slot
a,b="dev-00000001","dev-00000002"
with tempfile.TemporaryDirectory() as tmp:
    s=LayoutStore(tmp)
    assert s.get(a)=={"device":a,"revision":0,"layout":None}
    p=default_layout()
    # Default buttons can move to new slots; empty is explicit, and other mode is unchanged.
    swap_slots(p["pages"][0],"hybrid",0,8)
    assert slot_value(p["pages"][0],"hybrid",0)=={"empty":True}
    assert slot_value(p["pages"][0],"hybrid",8)["ids"]==["volume_up"]
    assert slot_value(p["pages"][0],"control",0)["ids"]==["volume_up"]
    set_slot(p["pages"][0],"control",6,{"label":"Custom","ids":["mute","next"],"icon":"M","color":"#336655"})
    ok,r=s.save(a,0,p)
    assert ok and r["revision"]==1 and r["layout"]["pages"][0]["buttons"][6]["color"]=="#336655"
    assert "layout" not in s.get(a,1,a)
    assert s.get(a,1,b)["layout"]==r["layout"]
    assert s.get(b)["layout"] is None
    assert not s.save(a,0,default_layout())[0]
    assert s.save(a,1,p)[1]["revision"]==1
    assert LayoutStore(tmp).get(a)["layout"]==r["layout"]
    for invalid in ({"pages":[]},{"pages":[{"buttons":[{"ids":["a"]*6}]}]},{"pages":[{"buttons":[{"ids":["x"],"image":"data:image/png;base64,AAAA"}]}]},
                    {"pages":[{"buttons":[{"ids":["x"],"color":"url(abc)"}]}]},{"pages":[{"buttons":[{"ids":["x;cmd"]}]}]}):
        try:normalize_layout(invalid)
        except ValueError:pass
        else:raise AssertionError(invalid)
    try:s.get("../devices")
    except ValueError:pass
    else:raise AssertionError("path traversal")
print("PASS mode-aware layout, slot swap, persistence, CAS, per-device isolation, validation")

# Default profile is optional for older clients, validated and persisted per device.
with tempfile.TemporaryDirectory() as tmp:
    store=LayoutStore(tmp)
    layout=default_layout()
    layout["pages"].append({"name":"기본 업무","profile":"","buttons":[],"hybrid":[]})
    layout["default_page"]=1
    ok,row=store.save(a,0,layout)
    assert ok and row["layout"]["default_page"]==1
    assert LayoutStore(tmp).get(a)["layout"]["default_page"]==1
    assert "default_page" not in normalize_layout(default_layout())
    for invalid in (-1,2,True,"1",None):
        try:normalize_layout({**layout,"default_page":invalid})
        except ValueError:pass
        else:raise AssertionError(invalid)
print("PASS default profile backward compatibility, validation and persistence")
