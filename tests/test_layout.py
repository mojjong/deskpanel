"""Layout storage, mode independence, conflict handling, validation and isolation."""
import tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.config.layout import LayoutStore, default_layout, normalize_layout
from deskpanel.studio.editor import swap_slots, slot_value, set_slot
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

# Bundled catalog parity, license notices, validation and profile round-trip.
import json,re
from deskpanel.studio.button_icons import CATALOG,MASKS,LICENSE,BUILTINS, name_icon, action_icon, auto_image, search_icons, icon_image
from deskpanel.config.layout import normalize_button
from deskpanel.config.profiles import make_backup
root=Path(__file__).resolve().parents[1]
html=(root/"index.html").read_text(encoding="utf-8")
web=json.loads(re.search(r"var BUTTON_ICON_DATA=(.*?);\n",html).group(1))
assert len(CATALOG)==len(MASKS)==197 and set(CATALOG)==set(web["icons"])
assert web["builtins"]==BUILTINS
desktop_icons={"desktop_left":"desktop-prev","desktop_right":"desktop-next","desktop_create":"desktop-add","desktop_close":"desktop-close","desktop_view":"desktop-task-view"}
assert all(BUILTINS[aid]==key for aid,key in desktop_icons.items())
assert len({MASKS[key] for key in desktop_icons.values()})==5
for aid,key in desktop_icons.items():
    # Builtin auto art wins over stale glyphs left over from an earlier action.
    assert action_icon({"label":"old","ids":[aid],"icon":"⏻","icon_mode":"auto"})==key
    assert action_icon({"label":"custom","ids":[aid],"icon":"★","icon_mode":"glyph"})==""
    assert action_icon({"ids":[aid],"icon_mode":"library","icon_key":"star"})=="star"
assert json.loads(re.search(r"var BUTTON_ICON_LICENSE=(.*?);\n",html).group(1))==LICENSE==(root/"LICENSE-icons.txt").read_text(encoding="utf-8")
for key,(label,category) in CATALOG.items():
    assert web["icons"][key][:2]==[label,category]
    image=icon_image(key,"#f87171",32)
    assert image.size==(32,32) and image.getchannel("A").getextrema()==(0,255),key
assert "download" in search_icons("다운로드") and "download" in search_icons("download")
assert name_icon("Downloads")=="download" and name_icon("엑셀")=="file-spreadsheet"
custom={"label":"Downloads","ids":["custom_0000000000000001"]}
action={"kind":"folder","label":"폴더","icon_data":"test"}
assert action_icon(custom,action)=="download" and not auto_image(custom,action)
assert action_icon(custom,{"kind":"file","path":"document.xlsx"})=="file-spreadsheet"
assert auto_image(custom,{"kind":"app","icon_data":"test"})=="test"
assert action_icon({"label":"Custom","ids":["mute"],"icon_mode":"glyph","icon":"★"},{"label":"음소거","icon":"♫"})==""
button=normalize_button({**custom,"ids":["mute"],"icon_mode":"library","icon_key":"star","icon_tint":"#F87171","icon_scale":"large"})
assert button["icon_key"]=="star" and button["icon_tint"]=="#f87171" and button["icon_scale"]=="large"
with tempfile.TemporaryDirectory() as tmp:
    layout=default_layout()
    set_slot(layout["pages"][0],"hybrid",0,button)
    s=LayoutStore(tmp)
    assert s.save(a,0,layout)[0]
    persisted=LayoutStore(tmp).get(a)["layout"]
    assert persisted["pages"][0]["hybrid"][0]==button
    assert make_backup(persisted,[])["layout"]["pages"][0]["hybrid"][0]==button
for invalid in ({"icon_key":"__proto__"},{"icon_tint":"url(x)"},{"icon_scale":{}},{"icon_scale":"huge"}):
    try:normalize_button({**button,**invalid})
    except ValueError:pass
    else:raise AssertionError(invalid)
print("PASS 197 bundled icons, license parity, search/name rules, PNG priority, custom color/size persistence and backup")

from deskpanel.studio.dialog import centered_bounds
assert centered_bounds((0,0,1920,1040),720,400)==(600,320,720,400)
assert centered_bounds((-1920,0,0,1040),720,400)==(-1320,320,720,400)
assert centered_bounds((50,60,650,480),900,500)==(50,60,600,420)
print("PASS popup center, negative-coordinate monitors and work-area clamping")

# PC-managed automatic profile flag is optional in older layouts and survives backup.
for flag in (True,False):
    x=default_layout();x["auto_profile"]=flag
    assert normalize_layout(x)["auto_profile"] is flag
    assert make_backup(x,[])["layout"]["auto_profile"] is flag
for flag in (0,1,None,"false",{}):
    try:normalize_layout({**default_layout(),"auto_profile":flag})
    except ValueError:pass
    else:raise AssertionError(flag)
print("PASS PC-owned auto profile validation and backup")
