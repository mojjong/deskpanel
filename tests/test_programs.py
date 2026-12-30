"""Discover and resolve local .lnk files without executing them."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.control.programs import discover_shortcuts,resolve_program,desktop_folder,validate_arguments,read_shortcut,_shell_link,_com_method,_com_check
from deskpanel.control.service import ControlService,execute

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
    with patch("deskpanel.control.service.resolve_program",return_value=target):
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
    with patch("deskpanel.control.service.normal_windows",return_value=True),patch("deskpanel.control.service.subprocess.Popen") as popen:
        execute(saved)
        assert popen.call_args.kwargs["executable"]==target["path"]
        assert popen.call_args.kwargs["shell"] is False
        assert popen.call_args.args[0].endswith(' --profile "Work Space"')
    print("PASS discover shortcuts, local target/options snapshot, permission gate and shell-free execution")

    if os.name=="nt":
        # Create a real Unicode Shell Link through the same Windows interfaces.
        import shutil
        from ctypes import wintypes
        source=root/"한글 프로그램.exe"
        shutil.copyfile(Path(os.environ["SystemRoot"])/"System32"/"notepad.exe",source)
        actual=desktop/"한글 이름.lnk"
        with _shell_link() as (link,persist):
            _com_check(_com_method(link,20,wintypes.LPCWSTR)(link,str(source)))
            _com_check(_com_method(link,11,wintypes.LPCWSTR)(link,'--example "hello world"'))
            _com_check(_com_method(link,9,wintypes.LPCWSTR)(link,str(root)))
            _com_check(_com_method(persist,6,wintypes.LPCWSTR,wintypes.BOOL)(persist,str(actual),True))
        resolved=resolve_program(actual)
        assert Path(resolved["path"]).samefile(source)
        assert resolved["arguments"]=='--example "hello world"'
        assert Path(resolved["cwd"]).samefile(root)
        assert Path(desktop_folder()).is_dir()
        assert any("한글 이름" in n for n,_ in discover_shortcuts([("Desktop",desktop,False)]))
        service=ControlService(root/"actual-data",available=lambda:True,icon_extractor=lambda p:"")
        aid=service.add("한글 이름","app",str(actual))
        assert Path(service.actions()[aid]["path"]).samefile(source)
        print("PASS real Windows Unicode IShellLinkW .lnk, Unicode filename, target, options and working directory")
