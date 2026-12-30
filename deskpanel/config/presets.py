"""Curated editable presets; no remote executable paths or unguarded app shortcuts."""
import json
import os
import re
import uuid
from pathlib import Path
from deskpanel.control.service import BASE, EXTRA, KEY_NAMES, parse_shortcut

# Each row is (display label, glyph, approved key combination or builtin action).
PRESETS={
 "media":("미디어",(),[(v[0],v[1],k) for k,v in BASE.items()]),
 "system":("시스템",(),[(v[0],v[1],k) for k,v in {**BASE,**EXTRA}.items()]),
 "desktops":("가상 데스크톱",(),[(EXTRA[k][0],EXTRA[k][1],k) for k in ("desktop_left","desktop_right","desktop_create","desktop_close","desktop_view")]),
 "excel":("Excel",("excel.exe",),[("저장","↓","CTRL+S"),("실행 취소","↶","CTRL+Z"),("다시 실행","↷","CTRL+Y"),("필터","▽","CTRL+SHIFT+L"),("셀 서식","▣","CTRL+1"),("찾기","⌕","CTRL+F"),("복사","▣","CTRL+C"),("붙여넣기","↓","CTRL+V"),("바꾸기","↻","CTRL+H")]),
 "word":("Word",("winword.exe",),[("저장","↓","CTRL+S"),("실행 취소","↶","CTRL+Z"),("굵게","B","CTRL+B"),("기울임","I","CTRL+I"),("밑줄","U","CTRL+U"),("찾기","⌕","CTRL+F"),("복사","▣","CTRL+C"),("붙여넣기","↓","CTRL+V"),("인쇄","▣","CTRL+P")]),
 "browser":("브라우저",("chrome.exe","msedge.exe","whale.exe","firefox.exe","brave.exe","vivaldi.exe"),[("새 탭","+","CTRL+T"),("탭 닫기","×","CTRL+W"),("닫은 탭 복원","↶","CTRL+SHIFT+T"),("새로고침","↻","CTRL+R"),("주소창","⌕","CTRL+L"),("찾기","⌕","CTRL+F"),("마지막 탭","→","CTRL+9"),("다운로드","↓","CTRL+J"),("기록","◷","CTRL+H")]),
 "idea":("IntelliJ IDEA",("idea64.exe","idea.exe"),[("실행","▶","SHIFT+F10"),("디버그","◆","SHIFT+F9"),("중지","■","CTRL+F2"),("코드 정렬","≡","CTRL+ALT+L"),("전체 검색","⌕","CTRL+SHIFT+F"),("커밋","✓","CTRL+K"),("터미널","▣","ALT+F12"),("저장","↓","CTRL+S"),("파일 찾기","⌕","CTRL+SHIFT+N")]),
 "vscode":("VS Code",("code.exe",),[("명령 팔레트","◆","CTRL+SHIFT+P"),("전체 검색","⌕","CTRL+SHIFT+F"),("저장","↓","CTRL+S"),("파일 열기","▣","CTRL+P"),("코드 정렬","≡","SHIFT+ALT+F"),("디버그 중지","■","SHIFT+F5"),("실행 취소","↶","CTRL+Z"),("다시 실행","↷","CTRL+Y"),("검색","⌕","CTRL+F")]),
}

def process_name(value):
    if not isinstance(value,str) or not re.fullmatch(r"[\w. -]{1,96}\.exe",value,re.IGNORECASE):raise ValueError("프로세스 이름(.exe)을 선택하세요.")
    return value.lower()

def create_preset(control,key,process=""):
    name,targets,rows=PRESETS[key]
    profile=process_name(process) if targets else ""
    if targets and profile not in targets:raise ValueError("이 프리셋의 프로그램을 선택하세요.")
    display=name if not targets or len(targets)==1 else name+" ("+profile.removesuffix(".exe")+")"
    return create_preset_page(control,display,profile,rows)

def create_preset_page(control,name,profile,rows):
    """Materialize only approved shortcut definitions, with foreground binding."""
    with control.lock:
        old=control.config["actions"][:];new=old[:];buttons=[]
        for label,icon,action in rows:
            if action in BASE or action in EXTRA:aid=action
            else:
                keys=parse_shortcut(action)
                found=next((a for a in new if a.get("kind")=="keys" and a.get("label")==label and a.get("keys")==keys and a.get("target_process","")==profile),None)
                if found:aid=found["id"]
                else:
                    aid="custom_"+uuid.uuid4().hex[:16]
                    new.append({"id":aid,"label":label,"icon":icon,"kind":"keys","keys":keys,"target_process":profile})
            buttons.append({"label":label,"icon":icon,"ids":[aid],"icon_mode":"auto"})
        if len(new)>50:raise ValueError("사용자 동작 50개 제한: 사용하지 않는 동작을 정리하세요.")
        if new!=old:
            control.config["actions"]=new
            try:control.save()
            except Exception:control.config["actions"]=old;raise
    return {"name":name,"profile":profile,"buttons":buttons+[{"empty":True} for _ in range(15-len(buttons))],"hybrid":buttons[:9]+[{"empty":True} for _ in range(max(0,9-len(buttons)))]}


MAX_USER_PRESETS = 30


class UserPresetStore:
    """Local program shortcut recipes and backward-compatible saved page snapshots."""

    def __init__(self, data_dir):
        self.path = Path(data_dir) / "user-presets.json"

    @staticmethod
    def clean_page(page):
        from deskpanel.config.layout import normalize_layout
        if not isinstance(page, dict):
            raise ValueError("프리셋 페이지 형식 오류")
        return normalize_layout({"pages": [page]})["pages"][0]

    @staticmethod
    def clean_name(name):
        if not isinstance(name, str):
            raise ValueError("프리셋 이름 형식 오류")
        name = name.strip()
        if not name or len(name) > 24 or not name.isprintable():
            raise ValueError("프리셋 이름은 1~24자로 입력하세요.")
        return name

    @classmethod
    def clean_program(cls, name, process, buttons):
        name=cls.clean_name(name)
        if not isinstance(process,str):
            raise ValueError("실행 파일 이름을 입력하세요.")
        process=process_name(process.strip())
        if not isinstance(buttons,list) or not 1<=len(buttons)<=15:
            raise ValueError("버튼은 1~15개까지 등록할 수 있습니다.")
        clean=[]
        for row in buttons:
            if not isinstance(row,dict):
                raise ValueError("버튼 형식 오류")
            label=row.get("label")
            shortcut=row.get("shortcut")
            if not isinstance(label,str) or not 1<=len(label.strip())<=35 or not label.strip().isprintable():
                raise ValueError("버튼 이름은 1~35자로 입력하세요.")
            if not isinstance(shortcut,str) or len(shortcut)>100:
                raise ValueError("단축키를 입력하세요.")
            keys=parse_shortcut(shortcut)
            clean.append({"label":label.strip(),"shortcut":"+".join(KEY_NAMES[k] for k in keys)})
        return {"name":name,"process":process,"buttons":clean}

    def list(self):
        from deskpanel.config.layout import MAX_LAYOUT_BYTES
        try:
            with self.path.open("rb") as f:
                raw = f.read(MAX_USER_PRESETS * MAX_LAYOUT_BYTES + 1)
        except FileNotFoundError:
            return {}
        if len(raw) > MAX_USER_PRESETS * MAX_LAYOUT_BYTES:
            raise ValueError("프리셋 저장 파일 크기 초과")
        rows = json.loads(raw.decode("utf-8"))
        if not isinstance(rows, dict) or len(rows) > MAX_USER_PRESETS:
            raise ValueError("프리셋 저장 파일 형식 오류")
        result = {}
        for key, row in rows.items():
            if not re.fullmatch(r"[0-9a-f]{32}", key) or not isinstance(row, dict):
                raise ValueError("프리셋 저장 파일 형식 오류")
            if "process" in row:
                result[key]=self.clean_program(row.get("name"),row.get("process"),row.get("buttons"))
                continue
            page = self.clean_page(row.get("page"))
            name = self.clean_name(row.get("name"))
            page["name"] = name
            result[key] = {"name": name, "page": page}
        return result

    def _write(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)

    def save(self, name, page, key=None):
        name = self.clean_name(name)
        page = self.clean_page(page)
        page["name"] = name
        return self._save_row({"name":name,"page":page},key)

    def save_program(self,name,process,buttons,key=None):
        return self._save_row(self.clean_program(name,process,buttons),key)

    def _save_row(self,row,key):
        name=row["name"]
        rows = self.list()
        if key is not None and key not in rows:
            raise ValueError("프리셋을 찾을 수 없습니다.")
        if any(k != key and r["name"].casefold() == name.casefold() for k, r in rows.items()):
            raise ValueError("같은 이름의 사용자 프리셋이 있습니다.")
        if key is None:
            if len(rows) >= MAX_USER_PRESETS:
                raise ValueError("사용자 프리셋은 최대 30개입니다.")
            key = uuid.uuid4().hex
        rows[key] = row
        self._write(rows)
        return key

    def delete(self, key):
        rows = self.list()
        if key not in rows:
            raise ValueError("프리셋을 찾을 수 없습니다.")
        del rows[key]
        self._write(rows)

    def create_page(self, key, control):
        row = self.list().get(key)
        if row is None:
            raise ValueError("프리셋을 찾을 수 없습니다.")
        if "process" in row:
            return create_preset_page(control,row["name"],row["process"],
                                      [(b["label"],"◇",b["shortcut"]) for b in row["buttons"]])
        page = row["page"]
        ids = {aid for button in page["buttons"] + page["hybrid"]
               if button and not button.get("empty")
               for aid in button["ids"] + ([button["hold_id"]] if button.get("hold_id") else [])}
        with control.lock:
            missing = ids - set(control.actions())
        if missing:
            raise ValueError(f"삭제된 동작 {len(missing)}개가 있습니다. 현재 페이지에서 동작을 다시 지정한 뒤 프리셋을 갱신하세요.")
        return page
