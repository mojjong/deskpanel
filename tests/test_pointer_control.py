"""Device authorization, stale packet handling, and fixed Win32 mouse input. Never moves a real mouse."""
import ctypes
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deskpanel_agent import add_device, revoke_device
from deskpanel_control import ControlService
from deskpanel_pointer import Input, inject_mouse, mouse_events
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
        with patch("deskpanel_control.time.monotonic", return_value=at):
            return self.service.run(device or self.dev, body, self.pc)

    def start(self):
        self.service.set_approved([self.dev["id"], self.other["id"]], False)
        code, r = self.send(self.open)
        self.assertEqual((code, r["server_ms"]), (200, 100000))
        return r["session"]

    def test_capability_context_and_revocation(self):
        self.assertNotIn("pointer_v", self.service.status(self.dev))
        self.assertEqual(self.send(self.open)[0], 403)
        session = self.start()
        self.assertEqual(self.service.status(self.dev)["pointer_v"], 1)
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
        self.assertEqual(self.send(frame, 101.0)[0], 409)
        self.assertEqual(self.send(dict(frame, deadline_ms=101000))[0], 409)
        self.assertEqual(self.send(frame)[0], 200)
        self.assertEqual(self.send(frame)[0], 409)
        scroll = dict(pointer="scroll", seq=2, deadline_ms=100450, session=s, steps=-3)
        self.assertEqual(self.send(scroll)[0], 429)
        self.assertEqual(self.send(scroll, 100.02)[0], 409)
        for bad in [True, 4, 0, 1.5]:
            self.assertEqual(self.send(dict(scroll, steps=bad, seq=3), 100.03)[0], 400)
        self.assertEqual(self.send(dict(scroll, seq=3), 100.03)[0], 200)
        click = dict(pointer="click", session=s, deadline_ms=100450, seq=4, button="right")
        self.assertEqual(self.send(dict(click, button="middle"), 100.04)[0], 400)
        self.assertEqual(self.send(dict(click, held=True), 100.04)[0], 400)
        self.assertEqual(self.send(click, 100.04)[0], 200)
        self.assertEqual(self.send(dict(click, seq=5), 100.05)[0], 429)
        self.assertEqual(self.send(dict(click, seq=6, button="left"), 100.15)[0], 200)
        self.assertEqual(self.send(dict(click, pointer="press"), 100.16)[0], 400)
        self.assertEqual(self.events, [[(-128,127,0,1)],[(0,0,-360,2048)],[(0,0,0,8),(0,0,0,16)],[(0,0,0,2),(0,0,0,4)]])
        self.assertNotIn("pointer", self.service.actions())
        self.assertEqual(self.send(dict(id="test", actions=["pointer"]))[0], 400)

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
        bridge = """import deskpanel_agent as a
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
                metrics = wait_metrics(base, token)
                op = dict(pointer="open", device=primary["id"], pc_session=metrics["session_id"])
                self.assertEqual(request(base, endpoint, op)[0], 401)
                self.assertEqual(request(base, endpoint, op, other["token"])[0], 403)
                self.assertEqual(request(base, endpoint, dict(op, pc_session="wrong"), token)[0], 409)
                status, out = request(base, endpoint, op, token)
                self.assertEqual(status, 200)
                opened = json.loads(out)
                frame = dict(pointer="move", session=opened["session"], seq=1, dx=-9, dy=2,
                             deadline_ms=opened["server_ms"]+750)
                self.assertEqual(request(base, endpoint, frame, token)[0], 200)
                self.assertEqual(request(base, endpoint, frame, token)[0], 409)
                self.assertEqual(request(base, endpoint, dict(id="media", actions=["mute"]), token)[0], 200)
                self.assertEqual(request(base, "/api/v1/pointer", frame, token)[0], 404)
                revoke_device(d, primary["id"])
                self.assertEqual(request(base, endpoint, frame, token)[0], 401)
            finally:
                stop(proc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
