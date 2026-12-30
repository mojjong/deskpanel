"""Only bounded relative mouse input; no arbitrary Win32 flags, keys, targets, or held buttons."""
import ctypes
import re
import secrets


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("data", ctypes.c_uint32),
                ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t)]


class Input(ctypes.Structure):
    # MOUSEINPUT is the largest member of the native INPUT union on both Windows ABIs.
    _fields_ = [("type", ctypes.c_uint32), ("mouse", MouseInput)]


def number(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def mouse_events(body):
    fields = set(body) - {"pointer", "session", "seq", "deadline_ms"}
    op = body.get("pointer")
    if op == "move" and fields == {"dx", "dy"}:
        x, y = body["dx"], body["dy"]
        if number(x, -128, 128) and number(y, -128, 128) and (x or y):
            return [(x, y, 0, 0x0001)]  # relative motion only
    if op == "scroll" and fields == {"steps"} and number(body["steps"], -3, 3) and body["steps"]:
        return [(0, 0, 120 * body["steps"], 0x0800)]
    if op == "click" and fields == {"button"} and body["button"] in ("left", "right"):
        down, up = (0x0002, 0x0004) if body["button"] == "left" else (0x0008, 0x0010)
        return [(0, 0, 0, down), (0, 0, 0, up)]
    raise ValueError("invalid_pointer")


def inject_mouse(events):
    api = ctypes.windll.user32.SendInput
    api.argtypes = [ctypes.c_uint, ctypes.POINTER(Input), ctypes.c_int]
    api.restype = ctypes.c_uint
    batch = (Input * len(events))(*(Input(0, MouseInput(x, y, d, f, 0, 0)) for x, y, d, f in events))
    n = api(len(batch), batch, ctypes.sizeof(Input))
    if n != len(batch):
        # Never repeat a click after an ambiguous result. If only its press was
        # inserted, make a release-only recovery attempt, never another press.
        if n == 1 and len(batch) == 2:
            if not api(1, ctypes.pointer(batch[1]), ctypes.sizeof(Input)):
                ctypes.windll.user32.mouse_event(events[1][3], 0, 0, 0, 0)
        raise RuntimeError("input_not_delivered")


class PointerSessions:
    """Called under ControlService's approval lock; one volatile lease per approved device."""
    def __init__(self):
        self.sessions = {}
        self.last_open = {}
        self.last_motion = self.last_click = None

    def clear(self):
        self.sessions.clear()
        self.last_open.clear()

    def run(self, device_id, body, pc_session, now_ms, emit):
        op = body.get("pointer")
        if op == "open":
            if set(body) != {"pointer", "device", "pc_session"}:
                return 400, {"error": "invalid_pointer"}
            if device_id != body["device"] or not pc_session or pc_session != body["pc_session"]:
                return 409, {"error": "connection_changed"}
            if now_ms - self.last_open.get(device_id, -1000) < 50:
                return 429, {"error": "busy"}
            self.last_open[device_id] = now_ms
            session = secrets.token_hex(16)
            self.sessions[device_id] = (session, 0)
            return 200, {"ok": True, "session": session, "server_ms": now_ms}
        if op not in ("move", "scroll", "click", "close"):
            return 400, {"error": "invalid_pointer"}
        session = body.get("session")
        if not isinstance(session, str) or not re.fullmatch("[0-9a-f]{32}", session):
            return 400, {"error": "invalid_pointer"}
        lease = self.sessions.get(device_id)
        if not lease or lease[0] != session:
            return 409, {"error": "pointer_session_changed"}
        if op == "close":
            if set(body) != {"pointer", "session"}:
                return 400, {"error": "invalid_pointer"}
            del self.sessions[device_id]
            return 200, {"ok": True}
        seq, deadline = body.get("seq"), body.get("deadline_ms")
        if not number(seq, 1, 2147483647) or not number(deadline, 0, 2**53 - 1):
            return 400, {"error": "invalid_pointer"}
        try:
            events = mouse_events(body)
        except ValueError:
            return 400, {"error": "invalid_pointer"}
        if seq <= lease[1] or not now_ms <= deadline <= now_ms + 900:
            return 409, {"error": "stale_pointer"}
        # Even a failed/rate-limited event cannot be replayed. Separate mouse and macro budgets.
        self.sessions[device_id] = (session, seq)
        last = self.last_click if op == "click" else self.last_motion
        if last is not None and now_ms - last < (90 if op == "click" else 16):
            return 429, {"error": "busy"}
        if op == "click":
            self.last_click = now_ms
        else:
            self.last_motion = now_ms
        try:
            emit(events)
        except Exception:
            return 500, {"error": "input_not_delivered"}
        return 200, {"ok": True}
