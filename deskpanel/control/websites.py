"""Locally registered HTTP(S) website actions and bounded, cookie-free favicon retrieval."""
import ctypes
import http.client
import io
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit, urljoin, quote
from deskpanel.control.programs import local_path
from deskpanel.control.app_icon import png_data

BROWSERS = {
    "chrome": ("Chrome", "chrome.exe", r"Google\Chrome\Application\chrome.exe"),
    "edge": ("Edge", "msedge.exe", r"Microsoft\Edge\Application\msedge.exe"),
    "whale": ("네이버 웨일", "whale.exe", r"Naver\Naver Whale\Application\whale.exe"),
    "firefox": ("Firefox", "firefox.exe", r"Mozilla Firefox\firefox.exe"),
    "brave": ("Brave", "brave.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
    "vivaldi": ("Vivaldi", "vivaldi.exe", r"Vivaldi\Application\vivaldi.exe"),
}
MAX_BYTES = 512 * 1024
TIMEOUT = 8

def normalize_url(value, *, implicit=False):
    if not isinstance(value,str) or not value or len(value)>4096 or any(c.isspace() or ord(c)<32 or ord(c)==127 or c in '\\"<>' for c in value):
        raise ValueError("올바른 HTTP/HTTPS 웹사이트 주소를 입력하세요.")
    if implicit and "://" not in value:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:",value) and not re.match(r"^[^/:]+:\d+(?:/|$)",value):
            raise ValueError("HTTP/HTTPS 웹사이트만 등록할 수 있습니다.")
        value="https://"+value
    try:
        p=urlsplit(value)
        if p.scheme not in ("http","https") or not p.hostname or p.username is not None or p.password is not None or "%" in p.hostname:
            raise ValueError()
        host=p.hostname.encode("idna").decode("ascii").lower()
        if ":" in host:
            ipaddress.IPv6Address(host);host="["+host+"]"
        elif not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",part) for part in host.rstrip(".").split(".")):
            raise ValueError()
        port=p.port
        if port is not None:host+=":"+str(port)
        result=urlunsplit((p.scheme,host,quote(p.path,safe="/:@!$&'()*+,;=-._~%"),quote(p.query,safe="/?:@!$&'()*+,;=-._~%"),quote(p.fragment,safe="/?:@!$&'()*+,;=-._~%")))
        if len(result)>4096:raise ValueError()
        return result
    except (ValueError,UnicodeError) as exc:
        raise ValueError("HTTP/HTTPS 주소만 허용하며 사용자명·비밀번호는 입력할 수 없습니다.") from exc

def website_fields(value):
    if not isinstance(value,dict):raise ValueError("웹사이트 등록 형식 오류")
    browser=value.get("browser","default")
    mode=value.get("open_mode","tab")
    if browser not in ("default",*BROWSERS) or mode not in ("tab","window"):
        raise ValueError("브라우저 또는 열기 방식이 올바르지 않습니다.")
    return {"url":normalize_url(value.get("url"),implicit=True),"browser":browser,"open_mode":mode}

def _valid_exe(value, expected):
    try:
        p=local_path(os.path.expandvars(str(value)).strip('"'),".exe")
        return p if p.name.casefold()==expected else None
    except (OSError,ValueError,TypeError):return None

def installed_browsers():
    if os.name!="nt":return {}
    import winreg
    result={}
    for key,(_,exe,relative) in BROWSERS.items():
        candidates=[]
        for root in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(root,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"+"\\"+exe,0,winreg.KEY_READ|view) as reg:
                        candidates.append(winreg.QueryValue(reg,None))
                except OSError:pass
        for env in ("LOCALAPPDATA","ProgramFiles","ProgramFiles(x86)","ProgramW6432"):
            if os.environ.get(env):candidates.append(Path(os.environ[env])/relative)
        for path in candidates:
            if p:=_valid_exe(path,exe):
                result[key]=p;break
    return result

def default_browser():
    """Resolve HTTP association to the actual installed executable, not its command string."""
    if os.name!="nt":return None
    try:
        fn=ctypes.windll.shlwapi.AssocQueryStringW
        fn.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_uint)]
        fn.restype=ctypes.c_long
        buf=ctypes.create_unicode_buffer(32768);size=ctypes.c_uint(len(buf))
        if fn(0x1000,2,"https",None,buf,ctypes.byref(size))!=0:return None
        basename=Path(buf.value).name.casefold()
        for key,(_,exe,_) in BROWSERS.items():
            if basename==exe and (p:=_valid_exe(buf.value,exe)):return key,p
    except (OSError,ValueError,AttributeError):pass
    return None

def open_website(action):
    fields=website_fields(action)
    browser,mode,url=fields["browser"],fields["open_mode"],fields["url"]
    if browser=="default":
        chosen=default_browser()
        if chosen is None:
            if mode=="window":raise ValueError("기본 브라우저의 새 창을 지원하지 않습니다. 브라우저를 직접 선택하세요.")
            os.startfile(url)  # HTTPS/HTTP only; unknown default handles the tab itself.
            return
        browser,path=chosen
    else:
        path=installed_browsers().get(browser)
        if path is None:raise ValueError("선택한 브라우저가 설치되어 있지 않습니다.")
    args=[str(path)]
    if mode=="window":args.append("-new-window" if browser=="firefox" else "--new-window")
    elif browser=="firefox":args.append("-new-tab")
    # Chromium opens a passed URL in a new tab of the running normal browser.
    args.append(url)
    subprocess.Popen(args,executable=str(path),cwd=str(path.parent),shell=False,
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def public_addresses(host,port):
    addresses=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    valid=[]
    for family,_,_,_,addr in addresses:
        ip=ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip,"ipv4_mapped",None):
            raise ValueError("공개 주소의 파비콘만 자동 조회합니다.")
        if addr[0] not in valid:valid.append(addr[0])
    if not valid:raise ValueError("DNS 조회 실패")
    return valid

def fetch_public(url,deadline):
    """Validate every redirect and pin the resolved public IP to avoid DNS rebinding."""
    for _ in range(3):
        url=normalize_url(url);p=urlsplit(url)
        port=p.port or (443 if p.scheme=="https" else 80)
        if port not in (80,443):raise ValueError("아이콘 조회는 기본 웹 포트만 허용합니다.")
        ip=public_addresses(p.hostname,port)[0]
        remain=deadline-time.monotonic()
        if remain<=0:raise TimeoutError()
        timeout=min(remain,3)
        if p.scheme=="https":
            conn=http.client.HTTPSConnection(p.hostname,port,timeout=timeout,context=ssl.create_default_context())
        else:conn=http.client.HTTPConnection(p.hostname,port,timeout=timeout)
        # stdlib HTTPSConnection still validates certificate/SNI against p.hostname.
        conn._create_connection=lambda address,timeout=None,source_address=None: socket.create_connection((ip,port),timeout,source_address)
        try:
            conn.request("GET",urlunsplit(("","",p.path or "/",p.query,"")),headers={"User-Agent":"DeskPanel-Favicon/1","Accept":"image/*, text/html","Accept-Encoding":"identity","Connection":"close"})
            response=conn.getresponse()
            if response.status in (301,302,303,307,308):
                location=response.getheader("Location")
                if not location:raise ValueError("아이콘 리디렉션 오류")
                url=urljoin(url,location);continue
            if response.status!=200:raise ValueError("아이콘 조회 실패")
            data=bytearray()
            while True:
                if time.monotonic()>=deadline:raise TimeoutError()
                chunk=response.read(min(16384,MAX_BYTES+1-len(data)))
                if not chunk:break
                data.extend(chunk)
                if len(data)>MAX_BYTES:raise ValueError("아이콘 크기 제한")
            return url,bytes(data),response.getheader("Content-Type","")
        finally:conn.close()
    raise ValueError("아이콘 리디렉션 제한")

class IconLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag!="link":return
        row=dict(attrs);rel=(row.get("rel") or "").lower().split()
        if ("icon" in rel or "apple-touch-icon" in rel) and row.get("href") and len(self.links)<8:
            self.links.append(row["href"])

def decode_icon(data):
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in ("PNG","ICO","JPEG","GIF","WEBP") or not (0<im.width<=1024 and 0<im.height<=1024):
            return ""
        im.load()
        im=im.convert("RGBA");im.thumbnail((128,128),Image.Resampling.LANCZOS)
        square=Image.new("RGBA",(128,128));square.paste(im,((128-im.width)//2,(128-im.height)//2))
        return png_data(square)

def extract_favicon(url,fetch=fetch_public):
    """Never sends registered page path, query, cookies or authentication to an icon service."""
    deadline=time.monotonic()+TIMEOUT
    try:
        p=urlsplit(normalize_url(url));origin=urlunsplit((p.scheme,p.netloc,"/","",""))
    except ValueError:return ""
    candidates=[]
    try:
        final,body,ctype=fetch(origin,deadline)
        if "html" in ctype.lower():
            parser=IconLinks();parser.feed(body.decode("utf-8",errors="replace"))
            candidates=[urljoin(final,x) for x in parser.links]
    except Exception:pass
    candidates=list(dict.fromkeys(candidates))[:4]+[urljoin(origin,"favicon.ico")]
    for candidate in list(dict.fromkeys(candidates)):
        if time.monotonic()>=deadline:break
        try:
            _,body,_=fetch(candidate,deadline)
            if data:=decode_icon(body):return data
        except Exception:continue
    return ""
