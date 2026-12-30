"""Studio controls and non-interactive preview of one device's hybrid widget strip."""
import tkinter as tk
from tkinter import ttk

from deskpanel.studio.dialog import (ACCENT, BG, EDGE, FONT, MUTED, PANEL, TEXT,
                              RoundedCombobox, center_dialog, popup)
from deskpanel.config.layout import HYBRID_WIDGETS, normalize_hybrid_panel


NAMES = {"clock": "시계 · 날씨", "monitor": "PC 상태", "touchpad": "터치패드"}


def choose_hybrid_panel(parent, initial):
    """Return settings only on Apply; closing never changes the active layout."""
    current = normalize_hybrid_panel(initial)
    order = current["order"][:]
    win = popup(parent)
    win.title("하이브리드 위젯 설정")
    win.transient(parent.winfo_toplevel())
    wrap = ttk.Frame(win.body, padding=(18, 12))
    wrap.pack(fill="both", expand=True)
    ttk.Label(wrap, text="이 기기의 모든 하이브리드 페이지에 적용됩니다.").pack(anchor="w")
    ttk.Label(wrap, text="위젯은 하나 이상 표시해야 해요. 위·아래 버튼으로 순서를 바꿀 수 있어요.").pack(anchor="w", pady=(1, 10))
    table = ttk.Frame(wrap)
    table.pack(fill="x")
    table.columnconfigure(0, weight=1)
    enabled = {w: tk.BooleanVar(win, value=w not in current["hidden"]) for w in order}
    rows = {}

    def rearrange():
        visible = sum(var.get() for var in enabled.values())
        for i, w in enumerate(order):
            check, up, down = rows[w]
            check.grid(row=i, column=0, sticky="w", pady=2)
            up.grid(row=i, column=1, padx=(8, 3))
            down.grid(row=i, column=2)
            on = enabled[w].get()
            locked = on and visible == 1
            state_text = "표시 (필수)" if locked else "표시" if on else "숨김"
            check.configure(text=f"{NAMES[w]}  ·  {state_text}")
            check.state(["disabled" if locked else "!disabled"])
            up.state(["disabled" if i == 0 else "!disabled"])
            down.state(["disabled" if i == len(order)-1 else "!disabled"])

    def move(w, delta):
        i = order.index(w)
        if 0 <= i+delta < len(order):
            order[i], order[i+delta] = order[i+delta], order[i]
            rearrange()
            rows[w][0].focus_set()

    for w in order:
        rows[w] = (ttk.Checkbutton(table, variable=enabled[w], command=rearrange),
                   ttk.Button(table, text="위로", command=lambda w=w: move(w, -1)),
                   ttk.Button(table, text="아래로", command=lambda w=w: move(w, 1)))
    rearrange()
    fields = ttk.Frame(wrap)
    fields.pack(fill="x", pady=12)
    side = tk.StringVar(win, value=current["side"])
    ttk.Label(fields, text="위젯 위치").grid(row=0, column=0, sticky="w", padx=(0, 14))
    sides = ttk.Frame(fields)
    sides.grid(row=0, column=1, sticky="w")
    for value, title in (("left", "왼쪽"), ("right", "오른쪽")):
        ttk.Radiobutton(sides, text=title, variable=side, value=value).pack(side="left", padx=(0, 8))
    width = tk.StringVar(win, value=str(current["width"]))
    ttk.Label(fields, text="위젯 너비 (%)").grid(row=1, column=0, sticky="w")
    RoundedCombobox(fields, textvariable=width, values=list(range(30, 61)), width=10,
                    state="readonly").grid(row=1, column=1, sticky="w", pady=4)
    speed = tk.StringVar(win, value=str(current["sensitivity"]))
    # Include a valid value from a backup even if it is between preset steps.
    speeds = sorted({current["sensitivity"], *(i/4 for i in range(2, 13))})
    ttk.Label(fields, text="터치패드 감도 (배)").grid(row=2, column=0, sticky="w")
    RoundedCombobox(fields, textvariable=speed, values=[str(v) for v in speeds], width=10,
                    state="readonly").grid(row=2, column=1, sticky="w")
    ttk.Label(wrap, text="PC 입력은 앱에서 연결 및 제어 허용 후에만 가능합니다.").pack(anchor="w")
    footer = ttk.Frame(wrap)
    footer.pack(fill="x", pady=(12, 0))
    result = None

    def accept():
        nonlocal result
        result = normalize_hybrid_panel({"order": order, "hidden": [w for w in order if not enabled[w].get()],
                                         "side": side.get(), "width": int(width.get()),
                                         "sensitivity": float(speed.get())})
        win.destroy()

    ttk.Button(footer, text="변경 적용", style="Accent.TButton", command=accept).pack(side="right")
    ttk.Button(footer, text="취소", command=win.destroy).pack(side="right", padx=5)
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    center_dialog(win, parent)
    win.grab_set()
    rows[order[0]][0].focus_set()
    parent.wait_window(win)
    return result


class HybridPreview:
    """Rearrange only the strip; keep deck cells, draft form and metric widgets alive."""
    def __init__(self, area, deck, label):
        self.area, self.deck = area, deck
        self.strip = tk.Frame(area, bg=PANEL)
        self.strip.columnconfigure(0, weight=1)
        self.widgets = {w: tk.Frame(self.strip, bg=PANEL) for w in HYBRID_WIDGETS}
        clock = self.widgets["clock"]
        label(clock,"12:34",27,ACCENT,PANEL).pack(padx=9,pady=(10,2))
        label(clock,"12월 27일 · 일요일",10,MUTED,PANEL).pack(padx=7,pady=(0,4))
        label(clock,"구름 조금   −8°C",11,TEXT,PANEL).pack(padx=7,pady=(0,5))
        self.widgets["monitor"].columnconfigure(0, weight=1)
        pad = self.widgets["touchpad"]
        pad.configure(bg=BG, highlightbackground=EDGE, highlightthickness=1)
        self.pad_label = tk.Label(pad, bg=BG, fg=TEXT, font=(FONT, 10), justify="center")
        self.pad_label.pack(expand=True)

    def apply(self, settings):
        cfg = normalize_hybrid_panel(settings)
        col = 0 if cfg["side"] == "left" else 1
        self.area.columnconfigure(col, weight=cfg["width"], uniform="screen")
        self.area.columnconfigure(1-col, weight=100-cfg["width"], uniform="screen")
        self.strip.grid(row=0, column=col, sticky="nsew", padx=(0, 5) if col==0 else (5, 0))
        self.deck.grid_configure(column=1-col)
        for idx, w in enumerate(cfg["order"]):
            item = self.widgets[w]
            visible = w not in cfg["hidden"]
            self.strip.rowconfigure(idx, weight={"clock":0, "monitor":3, "touchpad":2}[w] if visible else 0)
            if visible:
                item.grid(row=idx, column=0, sticky="nsew", padx=5, pady=(0, 5))
            else:
                item.grid_remove()
        self.pad_label.configure(text=f"터치패드\n{cfg['sensitivity']:g}배 · 미리보기")
