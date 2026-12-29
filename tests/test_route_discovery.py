import hashlib
import json
import socket
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import deskpanel_routes as r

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
            m=r.windows_adapters()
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
if __name__=="__main__": unittest.main()
