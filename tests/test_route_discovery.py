import hashlib
import json
import socket
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import deskpet_routes as r

class RouteTests(unittest.TestCase):
    def test_routes(self):
        def addr(ip,mask): return SimpleNamespace(family=socket.AF_INET,address=ip,netmask=mask)
        ips={"Ethernet 4":[addr("192.168.42.10","255.255.255.0")],
             "Wi-Fi":[addr("192.168.0.20","255.255.255.0")],
             "Tailscale":[addr("100.100.12.5","255.255.255.255")],
             "Public":[addr("8.8.8.8","255.255.255.0")]}
        with patch.object(r.psutil,"net_if_addrs",return_value=ips),patch.object(r.psutil,"net_if_stats",return_value={x:SimpleNamespace(isup=True) for x in ips}):
            routes, dest=r.collect_routes({"Ethernet 4":{"desc":"Remote NDIS Compatible Device","gateway":["192.168.42.1"]}})
            self.assertEqual([x["kind"] for x in routes],["usb","lan","tailscale"])
            self.assertIn(("192.168.42.10","192.168.42.1"),dest)
            self.assertNotIn("100.100.12.5",[x[0] for x in dest])
            self.assertEqual(r.collect_routes({}, "127.0.0.1"),([],[]))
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
