"""Build browser icon data from the existing bundled catalog. No fetches."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deskpanel.studio.button_icons import CATALOG,MASKS,BUILTINS,RULES
path=ROOT/"studio_webview"/"assets"/"icons.js"
path.write_text("window.STUDIO_ICONS="+json.dumps({k:{"name":v[0],"group":v[1],"mask":MASKS[k],"aliases":" ".join(word for key,words in RULES if key==k for word in words)} for k,v in CATALOG.items()},
    ensure_ascii=False,separators=(",",":"))+";\nwindow.STUDIO_BUILTINS="+json.dumps(BUILTINS,separators=(",",":"))+";\n",
    encoding="utf-8")
