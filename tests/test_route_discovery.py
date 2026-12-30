import ctypes as C
import hashlib
import json
import socket
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import deskpanel.network.routes as r

class RouteTests(unittest.TestCase):
    def test_routes(self):
        def addr(ip,mask): return SimpleNamespace(family=socket.AF_INET,address=ip,netmask=mask)
        ips={"이더넷 2":[addr("10.157.228.70","255.255.255.0")],
             "Wi-Fi":[addr("192.168.0.20","255.255.255.0")],
             "Tailscale":[addr("100.100.12.5","255.255.255.255")],
             "Public":[addr("8.8.8.8","255.255.255.0")]}
        with patch.object(r.psutil,"net_if_addrs",return_value=ips),patch.object(r.psutil,"net_if_stats",return_value={x:SimpleNamespace(isup=True) for x in ips}):
            # The names deliberately differ, reproducing the localized adapter lookup issue.
            meta=r.adapter_index([{"name":"이더넷 2 (local alias changed)","desc":"Remote NDIS based Internet Sharing Device","ips":["10.157.228.70"],"gateway":["10.157.228.17"]}])
            routes, dest=r.collect_routes(meta)
            self.assertEqual([x["kind"] for x in routes],["usb","lan","tailscale"])
            self.assertIn(("10.157.228.70","10.157.228.17"),dest)
            self.assertNotIn("100.100.12.5",[x[0] for x in dest])
            self.assertEqual(r.collect_routes({}, "127.0.0.1"),([],[]))
            peers=r.remembered_peers([{"route_peers":["100.69.40.81","10.157.228.17","8.8.8.8","192.168.99.99","100.69.40.81",123]}])
            self.assertEqual(peers,["100.69.40.81","10.157.228.17","192.168.99.99"])
            _,dest=r.collect_routes(meta,peers=peers)
            self.assertIn(("100.100.12.5","100.69.40.81"),dest)
            self.assertIn(("10.157.228.70","10.157.228.17"),dest)
            self.assertNotIn("192.168.99.99",[x[1] for x in dest])
            self.assertNotIn("8.8.8.8",[x[1] for x in dest])
    def test_utf8_metadata_and_logs(self):
        row={"name":"이더넷 2","desc":"Remote NDIS based Internet Sharing Device","ips":"10.157.228.70","gateway":"10.157.228.17"}
        data=json.dumps(row,ensure_ascii=False)
        with patch.object(r.os,"name","nt"),patch.object(r.subprocess,"run",return_value=SimpleNamespace(stdout=data)) as run:
            m=r.powershell_adapters()
            self.assertEqual(m["10.157.228.70"]["name"],"이더넷 2")
            self.assertEqual(m["10.157.228.70"]["gateway"],["10.157.228.17"])
            self.assertIn("OutputEncoding",run.call_args.args[0][-1])
            self.assertEqual(run.call_args.kwargs["encoding"],"utf-8-sig")
        logs=[];d=r.RouteDiagnostics(logs.append)
        for _ in range(5):d.metric("dev-12345678","10.157.228.70","10.157.228.17","usb")
        self.assertEqual(len(logs),1)
        self.assertIn("USB",logs[0])
        self.assertIn("10.157.228.70",logs[0])
        d.metric("dev-12345678","100.119.176.62","100.69.40.81","tailscale")
        self.assertEqual(len(logs),2)
        self.assertIn("TAILSCALE",logs[-1])
        d.metric("token-should-not-print","10.0.0.1","10.0.0.2","usb")
        self.assertEqual(len(logs),2)
    def test_proof(self):
        key=hashlib.sha256(b"token").hexdigest();nonce="ab"*16
        proof=r.sign(key,"deskpanel-route-request:"+nonce)
        routes=[{"ip":"192.168.42.10","kind":"usb"}]
        response=r.route_proof([{"token_hash":key}],nonce,proof,"192.168.42.10",8765,routes)
        data=json.loads(response["payload"])
        self.assertEqual(data["kind"],"usb")
        self.assertEqual(data["nonce"],nonce)
        self.assertEqual(response["mac"],r.sign(key,"deskpanel-route-response:"+response["payload"]))
        self.assertIsNone(r.route_proof([],nonce,proof,"192.168.42.10",8765,routes))
        self.assertIsNone(r.route_proof([{"token_hash":key}],"cd"*16,proof,"192.168.42.10",8765,routes))
        self.assertIsNone(r.route_proof([{"token_hash":key}],nonce,"00"*32,"192.168.42.10",8765,routes))
class NativeAdapterTests(unittest.TestCase):
    def test_x64_sdk_prefix_and_ipv4_metadata(self):
        from deskpanel.network.windows_adapters import _Adapter, _AddressNode, _SocketAddress, read_adapter_rows
        if C.sizeof(C.c_void_p)!=8:self.skipTest("x64 ABI")
        self.assertEqual((_Adapter.description.offset,_Adapter.friendly_name.offset,
                          _Adapter.gateway.offset,C.sizeof(_Adapter)),(64,72,208,216))
        self.assertEqual((_SocketAddress.length.offset,_AddressNode.address.offset,C.sizeof(_AddressNode)),(8,16,32))
        calls=[]
        def native(family,flags,reserved,base,needed):
            self.assertEqual(family,2);self.assertEqual(flags&0x80,0x80);self.assertIsNone(reserved)
            calls.append(C.cast(needed,C.POINTER(C.c_uint32)).contents.value)
            if len(calls)==1:
                C.cast(needed,C.POINTER(C.c_uint32)).contents.value=32000
                return 111
            off=0
            def alloc(size):
                nonlocal off
                pos=base+off;off+=(size+7)//8*8
                return pos
            def txt(value):
                raw=value.encode("utf-16-le")+bytes(2);ptr=alloc(len(raw));C.memmove(ptr,raw,len(raw));return ptr
            def node(ip,next=0):
                raw=bytes([2,0,0,0])+socket.inet_aton(ip)+bytes(8)
                ptr=alloc(C.sizeof(_AddressNode));addr=alloc(len(raw));C.memmove(addr,raw,len(raw))
                t=_AddressNode.from_address(ptr);t.length=C.sizeof(_AddressNode);t.next=next
                t.address.ptr=addr;t.address.length=len(raw)
                return ptr
            def adapter(index,name,desc,ips,gateways):
                ptr=alloc(C.sizeof(_Adapter));a=_Adapter.from_address(ptr)
                a.length=C.sizeof(_Adapter);a.index=index
                a.friendly_name=txt(name);a.description=txt(desc)
                for ip in reversed(ips):a.unicast=node(ip,a.unicast)
                for ip in reversed(gateways):a.gateway=node(ip,a.gateway)
                return ptr,a
            p1,a1=adapter(7,"이더넷 2","Remote NDIS based Internet Sharing Device",
                          ["10.157.228.70","10.157.228.71"],["10.157.228.17"])
            p2,a2=adapter(11,"Tailscale","Tailscale Tunnel",["100.100.12.5"],[])
            p3,a3=adapter(14,"Wi-Fi","Intel Wi-Fi",["192.168.0.20","127.0.0.1","8.8.8.8"],["192.168.0.1"])
            a1.next=p2;a2.next=p3
            return 0
        rows=read_adapter_rows(native)
        self.assertEqual(calls,[15*1024,32000])
        meta=r.adapter_index(rows)
        self.assertEqual(set(meta),{"10.157.228.70","10.157.228.71","100.100.12.5","192.168.0.20"})
        self.assertEqual(meta["10.157.228.70"],{"name":"이더넷 2","desc":"Remote NDIS based Internet Sharing Device","index":7,"gateway":["10.157.228.17"]})
        self.assertEqual(meta["10.157.228.70"],meta["10.157.228.71"])
        self.assertEqual(meta["192.168.0.20"]["gateway"],["192.168.0.1"])
        def addr(ip,mask):return SimpleNamespace(family=socket.AF_INET,address=ip,netmask=mask)
        # Real route selection is unchanged by the source of metadata, even
        # when localized UI aliases differ and the USB adapter's gateway matters.
        ips={"이더넷 (별칭 변경)":[addr("10.157.228.70","255.255.255.0")],
             "Wi-Fi":[addr("192.168.0.20","255.255.255.0")],
             "Tailscale":[addr("100.100.12.5","255.255.255.255")]}
        with patch.object(r.psutil,"net_if_addrs",return_value=ips),patch.object(r.psutil,"net_if_stats",return_value={x:SimpleNamespace(isup=True) for x in ips}):
            routes,dest=r.collect_routes(meta,peers=["100.69.40.81","10.157.228.99"])
            self.assertEqual([x["kind"] for x in routes],["usb","lan","tailscale"])
            self.assertIn(("10.157.228.70","10.157.228.17"),dest)
            self.assertIn(("100.100.12.5","100.69.40.81"),dest)

    def test_native_errors_and_buffer_bounds(self):
        from deskpanel.network.windows_adapters import _Adapter, read_adapter_rows
        if C.sizeof(C.c_void_p)!=8:self.skipTest("x64 ABI")
        for status in (232,1228):
            self.assertEqual(read_adapter_rows(lambda *_:status),[])
        with self.assertRaises(OSError):read_adapter_rows(lambda *_:5)
        trials=[]
        def huge(_fam,_flags,_reserved,_base,needed):
            trials.append(1);C.cast(needed,C.POINTER(C.c_uint32)).contents.value=100000000
            return 111
        with self.assertRaises(OSError):read_adapter_rows(huge)
        self.assertEqual(len(trials),1)
        def cycle(_fam,_flags,_reserved,base,_needed):
            a=_Adapter.from_address(base);a.length=C.sizeof(_Adapter);a.next=base
            return 0
        with self.assertRaises(ValueError):read_adapter_rows(cycle)
        def invalid(_fam,_flags,_reserved,base,_needed):
            a=_Adapter.from_address(base);a.length=C.sizeof(_Adapter);a.unicast=1
            return 0
        with self.assertRaises(ValueError):read_adapter_rows(invalid)

    def test_no_powershell_on_success_empty_or_rapid_native_changes(self):
        meta={"10.1.2.3":{"name":"new","desc":"rndis","index":1,"gateway":["10.1.2.1"]}}
        newer={"192.168.1.2":{"name":"wifi","desc":"Wi-Fi","index":2,"gateway":["192.168.1.1"]}}
        with patch.object(r,"windows_adapters",side_effect=[meta,newer,{}]) as native,patch.object(r,"powershell_adapters") as fallback:
            cache=r.AdapterMetadata()
            self.assertEqual(cache.refresh(0),meta)
            self.assertEqual(cache.refresh(2.9),meta)
            self.assertEqual(cache.refresh(3),newer)
            self.assertEqual(cache.refresh(6),{})
            self.assertEqual(native.call_count,3)
            fallback.assert_not_called()

    def test_native_failure_fallback_cooldown_and_recovery(self):
        good={"10.1.2.3":{"name":"usb","desc":"rndis","index":1,"gateway":[]}}
        with patch.object(r,"windows_adapters",side_effect=[None,None,good,None,{},None,None]) as native,patch.object(r,"powershell_adapters",side_effect=[good,None]) as fallback,patch.object(r,"log_line"):
            cache=r.AdapterMetadata()
            self.assertEqual(cache.refresh(0),good)
            self.assertEqual(cache.refresh(3),good)
            self.assertEqual(cache.refresh(6),good)
            self.assertEqual(cache.refresh(9),good)
            self.assertEqual(cache.refresh(12),{})
            self.assertEqual(cache.refresh(15),{})
            self.assertEqual(fallback.call_count,1)
            self.assertEqual(cache.refresh(303),{})
            self.assertEqual(fallback.call_count,2)
            self.assertEqual(native.call_count,7)

    def test_windows_wrapper_prefers_native_and_distinguishes_failure(self):
        with patch.object(r.os,"name","nt"),patch("deskpanel.network.windows_adapters.read_adapter_rows",return_value=[]) as read,patch.object(r.subprocess,"run") as run:
            self.assertEqual(r.windows_adapters(),{})
            read.side_effect=OSError("unavailable")
            self.assertIsNone(r.windows_adapters())
            run.assert_not_called()

if __name__=="__main__": unittest.main()
