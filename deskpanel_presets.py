"""Curated editable presets; no remote executable paths or unguarded app shortcuts."""
import re
import uuid
from deskpanel_control import BASE, EXTRA, parse_shortcut

# Each row is (display label, glyph, approved key combination or builtin action).
PRESETS={
 "media":("미디어",(),[(v[0],v[1],k) for k,v in BASE.items()]),
 "system":("시스템",(),[(v[0],v[1],k) for k,v in {**BASE,**EXTRA}.items()]),
 "excel":("Excel",("excel.exe",),[("저장","↓","CTRL+S"),("실행 취소","↶","CTRL+Z"),("다시 실행","↷","CTRL+Y"),("필터","▽","CTRL+SHIFT+L"),("셀 서식","▣","CTRL+1"),("찾기","⌕","CTRL+F"),("복사","▣","CTRL+C"),("붙여넣기","↓","CTRL+V"),("바꾸기","↻","CTRL+H")]),
 "word":("Word",("winword.exe",),[("저장","↓","CTRL+S"),("실행 취소","↶","CTRL+Z"),("굵게","B","CTRL+B"),("기울임","I","CTRL+I"),("밑줄","U","CTRL+U"),("찾기","⌕","CTRL+F"),("복사","▣","CTRL+C"),("붙여넣기","↓","CTRL+V"),("인쇄","▣","CTRL+P")]),
 "browser":("브라우저",("chrome.exe","msedge.exe","whale.exe","firefox.exe","brave.exe","vivaldi.exe"),[("새 탭","+","CTRL+T"),("탭 닫기","×","CTRL+W"),("닫은 탭 복원","↶","CTRL+SHIFT+T"),("새로고침","↻","CTRL+R"),("주소창","⌕","CTRL+L"),("찾기","⌕","CTRL+F"),("마지막 탭","→","CTRL+9"),("다운로드","↓","CTRL+J"),("기록","◷","CTRL+H")]),
 "idea":("IntelliJ IDEA",("idea64.exe","idea.exe"),[("실행","▶","SHIFT+F10"),("디버그","◆","SHIFT+F9"),("중지","■","CTRL+F2"),("코드 정렬","≡","CTRL+ALT+L"),("전체 검색","⌕","CTRL+SHIFT+F"),("커밋","✓","CTRL+K"),("터미널","▣","ALT+F12"),("저장","↓","CTRL+S"),("파일 찾기","⌕","CTRL+SHIFT+N")]),
 "vscode":("VS Code",("code.exe",),[("명령 팔레트","◆","CTRL+SHIFT+P"),("전체 검색","⌕","CTRL+SHIFT+F"),("저장","↓","CTRL+S"),("파일 열기","▣","CTRL+P"),("코드 정렬","≡","SHIFT+ALT+F"),("디버그 중지","■","SHIFT+F5"),("실행 취소","↶","CTRL+Z"),("다시 실행","↷","CTRL+Y"),("검색","⌕","CTRL+F")]),
}

def process_name(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-zA-Z0-9_. -]{1,96}\.exe",value):raise ValueError("프로세스 이름(.exe)을 선택하세요.")
    return value.lower()

def create_preset(control,key,process=""):
    name,targets,rows=PRESETS[key]
    profile=process_name(process) if targets else ""
    if targets and profile not in targets:raise ValueError("이 프리셋의 프로그램을 선택하세요.")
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
            buttons.append({"label":label,"icon":icon,"ids":[aid],"icon_mode":"glyph"})
        if len(new)>50:raise ValueError("사용자 동작 50개 제한: 사용하지 않는 동작을 정리하세요.")
        if new!=old:
            control.config["actions"]=new
            try:control.save()
            except Exception:control.config["actions"]=old;raise
    return {"name":name if not targets or len(targets)==1 else name+" ("+profile.removesuffix(".exe")+")","profile":profile,"buttons":buttons+[{"empty":True} for _ in range(15-len(buttons))],"hybrid":buttons[:9]}
