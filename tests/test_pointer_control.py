"""Device authorization, stale packet handling, and fixed Win32 mouse input. Never moves a real mouse."""
import ctypes
import http.client
import json
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deskpanel.agent import add_device, revoke_device
from deskpanel.control.service import ControlService
from deskpanel.control.pointer import Input, ModifierActive, inject_mouse, mouse_events, pointer_events
from smoke_test import SmokeDirectory, launch, request, stop, wait_metrics


class PointerControls(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.events = []
        self.service = ControlService(self.tmp.name, available=lambda: True, pointer_runner=self.events.append)
        self.dev = {"id": "dev-a"}
        self.other = {"id": "dev-b"}
        self.pc = "a" * 16
        self.open = {"pointer": "open", "device": self.dev["id"], "pc_session": self.pc}

    def send(self, body, at=100.0, device=None):
        with patch("deskpanel.control.service.time.monotonic", return_value=at):
            return self.service.run(device or self.dev, body, self.pc)

    def start(self):
        self.service.set_approved([self.dev["id"], self.other["id"]], False)
        code, r = self.send(self.open)
        self.assertEqual((code, r["server_ms"]), (200, 100000))
        return r["session"]

    def test_capability_context_and_revocation(self):
        self.assertNotIn("pointer_v", self.service.status(self.dev))
        self.assertNotIn("pointer_gestures_v", self.service.status(self.dev))
        self.assertNotIn("pointer_clock_v", self.service.status(self.dev))
        self.assertEqual(self.send(self.open)[0], 403)
        session = self.start()
        self.assertEqual(self.service.status(self.dev)["pointer_v"], 1)
        self.assertEqual(self.service.status(self.dev)["pointer_gestures_v"], 1)
        self.assertEqual(self.service.status(self.dev)["pointer_clock_v"], 1)
        self.assertEqual(self.send(dict(self.open, device="dev-z"))[0], 409)
        self.assertEqual(self.send(dict(self.open, pc_session="old"))[0], 409)
        frame = dict(pointer="click", seq=1, deadline_ms=100450, session=session, button="left")
        self.assertEqual(self.send(frame, device=self.other)[0], 409)
        self.assertEqual(self.send(self.open)[0], 429)
        new = self.send(self.open, 100.1)[1]["session"]
        self.assertNotEqual(new, session)
        self.assertEqual(self.send(frame, 100.1)[0], 409)
        self.assertEqual(self.send(dict(pointer="close", session=session), 100.2)[0], 409)
        self.assertEqual(self.send(dict(pointer="close", session=new), 100.2)[0], 200)
        self.assertEqual(self.send(dict(frame, session=new), 100.2)[0], 409)
        latest = self.send(self.open, 100.3)[1]["session"]
        self.service.set_approved([], False)
        self.assertEqual(self.send(frame, 100.4)[0], 403)
        self.service.set_approved([self.dev["id"]], False)
        self.assertEqual(self.send(dict(frame, session=latest), 100.4)[0], 409)
        self.assertFalse(self.events)

    def test_freshness_order_rate_and_ranges(self):
        s = self.start()
        frame = dict(pointer="move", seq=1, deadline_ms=100450, session=s, dx=-128, dy=127)
        for changes in [dict(dx=True), dict(dx=128.1), dict(dy=-129), dict(dx=0, dy=0), dict(dx=None),
                        dict(modifiers=["CTRL"]), dict(actions=["mute"]), dict(seq=0), dict(deadline_ms=True)]:
            self.assertEqual(self.send(dict(frame, **changes))[0], 400, changes)
        # Validly formed, expired/future packets consume their sequence, unlike malformed packets.
        expired = dict(frame, deadline_ms=99450)
        self.assertEqual(self.send(expired), (409, {"error":"stale_pointer","clock":True}))
        self.assertEqual(self.send(frame), (409, {"error":"stale_pointer"}))
        future = dict(frame, seq=2, deadline_ms=101000)
        self.assertEqual(self.send(future), (409, {"error":"stale_pointer","clock":True}))
        self.assertEqual(self.send(future, 100.11), (409, {"error":"stale_pointer"}))  # now within 900 ms
        self.assertFalse(self.events)
        live = dict(frame, seq=3)
        self.assertEqual(self.send(live, 100.12)[0], 200)
        self.assertEqual(self.send(live, 100.13)[0], 409)
        scroll = dict(pointer="scroll", seq=4, deadline_ms=100450, session=s, steps=-3)
        self.assertEqual(self.send(scroll, 100.13)[0], 429)
        self.assertEqual(self.send(scroll, 100.14)[0], 409)
        for bad in [True, 4, 0, 1.5]:
            self.assertEqual(self.send(dict(scroll, steps=bad, seq=5), 100.15)[0], 400)
        self.assertEqual(self.send(dict(scroll, seq=5), 100.15)[0], 200)
        click = dict(pointer="click", session=s, deadline_ms=100450, seq=6, button="right")
        self.assertEqual(self.send(dict(click, button="x1"), 100.16)[0], 400)
        self.assertEqual(self.send(dict(click, held=True), 100.16)[0], 400)
        self.assertEqual(self.send(click, 100.16)[0], 200)
        self.assertEqual(self.send(dict(click, seq=7), 100.17)[0], 429)
        self.assertEqual(self.send(dict(click, seq=8, button="left"), 100.27)[0], 200)
        self.assertEqual(self.send(dict(click, pointer="press"), 100.28)[0], 400)
        self.assertEqual(self.events, [[(-128,127,0,1)],[(0,0,-360,2048)],[(0,0,0,8),(0,0,0,16)],[(0,0,0,2),(0,0,0,4)]])
        self.assertNotIn("pointer", self.service.actions())
        self.assertEqual(self.send(dict(id="test", actions=["pointer"]))[0], 400)

    def test_clock_is_current_approved_lease_only_and_effect_free(self):
        clock = dict(pointer="clock", session="0"*32)
        self.assertEqual(self.send(clock), (403, {"error":"control_not_approved"}))
        s = self.start()
        clock["session"] = s
        self.assertEqual(self.send(clock, device=self.other), (409, {"error":"pointer_session_changed"}))
        self.assertEqual(self.send(clock, device={"id":"unapproved"}), (403, {"error":"control_not_approved"}))
        for invalid in (
            dict(clock, session=None), dict(clock, session="abc"), dict(clock, seq=1),
            dict(clock, deadline_ms=100400), dict(clock, actions=["mute"]), dict(clock, dx=12, dy=-2),
            dict(clock, button="left"), dict(clock, steps=1), dict(clock, action="app_prev"),
        ):
            self.assertEqual(self.send(invalid), (400, {"error":"invalid_pointer"}))
        self.assertEqual(self.send(clock), (200, {"ok":True,"server_ms":100000}))
        self.assertEqual(self.send(clock, 100.5), (200, {"ok":True,"server_ms":100500}))
        self.assertFalse(self.events)
        # Clock requests neither consume input sequence nor refresh stale packet validity.
        frame = dict(pointer="move",session=s,seq=1,deadline_ms=100900,dx=1,dy=0)
        self.assertEqual(self.send(frame, 100.5), (200, {"ok":True}))
        self.assertEqual(self.send(clock, 100.6), (200, {"ok":True,"server_ms":100600}))
        self.assertEqual(self.send(frame, 100.6), (409, {"error":"stale_pointer"}))
        future = dict(frame, seq=2, deadline_ms=101800)
        self.assertEqual(self.send(future, 100.7), (409, {"error":"stale_pointer","clock":True}))
        self.assertEqual(self.send(clock, 101.0), (200, {"ok":True,"server_ms":101000}))
        self.assertEqual(self.send(future, 101.0), (409, {"error":"stale_pointer"}))
        self.assertEqual(self.events, [[(1,0,0,1)]])
        new_session = self.send(self.open, 101.1)[1]["session"]
        self.assertEqual(self.send(clock, 101.1), (409, {"error":"pointer_session_changed"}))
        new_clock = dict(clock,session=new_session)
        self.assertEqual(self.send(new_clock, 101.1), (200, {"ok":True,"server_ms":101100}))
        self.assertEqual(self.send(dict(pointer="close",session=new_session), 101.2)[0], 200)
        self.assertEqual(self.send(new_clock, 101.2), (409, {"error":"pointer_session_changed"}))
        fresh = self.send(self.open, 101.3)[1]["session"]
        self.service.set_approved([], False)
        self.assertEqual(self.send(dict(clock,session=fresh), 101.4), (403, {"error":"control_not_approved"}))
        self.service.set_approved([self.dev["id"]], False)
        self.assertEqual(self.send(dict(clock,session=fresh), 101.5), (409, {"error":"pointer_session_changed"}))
        self.assertEqual(self.events, [[(1,0,0,1)]])

    def test_new_gestures_schema_freshness_and_pacing(self):
        session = self.start()
        common = dict(session=session, seq=1, deadline_ms=100420)
        def send(op, at=100.0, **params):
            return self.send(dict(common, pointer=op, **params), at)

        for op, params in [
            ("scroll", dict(steps=0, horizontal=0)), ("scroll", dict(horizontal=4)),
            ("scroll", dict(steps=1, horizontal=-3.5)), ("scroll", dict(horizontal=True)),
            ("scroll", dict(steps=1, axis="x")), ("zoom", dict(steps=0)), ("zoom", dict(steps=-4)),
            ("zoom", dict(steps=True)), ("zoom", dict(steps=1, key="ctrl")),
            ("gesture", dict(action="CTRL+S")), ("gesture", dict(action=[])),
            ("gesture", dict(action="app_next", keys=[1])), ("gesture", dict(action="desktop")),
            ("click", dict(button="middle", down=True)), ("click", dict(button=["middle"])),
        ]:
            self.assertEqual(send(op, **params)[0], 400, (op, params))

        self.assertEqual(send("scroll", steps=2, horizontal=-1)[0], 200)
        self.assertEqual(self.events[-1], [(0,0,240,0x0800),(0,0,-120,0x1000)])
        self.assertEqual(send("scroll", 100.02, seq=2, horizontal=3)[0], 200)
        self.assertEqual(self.events[-1], [(0,0,360,0x1000)])
        self.assertEqual(send("zoom", 100.021, seq=3, steps=1)[0], 429)
        self.assertEqual(send("zoom", 100.04, seq=3, steps=1)[0], 409)  # consumed, no replay
        self.assertEqual(send("zoom", 100.04, seq=4, steps=-2)[0], 200)
        self.assertEqual(self.events[-1], [(0xA2,0),(0,0,-240,0x0800),(0xA2,2)])
        self.assertEqual(send("click", 100.04, seq=5, button="middle")[0], 200)
        self.assertEqual(self.events[-1], [(0,0,0,0x20),(0,0,0,0x40)])
        self.assertEqual(send("gesture", 100.05, seq=6, action="task_view")[0], 200)
        self.assertEqual(send("gesture", 100.06, seq=7, action="app_next")[0], 429)
        self.assertEqual(send("gesture", 100.31, seq=8, action="desktop_right")[0], 200)
        self.assertEqual(self.events[-1], [(0x5B,1),(0xA2,0),(0x27,1),(0x27,3),(0xA2,2),(0x5B,3)])
        self.assertEqual(send("zoom", 101.0, seq=9, steps=1)[0], 409)
        self.service.pointer_runner = Mock(side_effect=ModifierActive())
        self.assertEqual(send("zoom", 100.35, seq=10, steps=1), (409, {"error":"modifier_active"}))
        self.assertEqual(send("zoom", 100.37, seq=10, steps=1)[0], 409)
        self.service.set_approved([], False)
        self.assertEqual(send("gesture", 100.40, seq=11, action="app_prev")[0], 403)

    def test_keyboard_gesture_batches_and_held_modifier_guard(self):
        api = Mock()
        api.user32.GetAsyncKeyState.return_value = 0
        batches = []
        def receive(n, data, size):
            self.assertEqual(size, ctypes.sizeof(Input))
            batches.append([(data[i].keyboard.vk, data[i].keyboard.flags) if data[i].type == 1 else
                            (data[i].mouse.dx, data[i].mouse.dy, ctypes.c_int32(data[i].mouse.data).value, data[i].mouse.flags)
                            for i in range(n)])
            return n
        api.user32.SendInput.side_effect = receive
        with patch("ctypes.windll", api, create=True):
            cases = {
                "task_view": [(0x5B,1),(0x09,0),(0x09,2),(0x5B,3)],
                "show_desktop": [(0x5B,1),(0x44,0),(0x44,2),(0x5B,3)],
                "app_next": [(0xA4,0),(0x09,0),(0x09,2),(0xA4,2)],
                "app_prev": [(0xA4,0),(0xA0,0),(0x09,0),(0x09,2),(0xA0,2),(0xA4,2)],
                "desktop_left": [(0x5B,1),(0xA2,0),(0x25,1),(0x25,3),(0xA2,2),(0x5B,3)],
                "desktop_right": [(0x5B,1),(0xA2,0),(0x27,1),(0x27,3),(0xA2,2),(0x5B,3)],
            }
            for action, expected in cases.items():
                inject_mouse(pointer_events(dict(pointer="gesture", action=action)))
                self.assertEqual(batches[-1], expected)
            inject_mouse(pointer_events(dict(pointer="zoom", steps=-3)))
            self.assertEqual(batches[-1], [(0xA2,0),(0,0,-360,0x0800),(0xA2,2)])
            inject_mouse(pointer_events(dict(pointer="scroll", steps=-2, horizontal=3)))
            self.assertEqual(batches[-1], [(0,0,-240,0x0800),(0,0,360,0x1000)])
            inject_mouse(pointer_events(dict(pointer="click", button="middle")))
            self.assertEqual(batches[-1], [(0,0,0,0x20),(0,0,0,0x40)])
            count = len(batches)
            # Held Ctrl (either side), Alt, Win or target key must stay untouched.
            for held in (0x11, 0xA2, 0xA3, 0x12, 0x5C, 0x10, 0x09):
                api.user32.GetAsyncKeyState.side_effect = lambda k: -32768 if k == held else 0
                with self.assertRaises(ModifierActive):
                    inject_mouse(pointer_events(dict(pointer="gesture", action="app_next")))
            api.user32.GetAsyncKeyState.side_effect = lambda k: -32768 if k == 0xA3 else 0
            with self.assertRaises(ModifierActive):
                inject_mouse(pointer_events(dict(pointer="zoom", steps=1)))
            self.assertEqual(len(batches), count)
            api.user32.keybd_event.assert_not_called()

    def test_keyboard_partial_release_recovery(self):
        packets = (
            dict(pointer="zoom", steps=2),
            dict(pointer="gesture", action="task_view"),
            dict(pointer="gesture", action="show_desktop"),
            dict(pointer="gesture", action="app_next"),
            dict(pointer="gesture", action="app_prev"),
            dict(pointer="gesture", action="desktop_left"),
            dict(pointer="gesture", action="desktop_right"),
        )
        for packet in packets:
            events = pointer_events(packet)
            for prefix in range(len(events)):
                for recovery_count in (0,1,10):
                    api = Mock()
                    api.user32.GetAsyncKeyState.return_value = 0
                    pressed = set()
                    def receive(n, data, size):
                        first = api.user32.SendInput.call_count == 1
                        take = prefix if first else min(recovery_count,n)
                        for i in range(n):
                            item=data[i]
                            if not first:
                                self.assertEqual(item.type,1)
                                self.assertTrue(item.keyboard.flags & 2)  # no resend on recovery
                            if i >= take or item.type != 1:
                                continue
                            if item.keyboard.flags & 2:
                                pressed.discard(item.keyboard.vk)
                            else:
                                pressed.add(item.keyboard.vk)
                        return take
                    def fallback(key, scan, flags, extra):
                        self.assertTrue(flags & 2)
                        pressed.discard(key)
                    api.user32.SendInput.side_effect = receive
                    api.user32.keybd_event.side_effect = fallback
                    with patch("ctypes.windll", api, create=True):
                        with self.assertRaises(RuntimeError):
                            inject_mouse(events)
                    self.assertFalse(pressed, (packet, prefix, recovery_count))

    def test_win32_batch_abi_and_partial_click(self):
        self.assertEqual(ctypes.sizeof(Input), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        api, batches = Mock(), []
        def received(n, data, size):
            self.assertEqual(size, ctypes.sizeof(Input))
            batches.append([(data[i].type, data[i].mouse.dx, data[i].mouse.dy, data[i].mouse.data,
                             data[i].mouse.flags, data[i].mouse.extra) for i in range(n)])
            return n
        api.user32.SendInput.side_effect = received
        with patch("ctypes.windll", api, create=True):
            for body in [dict(pointer="move", dx=-12, dy=5), dict(pointer="scroll", steps=-1),
                         dict(pointer="click", button="right")]:
                inject_mouse(mouse_events(body))
            self.assertEqual(batches, [[(0,-12,5,0,1,0)],[(0,0,0,0xffffff88,2048,0)],
                                       [(0,0,0,0,8,0),(0,0,0,0,16,0)]])
            api.user32.SendInput.side_effect = [1,0]
            with self.assertRaises(RuntimeError):
                inject_mouse(mouse_events(dict(pointer="click", button="left")))
            n, buf, _ = api.user32.SendInput.call_args.args
            self.assertEqual((n, buf[0].mouse.flags), (1, 4))
            api.user32.mouse_event.assert_called_once_with(4,0,0,0,0)


class PointerHttp(unittest.TestCase):
    def test_live_http_control(self):
        # Exercise the real HTTP handler/paired-token store/metrics session; replace only
        # machine availability and the final OS calls in this test process. No product test mode.
        bridge = """import deskpanel.agent as a
class FakeOS(a.ControlService):
    def __init__(self, path):
        super().__init__(path, available=lambda:True, runner=lambda _:None, pointer_runner=lambda _:None)
a.ControlService=FakeOS
a.main(a.init_output(a.sys.argv))
"""
        cmd = [sys.executable, "-c", bridge, "--no-cpu-temp"]
        with SmokeDirectory(prefix="deskpanel-pointer-") as temp:
            d = Path(temp)
            primary, token = add_device(d, "PC test pair")
            ControlService(d).set_approved([primary["id"]], False)
            proc, base, pair = launch(cmd, d)
            try:
                endpoint = "/api/v1/control"
                other = json.loads(request(base, "/api/v1/pair", {"code":pair, "device_name":"unapproved"})[1])
                _, body = request(base, endpoint, token=token)
                self.assertEqual(json.loads(body)["pointer_v"], 1)
                self.assertEqual(json.loads(body)["pointer_gestures_v"], 1)
                self.assertEqual(json.loads(body)["pointer_clock_v"], 1)
                metrics = wait_metrics(base, token)
                op = dict(pointer="open", device=primary["id"], pc_session=metrics["session_id"])
                self.assertEqual(request(base, endpoint, op)[0], 401)
                self.assertEqual(request(base, endpoint, op, other["token"])[0], 403)
                self.assertEqual(request(base, endpoint, dict(op, pc_session="wrong"), token)[0], 409)
                def wire(payload, bearer=token):
                    # A real HTTP/1.1 client asks for keep-alive. The Agent must explicitly
                    # advertise/perform close on responses, even on error paths.
                    loc = urlsplit(base)
                    conn = http.client.HTTPConnection(loc.hostname,loc.port,timeout=3)
                    try:
                        headers={"Content-Type":"application/json","Connection":"keep-alive"}
                        if bearer:
                            headers["Authorization"]="Bearer "+bearer
                        conn.request("POST",endpoint,json.dumps(payload),headers=headers)
                        response=conn.getresponse()
                        self.assertEqual(response.getheader("Connection"),"close")
                        self.assertTrue(response.will_close)
                        body=json.loads(response.read())
                        self.assertIsNone(conn.sock)
                        return response.status,body
                    finally:
                        conn.close()

                status, opened = wire(op)
                self.assertEqual(status, 200)
                clock = dict(pointer="clock",session=opened["session"])
                self.assertEqual(wire(clock,None)[0],401)
                self.assertEqual(wire(clock,other["token"])[0],403)
                self.assertEqual(wire(dict(clock,actions=["mute"]))[0],400)
                status, calibrated=wire(clock)
                self.assertEqual(status,200)
                self.assertGreaterEqual(calibrated["server_ms"],opened["server_ms"])
                self.assertEqual(set(calibrated),{"ok","server_ms"})
                started=time.monotonic()
                frame=dict(pointer="move", session=opened["session"], seq=1, dx=-9, dy=2,
                           deadline_ms=calibrated["server_ms"]+750)
                self.assertEqual(wire(frame)[0], 200)
                self.assertEqual(wire(frame)[0], 409)
                stale=dict(frame,seq=2,deadline_ms=0)
                self.assertEqual(wire(stale), (409,{"error":"stale_pointer","clock":True}))
                self.assertEqual(wire(dict(stale,deadline_ms=frame["deadline_ms"])), (409,{"error":"stale_pointer"}))
                future=dict(frame,seq=3,deadline_ms=calibrated["server_ms"]+10000)
                self.assertEqual(wire(future), (409,{"error":"stale_pointer","clock":True}))
                self.assertEqual(wire(future), (409,{"error":"stale_pointer"}))
                # New actions use the same approval and session gates, never a new route.
                for seq, body in enumerate((
                    dict(pointer="scroll", horizontal=2),
                    dict(pointer="zoom", steps=-1),
                    dict(pointer="click", button="middle"),
                    dict(pointer="gesture", action="app_prev"),
                ), 4):
                    time.sleep(.025)
                    packet=dict(body, session=opened["session"], seq=seq,
                                deadline_ms=calibrated["server_ms"]+int((time.monotonic()-started)*1000)+450)
                    self.assertEqual(request(base, endpoint, packet, other["token"])[0], 403)
                    self.assertEqual(request(base, endpoint, packet, token)[0], 200)
                    self.assertEqual(request(base, endpoint, packet, token)[0], 409)
                self.assertEqual(request(base, endpoint, dict(id="media", actions=["mute"]), token)[0], 200)
                self.assertEqual(request(base, "/api/v1/pointer", frame, token)[0], 404)
                time.sleep(.06)
                status,new_lease=wire(op)
                self.assertEqual(status,200)
                self.assertEqual(wire(clock),(409,{"error":"pointer_session_changed"}))
                active_clock=dict(clock,session=new_lease["session"])
                self.assertEqual(wire(active_clock)[0],200)
                revoke_device(d, primary["id"])
                self.assertEqual(wire(active_clock)[0],401)
                self.assertEqual(request(base, endpoint, frame, token)[0], 401)
            finally:
                stop(proc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
