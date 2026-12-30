"""Inventory parsing and bounded, optional CIM collection."""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import deskpanel.monitoring.hardware as hw

sample = {
    "cpu": [{"Manufacturer": "AuthenticAMD", "Name": "AMD Ryzen 7 7800X3D", "SerialNumber": "private"}],
    "memory": [{"Manufacturer": " Samsung ", "PartNumber": "M323R2GA3BB0-CQK  "},
               {"Manufacturer": "Samsung", "PartNumber": "M323R2GA3BB0-CQK"},
               {"Manufacturer": "Unknown", "PartNumber": "Not Specified"}],
    "boards": {"Manufacturer": "ASUSTeK COMPUTER INC.", "Product": "TUF GAMING B650-PLUS"},
    "gpus": [{"AdapterCompatibility": "NVIDIA Corporation", "Name": "NVIDIA GeForce RTX 4070"}],
}
parsed = hw.parse_inventory(json.dumps(sample))
assert parsed["cpu"] == [{"manufacturer": "AMD", "model": "AMD Ryzen 7 7800X3D"}]
assert len(parsed["memory"]) == 2 and parsed["memory"][0] == parsed["memory"][1]
assert parsed["boards"] == [{"manufacturer": "ASUS", "model": "TUF GAMING B650-PLUS"}]
assert parsed["gpus"][0]["manufacturer"] == "NVIDIA"
assert "private" not in json.dumps(parsed)
assert hw.parse_inventory("invalid") == {}
assert hw.parse_inventory('{"memory":[{"Manufacturer":"unknown","PartNumber":"  "}]}') == {}
assert len(hw.parse_inventory(json.dumps({"memory":sample["memory"][:1]*40}))["memory"]) == 16
with patch.object(hw.sys, "platform", "win32"), patch.object(hw.shutil, "which", return_value="powershell"), patch.object(hw.subprocess, "run") as run:
    run.return_value = subprocess.CompletedProcess([], 0, json.dumps(sample).encode(), b"")
    assert hw.read_hardware() == parsed
    assert run.call_args.kwargs["timeout"] == 12
    assert run.call_args.kwargs["capture_output"]
    run.side_effect = subprocess.TimeoutExpired([], 12)
    assert hw.read_hardware() == {}
print("PASS CPU, RAM, mainboard, GPU inventory; repeated DIMMs, unknown fields, bounded collection and privacy")

# The PC dashboard shares the inventory, but not the editor's layout.
from deskpanel.studio.window import inventory_label, gpu_inventory
assert inventory_label(parsed["cpu"]) == "AMD Ryzen 7 7800X3D"
assert inventory_label(parsed["memory"]) == "Samsung M323R2GA3BB0-CQK ×2"
assert inventory_label(parsed["boards"]) == "ASUS TUF GAMING B650-PLUS"
assert inventory_label(gpu_inventory([{"vendor": "nvidia", "name": "GeForce RTX 4070"}], [])) == "NVIDIA GeForce RTX 4070"
assert inventory_label(None) == "미확인"
if sys.platform == "win32":
    import tkinter as tk
    from deskpanel.studio.window import build_dashboard
    root = tk.Tk()
    root.withdraw()
    try:
        calls = []
        def noop():
            pass
        image = tk.PhotoImage(width=16, height=16)
        update = build_dashboard(
            root, "beta-test", image, show_pair=noop, check_update=noop,
            toggle_auto=noop, toggle_startup=noop, setup_permission=noop,
            setup_driver=noop, remove_permission=noop, show_logs=noop,
            show_control=noop, quit_agent=lambda: calls.append("quit"),
            hide=lambda: calls.append("hide"), can_update=False, can_startup=False,
        )
        update({"cpu": {"usage_pct": 24, "temp_c": 49}, "memory": {"usage_pct": 46},
                "gpus": [{"vendor":"nvidia", "name":"NVIDIA GeForce RTX 4070",
                          "usage_pct":18,"temp_c":42}], "hardware":parsed},
               connection="127.0.0.1:8765", paired=1, auto=False,
               startup=False, sensor="ok", busy=False)
        root.update_idletasks()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        texts = [w.cget("text") for w in descendants(root) if isinstance(w,(tk.Label,tk.Button))]
        for expected in ("AMD Ryzen 7 7800X3D", "Samsung M323R2GA3BB0-CQK ×2",
                         "ASUS TUF GAMING B650-PLUS", "NVIDIA GeForce RTX 4070"):
            assert expected in texts, texts
        assert "창을 닫아도 트레이에서 계속 실행됩니다." not in texts
        assert "트레이로 숨기기" not in texts and "종료" not in texts
        assert not root.grid_slaves(row=2)
        root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        assert calls == ["hide"], calls
    finally:
        root.destroy()
    print("PASS Windows dashboard hardware details, removed footer and close-to-tray behavior")
