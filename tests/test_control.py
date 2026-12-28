"""Remote control policy without injecting actual keystrokes."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel_control import ControlService, parse_shortcut, POWER
from unittest.mock import patch
with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}
    req={"id":"a","actions":["mute"]}
    assert s.run(d,req)[0]==403 and not calls
    s.set_approved(["approved"],False)
    assert s.status(d)["allowed"] and len(s.status(d)["actions"])==12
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

with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}; other={"id":"other"}
    request={"id":"off","actions":["power_shutdown"]}
    assert s.run(d,request)[0]==403
    s.set_approved(["approved","other"],False)
    assert all(a in {x["id"] for x in s.status(d)["actions"]} for a in POWER)
    with patch("deskpanel_control.time.monotonic",return_value=100):
        code,challenge=s.run(d,request)
        assert code==428 and not calls
        assert s.run(d,{"id":"macro","actions":["mute","power_shutdown"]})[0]==400
        confirmed={**request,"confirmation":challenge["confirmation"]}
        assert s.run(other,confirmed)[0]==403
        assert s.run(d,{**confirmed,"actions":["power_restart"]})[0]==403
        assert s.run(d,{**confirmed,"confirmation":"a"*48})[0]==403
        assert s.run(d,confirmed)[0]==200 and calls[-1]["operation"]=="shutdown"
        assert s.run(d,confirmed)[0]==409 and len(calls)==1
        req={"id":"restart","actions":["power_restart"]}
        code,c=s.run(d,req);assert code==428
    with patch("deskpanel_control.time.monotonic",return_value=131):
        assert s.run(d,{**req,"confirmation":c["confirmation"]})[0]==403
        assert len(calls)==1
        code,c=s.run(d,req);assert code==428
        assert s.run(d,{**req,"confirmation":c["confirmation"]})[0]==200 and calls[-1]["operation"]=="restart"
    for n,action in enumerate(("power_sleep","power_lock")):
        with patch("deskpanel_control.time.monotonic",return_value=140+n):
            assert s.run(d,{"id":action,"actions":[action]})[0]==200
            assert calls[-1]["operation"]==POWER[action][2]
    code,c=s.run(d,{"id":"revoke","actions":["power_shutdown"]});assert code==428
    s.set_approved([],False);s.set_approved(["approved"],False)
    assert s.run(d,{"id":"revoke","actions":["power_shutdown"],"confirmation":c["confirmation"]})[0]==403
    assert len(calls)==4
print("PASS builtin power whitelist, no macros, confirmation binding/expiry/replay/revocation, sleep/lock dispatch")

# Mock actual Windows APIs: tests never shut down, restart, sleep or lock the runner.
from deskpanel_power import execute_power
with patch("deskpanel_power.shutdown_command",side_effect=lambda restart:["system32/shutdown.exe","/r" if restart else "/s","/t","0"]),patch("deskpanel_power.subprocess.run") as run:
    execute_power("shutdown");execute_power("restart")
    assert run.call_args_list[0].args[0]==["system32/shutdown.exe","/s","/t","0"]
    assert run.call_args_list[1].args[0]==["system32/shutdown.exe","/r","/t","0"]
    assert all(x.kwargs["shell"] is False for x in run.call_args_list)
with patch("deskpanel_power.suspend") as sleep:
    execute_power("sleep");sleep.assert_called_once()
print("PASS fixed command dispatch (mocked, no actual power operation)")

# Website registration uses the same local-approval and icon transport policy.
import unittest
from test_websites import Websites
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Websites))
if not result.wasSuccessful():raise SystemExit(1)
from test_convenience import ConvenienceTests
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ConvenienceTests))
if not result.wasSuccessful():raise SystemExit(1)

# Close request reports actual matched window outcomes, not silent success.
from deskpanel_local_targets import close_program, CloseRequestError
from unittest.mock import patch
with TemporaryDirectory() as tmp:
    exe=Path(tmp)/"program.exe";exe.touch()
    other=Path(tmp)/"other";other.mkdir();other=other/"program.exe";other.touch()
    with patch("deskpanel_local_targets.visible_program_windows",return_value=[(1,11,str(exe)),(2,12,str(other)),(3,13,str(exe))]),patch("deskpanel_local_targets.post_window_close",side_effect=[True,False]) as post:
        assert close_program(str(exe))=={"close_requested":1,"close_failed":1}
        assert [c.args[:2] for c in post.call_args_list]==[(1,11),(3,13)]
    svc=ControlService(Path(tmp)/"service",runner=lambda action:close_program(action["path"]),available=lambda:True)
    aid=svc.add("닫기","app_close",str(exe))
    dev={"id":"dev-12345678"};svc.set_approved([dev["id"]],True)
    assert svc.status(dev)["foreground_enabled"] is True
    for rid,windows,allowed,status,error in (
        ("none",[],True,409,"program_not_running"),
        ("blocked",[(1,11,str(exe))],False,403,"close_blocked"),
        ("success",[(1,11,str(exe))],True,200,None)):
        svc.last=0
        with patch("deskpanel_local_targets.visible_program_windows",return_value=windows),patch("deskpanel_local_targets.post_window_close",return_value=allowed):
            code,result=svc.run(dev,{"id":rid,"actions":[aid]})
            assert code==status,(code,result)
            assert result==({"error":error} if error else {"ok":True,"close_requested":1,"close_failed":0}),result
print("PASS exact executable close, partial failure, no window, blocked and success")
