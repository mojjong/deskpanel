"""Stable asset base for a source checkout or a PyInstaller one-file bundle."""
from pathlib import Path
import sys

def asset_root():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
