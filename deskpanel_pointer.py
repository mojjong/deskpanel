"""Bounded relative mouse and fixed gesture batches; no arbitrary keys or held input."""
import ctypes
import re
import secrets


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("data", ctypes.c_uint32),
                ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_uint16), ("scan", ctypes.c_uint16),
                ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t)]


class InputUnion(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(ctypes.Structure):
    # MOUSEINPUT is the largest member of the native INPUT union on both Windows ABIs.
    _anonymous_ = ("value",)
    _fields_ = [("type", ctypes.c_uint32), ("value", InputUnion)]


class ModifierActive(RuntimeError):
    pass


# All keyboard sequences are constructed here, not supplied by a client.
LCTRL, LALT, LSHIFT, LWIN = 0xA2, 0xA4, 0xA0, 0x5B
EXTENDED = {LWIN, 0x25, 0x27}
MODIFIERS = (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)
GESTURES = {
    "task_view": (LWIN, 0x09),
    "show_desktop": (LWIN, 0x44),
    "app_next": (LALT, 0x09),
    "app_prev": (LALT, LSHIFT, 0x09),
    "desktop_left": (LWIN, LCTRL, 0x25),
    "desktop_right": (LWIN, LCTRL, 0x27),
}
CLICK_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
DOWN_UP = dict(CLICK_FLAGS.values())


def number(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def fields_for(body):
    return set(body) - {"pointer", "session", "seq", "deadline_ms"}


def mouse_events(body):
    fields = fields_for(body)
    op = body.get("pointer")
    if op == "move" and fields == {"dx", "dy"}:
        x, y = body["dx"], body["dy"]
        if number(x, -128, 128) and number(y, -128, 128) and (x or y):
            return [(x, y, 0, 0x0001)]  # relative motion only
    if op == "scroll" and fields in ({"steps"}, {"horizontal"}, {"steps", "horizontal"}):
        y, x = body.get("steps", 0), body.get("horizontal", 0)
        if number(y, -3, 3) and number(x, -3, 3) and (x or y):
            # MOUSEEVENTF_WHEEL and MOUSEEVENTF_HWHEEL use different mouseData;
            # each axis must occupy its own INPUT entry even in a diagonal gesture.
            return ([(0, 0, 120 * y, 0x0800)] if y else []) + ([(0, 0, 120 * x, 0x1000)] if x else [])
    if op == "click" and fields == {"button"} and isinstance(body["button"], str) and body["button"] in CLICK_FLAGS:
        down, up = CLICK_FLAGS[body["button"]]
        return [(0, 0, 0, down), (0, 0, 0, up)]
    raise ValueError("invalid_pointer")


def key_event(key, release=False):
    # A distinct two-field tuple denotes a keyboard entry in an internal batch.
    return key, int(key in EXTENDED) | (2 if release else 0)


def pointer_events(body):
    fields = fields_for(body)
    op = body.get("pointer")
    if op == "zoom" and fields == {"steps"}:
        steps = body["steps"]
        if number(steps, -3, 3) and steps:
            return [key_event(LCTRL), (0, 0, 120 * steps, 0x0800), key_event(LCTRL, True)]
    if op == "gesture" and fields == {"action"} and isinstance(body["action"], str):
        keys = GESTURES.get(body["action"])
        if keys:
            return [key_event(key) for key in keys] + [key_event(key, True) for key in reversed(keys)]
    return mouse_events(body)


def native_input(event):
    if len(event) == 2:
        key, flags = event
        return Input(1, InputUnion(keyboard=KeyboardInput(key, 0, flags, 0, 0)))
    x, y, data, flags = event
    return Input(0, InputUnion(mouse=MouseInput(x, y, data, flags, 0, 0)))


def pending_releases(events):
    """Release-only cleanup of down events actually accepted by a partial SendInput."""
    pressed = {}
    for event in events:
        if len(event) == 2:
            key, flags = event
            if flags & 2:
                pressed.pop(("key", key), None)
            else:
                pressed["key", key] = key_event(key, True)
        else:
            x, y, data, flags = event
            if flags in DOWN_UP:
                pressed["mouse", DOWN_UP[flags]] = (0, 0, 0, DOWN_UP[flags])
            else:
                pressed.pop(("mouse", flags), None)
    return list(reversed(pressed.values()))


def inject_pointer(events):
    user32 = ctypes.windll.user32
    api = user32.SendInput
    api.argtypes = [ctypes.c_uint, ctypes.POINTER(Input), ctypes.c_int]
    api.restype = ctypes.c_uint
    keys = {event[0] for event in events if len(event) == 2}
    if keys:
        # Don't alter physically held modifiers/shortcut keys. SendInput inserts the
        # complete batch serially to avoid interleaving with other mouse/keyboard events.
        # Windows has no separately maintained synthetic modifier state.
        state = user32.GetAsyncKeyState
        state.argtypes = [ctypes.c_int]
        state.restype = ctypes.c_short
        if any(state(key) & 0x8000 for key in set(MODIFIERS) | keys):
            raise ModifierActive("modifier_active")

    def send(batch):
        native = (Input * len(batch))(*(native_input(event) for event in batch))
        return api(len(native), native, ctypes.sizeof(Input))

    n = send(events)
    if n != len(events):
        # Never repeat an ambiguous click, key or wheel action. Only recover the
        # remaining presses from the successfully inserted prefix.
        releases = pending_releases(events[:n])
        if releases:
            try:
                remaining = releases[send(releases):]
            except Exception:
                remaining = releases
            for release in remaining:
                # Continue releasing the other keys even if one fallback fails.
                try:
                    if len(release) == 2:
                        user32.keybd_event(release[0], 0, release[1], 0)
                    else:
                        user32.mouse_event(release[3], 0, 0, 0, 0)
                except Exception:
                    pass
        raise RuntimeError("input_not_delivered")


# Preserve the original internal/test entry point for simple mouse actions.
inject_mouse = inject_pointer


class PointerSessions:
    """Called under ControlService's approval lock; one volatile lease per approved device."""
    def __init__(self):
        self.sessions = {}
        self.last_open = {}
        self.last_motion = self.last_click = self.last_gesture = None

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
        if op not in ("move", "scroll", "click", "zoom", "gesture", "clock", "close"):
            return 400, {"error": "invalid_pointer"}
        session = body.get("session")
        if not isinstance(session, str) or not re.fullmatch("[0-9a-f]{32}", session):
            return 400, {"error": "invalid_pointer"}
        lease = self.sessions.get(device_id)
        if not lease or lease[0] != session:
            return 409, {"error": "pointer_session_changed"}
        if op in ("clock", "close"):
            if set(body) != {"pointer", "session"}:
                return 400, {"error": "invalid_pointer"}
            if op == "clock":
                # Calibration is an authorized, effect-free query for this lease.
                return 200, {"ok": True, "server_ms": now_ms}
            del self.sessions[device_id]
            return 200, {"ok": True}
        seq, deadline = body.get("seq"), body.get("deadline_ms")
        if not number(seq, 1, 2147483647) or not number(deadline, 0, 2**53 - 1):
            return 400, {"error": "invalid_pointer"}
        try:
            events = pointer_events(body)
        except ValueError:
            return 400, {"error": "invalid_pointer"}
        if seq <= lease[1]:
            return 409, {"error": "stale_pointer"}
        # Consume the sequence even if the clock check fails. A packet rejected
        # for being too far in the future must not become valid if replayed later.
        self.sessions[device_id] = (session, seq)
        if not now_ms <= deadline <= now_ms + 900:
            return 409, {"error": "stale_pointer", "clock": True}
        # Even a failed/rate-limited event cannot be replayed. Separate mouse and macro budgets.
        budget, interval = ("last_click", 90) if op == "click" else ("last_gesture", 250) if op == "gesture" else ("last_motion", 16)
        last = getattr(self, budget)
        if last is not None and now_ms - last < interval:
            return 429, {"error": "busy"}
        setattr(self, budget, now_ms)
        try:
            emit(events)
        except ModifierActive:
            return 409, {"error": "modifier_active"}
        except Exception:
            return 500, {"error": "input_not_delivered"}
        return 200, {"ok": True}
