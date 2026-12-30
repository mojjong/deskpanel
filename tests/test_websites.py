"""Website registration, safe browser dispatch, bounded favicons and portable actions."""
import io
import ipaddress
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from deskpanel.control.app_icon import digest
from deskpanel.control.service import ControlService, execute
from deskpanel.config.layout import default_layout
from deskpanel.config.profiles import make_backup, plan_restore, commit_actions
import deskpanel.control.websites as web

class Websites(unittest.TestCase):
    def setUp(self):
        buf=io.BytesIO()
        Image.new("RGBA",(32,24),(30,200,130,255)).save(buf,format="PNG")
        self.png=buf.getvalue()
        self.icon=web.decode_icon(self.png)
        self.assertTrue(self.icon.startswith("data:image/png;base64,"))
    def test_url(self):
        self.assertEqual(web.normalize_url("youtube.com",implicit=True),"https://youtube.com")
        self.assertEqual(web.normalize_url("https://example.com/한글?a=1&b=2#x"),"https://example.com/%ED%95%9C%EA%B8%80?a=1&b=2#x")
        self.assertEqual(web.normalize_url("http://localhost:8765/"),"http://localhost:8765/")
        for url in ["file:///C:/a","javascript:alert(1)","ms-settings:","https://x@y.com","https://example.com\\evil","https://x.com/\n","https://x.com/\" --flag","https://x.com:99999/","--flag"]:
            with self.subTest(url=url),self.assertRaises(ValueError):web.normalize_url(url,implicit=True)
        for d in [{"url":"https://x.com","browser":"cmd"},{"url":"https://x.com","open_mode":"arg"},{"url":"file:///x"}]:
            with self.assertRaises(ValueError):web.website_fields(d)
    def test_browser_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            chrome=Path(temp)/"chrome.exe";firefox=Path(temp)/"firefox.exe"
            for p in [chrome,firefox]:p.write_bytes(b"MZ")
            with patch.object(web,"installed_browsers",return_value={"chrome":chrome,"firefox":firefox}),patch.object(web.subprocess,"Popen") as run,patch.object(web,"default_browser",return_value=("chrome",chrome)):
                url="https://youtube.com/watch?v=1&list=x"
                for browser,mode,expected in [
                    ("chrome","tab",[str(chrome),url]),("chrome","window",[str(chrome),"--new-window",url]),
                    ("firefox","tab",[str(firefox),"-new-tab",url]),("firefox","window",[str(firefox),"-new-window",url]),
                    ("default","window",[str(chrome),"--new-window",url])]:
                    web.open_website({"url":url,"browser":browser,"open_mode":mode})
                    self.assertEqual(run.call_args.args[0],expected)
                    self.assertFalse(run.call_args.kwargs["shell"])
                with self.assertRaises(ValueError):web.open_website({"url":url,"browser":"edge"})
                with patch("deskpanel.control.service.normal_windows",return_value=True):
                    execute({"kind":"website","url":url,"browser":"chrome","open_mode":"window"})
                    self.assertEqual(run.call_args.args[0],[str(chrome),"--new-window",url])
        with patch.object(web,"default_browser",return_value=None),patch.object(web.os,"startfile",create=True) as start:
            web.open_website({"url":"https://example.com","browser":"default"})
            start.assert_called_once_with("https://example.com")
            with self.assertRaises(ValueError):web.open_website({"url":"https://example.com","open_mode":"window"})
    def test_favicon(self):
        seen=[]
        def fetch(url,deadline):
            seen.append(url)
            if url=="https://example.com/":
                return url,b'<link rel="icon" href="/assets/icon.png"><link rel="shortcut icon" href="/favicon.ico">',"text/html"
            if url.endswith("/assets/icon.png"):return url,self.png,"image/png"
            raise ValueError()
        self.assertEqual(web.extract_favicon("https://example.com/private?secret=abc#info",fetch),self.icon)
        self.assertEqual(seen,["https://example.com/","https://example.com/assets/icon.png"])
        def fallback(url,deadline):
            if url.endswith("/favicon.ico"):return url,self.png,"image/png"
            return url,b"<html></html>","text/html"
        self.assertEqual(web.extract_favicon("https://example.com/",fallback),self.icon)
        self.assertEqual(web.extract_favicon("https://example.com/",lambda *_:(_ for _ in ()).throw(OSError())), "")
        with self.assertRaises(Exception):web.decode_icon(b"<svg/>")
        for addr in ["127.0.0.1","10.0.0.2","169.254.169.254","::1","fc00::1","224.0.0.1"]:
            with patch.object(web.socket,"getaddrinfo",return_value=[(2,1,6,"",(addr,80))]),self.assertRaises(ValueError):
                web.public_addresses("example.com",80)
        with patch.object(web.socket,"getaddrinfo",return_value=[(2,1,6,"",("8.8.8.8",80))]):
            self.assertEqual(web.public_addresses("example.com",80),["8.8.8.8"])
        # Redirect is resolved and validated before any private connection.
        response=Mock(status=302);response.getheader.return_value="http://127.0.0.1/secret"
        conn=Mock();conn.getresponse.return_value=response
        def lookup(host,port):
            if host=="example.com":return ["8.8.8.8"]
            raise ValueError("private")
        with patch.object(web,"public_addresses",side_effect=lookup),patch.object(web.http.client,"HTTPConnection",return_value=conn) as connect:
            with self.assertRaises(ValueError):web.fetch_public("http://example.com/",time.monotonic()+4)
            connect.assert_called_once()
    def test_registration_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            control=ControlService(tmp,runner=calls.append,available=lambda:True,favicon_extractor=lambda _:self.icon)
            aid=control.add("유튜브","website",{"url":"youtube.com","browser":"whale","open_mode":"window"})
            # Worker may already have finished; wait for the cache deterministically.
            control.fill_icons(wait=True)
            self.assertEqual(control.actions()[aid]["icon_digest"],digest(self.icon))
            device={"id":"dev-12345678"}
            self.assertEqual(control.run(device,{"id":"web","actions":[aid]})[0],403)
            control.set_approved([device["id"]],False)
            row=next(a for a in control.status(device)["actions"] if a["id"]==aid)
            self.assertNotIn("url",row);self.assertNotIn("browser",row);self.assertFalse(row["pro"])
            self.assertEqual(control.app_icon(device,aid,digest(self.icon))[1]["image"],self.icon)
            self.assertEqual(control.app_icon({"id":"other"},aid,digest(self.icon))[0],403)
            self.assertEqual(control.status({"id":"other"},[aid])["actions"][0]["icon_digest"],digest(self.icon))
            self.assertEqual(control.run(device,{"id":"web","actions":[aid],"url":"https://evil.com"})[0],400)
            self.assertEqual(control.run(device,{"id":"web","actions":[aid]})[0],200)
            self.assertEqual(calls[0]["url"],"https://youtube.com")
            layout=default_layout();layout["pages"][0]["hybrid"]=[{"ids":[aid],"label":"유튜브"}]
            backup=make_backup(layout,control.actions().values())
            other=ControlService(Path(tmp)/"restore",available=lambda:True)
            plan=plan_restore(backup,other)
            self.assertFalse(plan.warnings)
            commit_actions(other,plan.additions)
            self.assertEqual(other.actions()[aid]["browser"],"whale")
            self.assertEqual(other.actions()[aid]["open_mode"],"window")
            self.assertFalse(other.approved(device))
            self.assertEqual(plan_restore(backup,other).additions,[])
            self.assertEqual(ControlService(tmp).actions()[aid]["url"],"https://youtube.com")
            backup["actions"][0]["url"]="file:///C:/private"
            self.assertFalse(plan_restore(backup,other).additions)

if __name__=="__main__":unittest.main()
