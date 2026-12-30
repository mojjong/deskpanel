"""Remote control policy without injecting actual keystrokes."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.control.service import ControlService, parse_shortcut, POWER, BASE, EXTRA, execute, send_keys
from unittest.mock import patch
with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}
    req={"id":"a","actions":["mute"]}
    assert s.run(d,req)[0]==403 and not calls
    s.set_approved(["approved"],False)
    assert s.status(d)["allowed"] and len(s.status(d)["actions"])==len(BASE)+len(EXTRA)+len(POWER)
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
    for bad in ("WIN+CTRL+LEFT","WIN+CTRL+RIGHT","WIN+CTRL+D","WIN+CTRL+F4","WIN+TAB","WIN+R","ALT+F4","CTRL+INVALID","CTRL+S+T","CTRL+ALT+DELETE","CTRL+SHIFT+ESC","ALT","CTRL+CTRL+S"):
        try: parse_shortcut(bad)
        except ValueError: pass
        else: raise AssertionError(bad)
    assert parse_shortcut("CTRL+S")==[0x11,0x53]
    assert parse_shortcut("ALT+1")==[0x12,0x31]
    assert parse_shortcut("F5")==[0x74]
    assert parse_shortcut("NUM1")==[0x61]
    assert parse_shortcut("LEFT")==[0x25]
    assert parse_shortcut("ENTER")==[0x0D]
    assert parse_shortcut("ALT+CTRL+1")==[0x11,0x12,0x31]
    from deskpanel.config.profiles import clean_action
    for shortcut in ("ALT+1","F5","NUM1","SPACE","LEFT","ENTER","ESC","TAB","A","1"):
        row=clean_action({"id":"custom_0000000000000001","kind":"keys","label":"test","keys":parse_shortcut(shortcut)})
        assert row["keys"]==parse_shortcut(shortcut)
print("PASS control approval, whitelist, macro limits, replay/rate limit, persisted settings")

# Fixed virtual desktop shortcuts are available without a custom registration,
# never bypass device approval, and send only the specified key sequence.
from unittest.mock import MagicMock
with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}
    for i,(aid,expected) in enumerate((("desktop_left",[0x5B,0x11,0x25]),("desktop_right",[0x5B,0x11,0x27]),("desktop_create",[0x5B,0x11,0x44]),("desktop_close",[0x5B,0x11,0x73]),("desktop_view",[0x5B,0x09]))):
        request={"id":aid,"actions":[aid]}
        assert s.run(d,request)[0]==403
        s.set_approved([d["id"]],False)
        row=next(a for a in s.status(d)["actions"] if a["id"]==aid)
        assert row["kind"]=="keys" and not row["pro"] and not row["preset"]
        with patch("deskpanel.control.service.time.monotonic",return_value=100+i):
            assert s.run(d,request)[0]==200
        assert calls[-1]["keys"]==expected
        with patch("deskpanel.control.service.normal_windows",return_value=True),patch("deskpanel.control.service.send_keys") as keys:
            execute(calls[-1]);keys.assert_called_once_with(expected)
        api=MagicMock()
        with patch("deskpanel.control.service.ctypes.windll",api,create=True):
            send_keys(calls[-1]["keys"])
        extended={0x5B,0x25,0x27}
        assert [c.args for c in api.user32.keybd_event.call_args_list]==[
            (k,0,int(k in extended),0) for k in expected]+[
            (k,0,2|int(k in extended),0) for k in reversed(expected)]
        s.set_approved([],False)
    assert not s.config["actions"]
print("PASS fixed virtual desktop switching, key release and device authorization")

with TemporaryDirectory() as tmp:
    calls=[]
    s=ControlService(tmp,runner=calls.append,available=lambda:True)
    d={"id":"approved"}; other={"id":"other"}
    request={"id":"off","actions":["power_shutdown"]}
    assert s.run(d,request)[0]==403
    s.set_approved(["approved","other"],False)
    assert all(a in {x["id"] for x in s.status(d)["actions"]} for a in POWER)
    with patch("deskpanel.control.service.time.monotonic",return_value=100):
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
    with patch("deskpanel.control.service.time.monotonic",return_value=131):
        assert s.run(d,{**req,"confirmation":c["confirmation"]})[0]==403
        assert len(calls)==1
        code,c=s.run(d,req);assert code==428
        assert s.run(d,{**req,"confirmation":c["confirmation"]})[0]==200 and calls[-1]["operation"]=="restart"
    for n,action in enumerate(("power_sleep","power_lock")):
        with patch("deskpanel.control.service.time.monotonic",return_value=140+n):
            assert s.run(d,{"id":action,"actions":[action]})[0]==200
            assert calls[-1]["operation"]==POWER[action][2]
    code,c=s.run(d,{"id":"revoke","actions":["power_shutdown"]});assert code==428
    s.set_approved([],False);s.set_approved(["approved"],False)
    assert s.run(d,{"id":"revoke","actions":["power_shutdown"],"confirmation":c["confirmation"]})[0]==403
    assert len(calls)==4
print("PASS builtin power whitelist, no macros, confirmation binding/expiry/replay/revocation, sleep/lock dispatch")

# Mock actual Windows APIs: tests never shut down, restart, sleep or lock the runner.
from deskpanel.control.power import execute_power
with patch("deskpanel.control.power.shutdown_command",side_effect=lambda restart:["system32/shutdown.exe","/r" if restart else "/s","/t","0"]),patch("deskpanel.control.power.subprocess.run") as run:
    execute_power("shutdown");execute_power("restart")
    assert run.call_args_list[0].args[0]==["system32/shutdown.exe","/s","/t","0"]
    assert run.call_args_list[1].args[0]==["system32/shutdown.exe","/r","/t","0"]
    assert all(x.kwargs["shell"] is False for x in run.call_args_list)
with patch("deskpanel.control.power.suspend") as sleep:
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
from deskpanel.control.local_targets import close_program, CloseRequestError
from unittest.mock import patch
with TemporaryDirectory() as tmp:
    exe=Path(tmp)/"program.exe";exe.touch()
    other=Path(tmp)/"other";other.mkdir();other=other/"program.exe";other.touch()
    with patch("deskpanel.control.local_targets.visible_program_windows",return_value=[(1,11,str(exe)),(2,12,str(other)),(3,13,str(exe))]),patch("deskpanel.control.local_targets.post_window_close",side_effect=[True,False]) as post:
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
        with patch("deskpanel.control.local_targets.visible_program_windows",return_value=windows),patch("deskpanel.control.local_targets.post_window_close",return_value=allowed):
            code,result=svc.run(dev,{"id":rid,"actions":[aid]})
            assert code==status,(code,result)
            assert result==({"error":error} if error else {"ok":True,"close_requested":1,"close_failed":0}),result
print("PASS exact executable close, partial failure, no window, blocked and success")

# Automatic IDs are derived from registered openers, no extra action slots or
# persistent target paths in layouts. Old buttons therefore gain automatic close.
from deskpanel.control.local_targets import auto_close_id,app_close_candidates,close_launched_app,close_precise_local,_PRECISE_CLOSE_PS
from deskpanel.config.layout import normalize_button
from types import SimpleNamespace
import os, subprocess, base64
with TemporaryDirectory() as tmp:
    root=Path(tmp); install=root/"StarDesk";install.mkdir()
    launcher=install/"StarDesk.exe";launcher.touch()
    (install/"bin").mkdir()
    gui=install/"bin"/"StarDesk.exe";gui.touch()
    foreign=root/"StarDesk.exe";foreign.touch()
    unrelated=install/"Other.exe";unrelated.touch()
    file=root/"문서 'test'.xlsx";file.touch()
    unsupported=root/"note.txt";unsupported.touch()
    svc=ControlService(root/"service",runner=lambda a:{"close_requested":1,"close_failed":0},available=lambda:True,icon_extractor=lambda _:"")
    app_id=svc.add("StarDesk","app",str(launcher))
    file_id=svc.add("문서","file",str(file));folder_id=svc.add("폴더","folder",str(root))
    device={"id":"dev-12345678"}
    svc.set_approved([device["id"]],True)
    ids=svc.actions()
    for aid in (app_id,file_id,folder_id):
        auto=auto_close_id(ids[aid]);assert auto=="close_"+aid
        assert ids[auto]["target"]==ids[aid]
        row=next(a for a in svc.status(device)["actions"] if a["id"]==aid)
        assert row["auto_close_id"]==auto and "path" not in row
        assert svc.run({"id":"unknown"},{"id":"bad","actions":[auto]})[0]==403
    close_id=auto_close_id(ids[app_id])
    assert svc.run(device,{"id":"macroclose","actions":[close_id,"mute"]})[0]==400
    assert svc.run(device,{"id":"closeone","actions":[close_id]})==(200,{"ok":True,"close_requested":1,"close_failed":0})
    assert len(svc.config["actions"])==3
    assert normalize_button({"ids":[app_id],"hold_disabled":True})["hold_disabled"] is True
    assert normalize_button({"ids":[app_id],"hold_id":"next"})["hold_id"]=="next"
    assert "hold_disabled" not in normalize_button({"ids":[app_id]})
    windows=[(1,11,str(launcher)),(2,12,str(gui)),(3,13,str(foreign)),(4,14,str(unrelated))]
    assert app_close_candidates(ids[app_id],windows,set())==[windows[1]]
    assert app_close_candidates(ids[app_id],[windows[2],windows[3]],{14})==[windows[3]]
    assert app_close_candidates(ids[app_id],[windows[2]],set())==[]
    with patch("deskpanel.control.local_targets.visible_program_windows",return_value=windows),patch("deskpanel.control.local_targets.observed_pids",return_value=set()),patch("deskpanel.control.local_targets.post_window_close",return_value=True) as post:
        assert close_launched_app(ids[app_id])["close_requested"]==1
        post.assert_called_once_with(2,12,str(gui))
    with patch("deskpanel.control.local_targets.visible_program_windows",return_value=windows+[(5,15,str(gui))]),patch("deskpanel.control.local_targets.observed_pids",return_value=set()),patch("deskpanel.control.local_targets.post_window_close") as post:
        try:close_launched_app(ids[app_id])
        except CloseRequestError as exc:assert exc.code=="close_ambiguous"
        else:raise AssertionError("ambiguous launch")
        post.assert_not_called()
    with patch("deskpanel.control.local_targets.subprocess.run",return_value=SimpleNamespace(returncode=0,stdout="ok\n")) as run:
        assert close_precise_local(ids[file_id])["close_requested"]==1
        args,kwargs=run.call_args
        assert kwargs["env"]["DESKPANEL_CLOSE_TARGET"]==str(file.resolve())
        assert kwargs["env"]["DESKPANEL_CLOSE_KIND"]=="file" and kwargs["shell"] is False
        assert str(file) not in " ".join(args[0])
        assert base64.b64decode(args[0][-1]).decode("utf-16-le")==_PRECISE_CLOSE_PS
        assert close_precise_local(ids[folder_id])["close_requested"]==1
        try:close_precise_local({"kind":"file","path":str(unsupported)})
        except CloseRequestError as exc:assert exc.code=="close_unsupported"
        else:raise AssertionError("unsupported file")
        assert run.call_count==2
    for error in ("close_unsaved","close_ambiguous","program_not_running","close_blocked"):
        with patch("deskpanel.control.local_targets.subprocess.run",return_value=SimpleNamespace(returncode=0,stdout=error)):
            try:close_precise_local(ids[file_id])
            except CloseRequestError as exc:assert exc.code==error
            else:raise AssertionError(error)
    svc.remove(app_id)
    assert close_id not in svc.actions()
if os.name=="nt":
    # Parse the fixed script in real Windows PowerShell without opening/closing anything.
    script=base64.b64encode(_PRECISE_CLOSE_PS.encode("utf-16-le")).decode("ascii")
    result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "$t=$null;$e=$null;$s=[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($env:DESKPANEL_TEST_PS)); [System.Management.Automation.Language.Parser]::ParseInput($s,[ref]$t,[ref]$e)>$null; if($e.Count){$e|Out-String|Write-Output;exit 1}"],
        env=dict(os.environ,DESKPANEL_TEST_PS=script),capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stdout+result.stderr
print("PASS automatic close registration, launcher/bin, descendant matching, ambiguity, exact document/folder dispatch and disabled override")
