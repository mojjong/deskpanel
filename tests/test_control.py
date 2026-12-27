"""Remote control policy without injecting actual keystrokes."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpet_control import ControlService, parse_shortcut
with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}
    req={"id":"a","actions":["mute"]}
    assert s.run(d,req)[0]==403 and not calls
    s.set_approved(["approved"],False)
    assert s.status(d)["allowed"] and len(s.status(d)["actions"])==8
    assert not s.status({"id":"other"})["allowed"]
    assert s.run(d,{"id":"a","actions":["shell","mute"]})[0]==400 and not calls
    assert s.run(d,{"id":"a","actions":["mute"],"cmd":"calc"})[0]==400
    assert s.run(d,{"id":"a","actions":["mute"]*6})[0]==400
    assert s.run(d,req)[0]==200 and len(calls)==1
    assert s.run(d,req)[0]==409 and len(calls)==1
    assert s.run(d,{"id":"b","actions":["mute"]})[0]==429
    s.add("Save","keys","CTRL+SHIFT+S")
    s2=ControlService(tmp,runner=calls.append,available=lambda:True)
    assert s2.status(d)["allowed"] and any(a["pro"] for a in s2.status(d)["actions"])
    s2.set_approved([],False)
    assert s2.run(d,req)[0]==403
    for bad in ("WIN+R","ALT+F4","CTRL+INVALID","CTRL+S+T"):
        try: parse_shortcut(bad)
        except ValueError: pass
        else: raise AssertionError(bad)
    assert parse_shortcut("CTRL+S")==[0x11,0x53]
print("PASS control approval, whitelist, macro limits, replay/rate limit, persisted settings")
