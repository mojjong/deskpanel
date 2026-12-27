"""Discover and resolve local .lnk files without executing them."""
import os
import sys
import base64
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpet_programs import discover_shortcuts,resolve_program,desktop_folder,validate_arguments,read_shortcut
from deskpet_control import ControlService,execute

with TemporaryDirectory() as tmp:
    root=Path(tmp);desktop=root/"desktop";desktop.mkdir()
    start=root/"start";start.mkdir();nested=start/"Utilities";nested.mkdir()
    exe=root/"Demo.exe";exe.write_bytes(b"not executable")
    link=desktop/"Easy App.lnk";link.touch()
    nestedlink=nested/"Other App.LNK";nestedlink.touch()
    (desktop/"Internet.url").touch()
    names=discover_shortcuts([("Desktop",desktop,False),("Start",start,True)])
    assert {n for n,_ in names}=={"Easy App [Desktop]","Other App [Start]"}
    assert resolve_program(exe)=={"path":str(exe.resolve())}
    row={"target":str(exe),"arguments":'--profile "Work Space"',"cwd":str(root)}
    target=resolve_program(link,lambda _:row)
    assert target=={"path":str(exe.resolve()),"arguments":row["arguments"],"cwd":str(root.resolve())}
    for bad in ({"target":""},{"target":str(root/"missing.exe")},{"target":str(desktop)},
                {"target":str(exe),"arguments":"bad\x00arg"},{"target":r"\\server\share\app.exe"}):
        try:resolve_program(link,lambda _:bad)
        except (OSError,ValueError):pass
        else:raise AssertionError(bad)
    for name in ("cmd.exe","powershell.exe","wscript.exe"):
        try:validate_arguments(Path(name),"/c something")
        except ValueError:pass
        else:raise AssertionError(name)
    calls=[]
    service=ControlService(root/"data",runner=calls.append,available=lambda:True,icon_extractor=lambda p:"")
    with patch("deskpet_control.resolve_program",return_value=target):
        aid=service.add("Easy App","app",str(link))
    peer={"id":"dev-12345678"}
    service.set_approved([peer["id"]],False)
    assert service.run(peer,{"id":"test","actions":[aid]})[0]==200 and calls[0]["path"]==target["path"]
    status=service.status(peer)["actions"][-1]
    assert "path" not in status and "arguments" not in status and "cwd" not in status
    assert service.run(peer,{"id":"bad","actions":[aid],"args":"changed"})[0]==400
    link.unlink()
    saved=ControlService(root/"data",available=lambda:True).actions()[aid]
    assert saved["arguments"]==target["arguments"] and saved["cwd"]==target["cwd"]
    with patch("deskpet_control.normal_windows",return_value=True),patch("deskpet_control.subprocess.Popen") as popen:
        execute(saved)
        assert popen.call_args.kwargs["executable"]==target["path"]
        assert popen.call_args.kwargs["shell"] is False
        assert popen.call_args.args[0].endswith(' --profile "Work Space"')
    print("PASS discover shortcuts, local target/options snapshot, permission gate and shell-free execution")

    if os.name=="nt":
        # Create a genuine Windows Shell shortcut to Notepad; never launch it.
        source=Path(os.environ["SystemRoot"])/"System32"/"notepad.exe"
        actual=desktop/"한글 이름.lnk"
        env=dict(os.environ,TEST_LINK=str(actual),TEST_TARGET=str(source),TEST_CWD=str(root))
        script=r"""
$ErrorActionPreference='Stop'
$s=New-Object -ComObject WScript.Shell
$l=$s.CreateShortcut($env:TEST_LINK)
$l.TargetPath=$env:TEST_TARGET
$l.Arguments='--example "hello world"'
$l.WorkingDirectory=$env:TEST_CWD
$l.Save()
"""
        powershell=Path(os.environ["SystemRoot"])/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        subprocess.run([str(powershell),"-NoProfile","-NonInteractive","-EncodedCommand",base64.b64encode(script.encode("utf-16le")).decode("ascii")],env=env,check=True,timeout=10)
        resolved=resolve_program(actual)
        assert Path(resolved["path"]).samefile(source)
        assert resolved["arguments"]=='--example "hello world"'
        assert Path(resolved["cwd"]).samefile(root)
        assert Path(desktop_folder()).is_dir()
        assert any("한글 이름" in n for n,_ in discover_shortcuts([("Desktop",desktop,False)]))
        service=ControlService(root/"actual-data",available=lambda:True,icon_extractor=lambda p:"")
        assert Path(service.actions()[service.add("한글 이름","app",str(actual))]["path"]).samefile(source)
        print("PASS real Windows WScript Shell .lnk, Unicode filename, target, options and working directory")
