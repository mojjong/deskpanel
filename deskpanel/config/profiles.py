"""Local profile portability and one-time migration. Never imports pairing or device approvals."""
import copy
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from deskpanel.control.app_icon import digest
from deskpanel.control.service import KEYS, parse_shortcut
from deskpanel.config.layout import DEVICE_ID, image_data, normalize_layout
from deskpanel.control.programs import local_path, validate_arguments
from deskpanel.control.websites import website_fields
from deskpanel.control.local_targets import target_fields
from deskpanel.config.presets import process_name

FORMAT = "deskpanel-profile"
VERSION = 2
MAX_BACKUP = 4 * 1024 * 1024
CUSTOM_ID = re.compile(r"custom_[0-9a-f]{16}")
MARKER = "legacy-migration-v1.json"


def read_json(path):
    with Path(path).open("rb") as f:
        data = f.read(MAX_BACKUP + 1)
    if len(data) > MAX_BACKUP:
        raise ValueError("백업 파일은 4MB 이하만 지원합니다.")
    return json.loads(data.decode("utf-8-sig"))


def write_json(path, obj):
    path = Path(path)
    payload = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    if len(payload) > MAX_BACKUP:
        raise ValueError("백업 파일은 4MB 이하만 지원합니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(payload)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def referenced(layout):
    return {aid for page in layout["pages"] for button in page["buttons"] + page["hybrid"]
            if button and not button.get("empty") for aid in button["ids"]+([button["hold_id"]] if button.get("hold_id") else [])}


def path_syntax(value, suffix=None):
    if not isinstance(value, str) or not value or len(value) > 32767 or any(ord(c)<32 for c in value):
        raise ValueError("실행 경로 형식 오류")
    p = Path(value)
    if not p.is_absolute() or value.startswith(("\\\\", "//")) or (suffix and p.suffix.casefold()!=suffix):
        raise ValueError("로컬 실행 경로만 허용")
    return p


def clean_action(row, verify_target=True):
    """Allowlisted fields, canonical shortcuts and validated local executables; no execution."""
    if not isinstance(row, dict) or not CUSTOM_ID.fullmatch(str(row.get("id",""))):
        raise ValueError("사용자 동작 ID 형식 오류")
    label = row.get("label")
    if not isinstance(label,str) or not label.strip() or len(label)>35 or not label.isprintable():
        raise ValueError("동작 이름 형식 오류")
    icon = row.get("icon","◇")
    if not isinstance(icon,str) or len(icon)>4 or not icon.isprintable():
        icon = "◇"
    kind = row.get("kind")
    result = {"id":row["id"],"label":label,"icon":icon,"kind":kind}
    if kind=="keys":
        keys = row.get("keys")
        reverse = {v:k for k,v in KEYS.items()}
        if not isinstance(keys,list) or not 1<=len(keys)<=4 or any(type(k) is not int or k not in reverse for k in keys):
            raise ValueError("지원되지 않는 단축키")
        result["keys"] = parse_shortcut("+".join(reverse[k] for k in keys))
        if row.get("target_process"):result["target_process"]=process_name(row["target_process"])
    elif kind=="app":
        path = path_syntax(row.get("path"), ".exe")
        if verify_target:
            path = local_path(path,".exe")
        if path.name.casefold()=="shutdown.exe":
            raise ValueError("종료/재시작은 기본 동작을 사용하세요.")
        args = validate_arguments(path,row.get("arguments",""))
        result.update(path=str(path),arguments=args)
        cwd = row.get("cwd","")
        if cwd:
            cwd = path_syntax(cwd)
            result["cwd"] = str(local_path(cwd,directory=True) if verify_target else cwd)
    elif kind=="website":
        result.update(website_fields(row))
    elif kind in ("file","folder","app_close"):
        result.update(target_fields(kind,row.get("path"),verify_target))
    else:
        raise ValueError("지원되지 않는 사용자 동작")
    if kind in ("app","website","file","folder"):
        image = row.get("icon_data","")
        if isinstance(image,str) and image.startswith("data:image/png;base64,") and len(image)<=33000:
            try:
                result["icon_data"] = image_data(image)
                result["icon_digest"] = digest(image)
            except ValueError:
                pass  # An invalid cached icon is regenerated instead of trusted.
    return result


def signature(action):
    """Compare execution semantics, not cached icons or display labels."""
    if action["kind"]=="keys":
        return ("keys",tuple(action["keys"]),action.get("target_process",""))
    if action["kind"] in ("file","folder","app_close"):
        return (action["kind"],os.path.normcase(action["path"]))
    if action["kind"]=="website":
        return ("website",action["url"],action["browser"],action["open_mode"])
    return ("app",os.path.normcase(action["path"]),action.get("arguments",""),
            os.path.normcase(action.get("cwd","") or str(Path(action["path"]).parent)))


def make_backup(layout, actions):
    layout = normalize_layout(layout)
    ids = referenced(layout)
    records = []
    for row in actions:
        if isinstance(row,dict) and CUSTOM_ID.fullmatch(str(row.get("id",""))) and row["id"] in ids:
            try:
                records.append(clean_action(row,verify_target=False))
            except (ValueError,OSError,TypeError):
                continue
    return {"format":FORMAT,"version":VERSION,"layout":layout,"actions":records}


def unpack(obj):
    if not isinstance(obj,dict):
        raise ValueError("프로필 JSON 형식 오류")
    if "format" not in obj and "pages" in obj:
        return normalize_layout(obj), [], True
    if obj.get("format")!=FORMAT or type(obj.get("version")) is not int or obj["version"]!=VERSION:
        raise ValueError("지원되지 않는 프로필 백업 버전")
    rows=obj.get("actions")
    if not isinstance(rows,list) or len(rows)>50:
        raise ValueError("사용자 동작은 최대 50개")
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or not CUSTOM_ID.fullmatch(str(row.get("id",""))) or row["id"] in seen:
            raise ValueError("중복 또는 잘못된 동작 ID")
        seen.add(row["id"])
    return normalize_layout(obj.get("layout")),rows,False


@dataclass
class RestorePlan:
    layout: dict
    additions: list
    warnings: list


def new_id(used):
    while True:
        aid="custom_"+uuid.uuid4().hex[:16]
        if aid not in used:
            return aid


def plan_restore(obj, control):
    layout, rows, legacy = unpack(obj)
    with control.lock:
        existing = copy.deepcopy(control.actions())
    ids = referenced(layout)
    used = set(existing) | ids | {r["id"] for r in rows}
    mapping, additions, warnings = {}, [], []
    for row in rows:
        aid=row["id"]
        if aid not in ids:
            continue
        try:
            parsed=clean_action(row)
        except (ValueError,OSError,TypeError) as exc:
            warnings.append(f'{str(row.get("label",aid))[:35]}: {exc}')
            # Do not accidentally bind a missing imported action to an unrelated local ID.
            if aid in existing:
                mapping[aid]=new_id(used);used.add(mapping[aid])
            continue
        match=None
        for key,current in existing.items():
            if not CUSTOM_ID.fullmatch(key):
                continue
            try:
                local=clean_action(current)
                if signature(parsed)==signature(local) and (key==aid or parsed["label"]==local["label"]):
                    match=key;break
            except (ValueError,OSError,TypeError,KeyError):
                continue
        if match:
            mapping[aid]=match
            continue
        if aid in existing:
            mapping[aid]=new_id(used);used.add(mapping[aid])
            parsed["id"]=mapping[aid]
        additions.append(parsed)
        existing[parsed["id"]]=parsed
    if sum(bool(CUSTOM_ID.fullmatch(k)) for k in existing)>50:
        raise ValueError("등록된 사용자 동작이 50개를 초과합니다. 기존 동작을 정리한 후 복원하세요.")
    for page in layout["pages"]:
        for button in page["buttons"]+page["hybrid"]:
            if button and not button.get("empty"):
                button["ids"]=[mapping.get(aid,aid) for aid in button["ids"]]
                if button.get("hold_id"):button["hold_id"]=mapping.get(button["hold_id"],button["hold_id"])
    missing=referenced(layout)-set(existing)
    if missing:
        warnings.append(f"연결되지 않은 동작 {len(missing)}개: PC에서 동작을 다시 지정하세요.")
    if legacy and missing:
        warnings.append("이전 백업에는 프로그램 등록 정보가 없습니다. 이전 PC 설정 복구 여부를 확인하세요.")
    return RestorePlan(normalize_layout(layout),additions,warnings)


def commit_actions(control, additions):
    """Persist approved local additions atomically; existing device grants remain intact."""
    if not additions:
        return
    with control.lock:
        occupied=set(control.actions())
        if any(a["id"] in occupied for a in additions) or len(control.config["actions"])+len(additions)>50:
            raise ValueError("동작 등록 정보가 변경되었습니다. 다시 복원하세요.")
        before=control.config["actions"][:]
        control.config["actions"]=before+copy.deepcopy(additions)
        try:
            control.save()
        except Exception:
            control.config["actions"]=before
            raise


def migrate_legacy(data_dir, legacy_dir, control, logger=print):
    """Import only same-user local legacy definitions; recover old layouts as selectable backups."""
    data_dir,legacy_dir=Path(data_dir),Path(legacy_dir)
    if data_dir==legacy_dir or (data_dir/MARKER).exists() or not legacy_dir.is_dir():
        return None
    report={"added":0,"profiles":0,"skipped":0,"conflicts":0}
    legacy_actions=[]
    old_control=legacy_dir/"control.json"
    if old_control.is_file():
        source=read_json(old_control)
        if not isinstance(source,dict) or not isinstance(source.get("actions"),list) or len(source["actions"])>50:
            raise ValueError("이전 PC 동작 저장 파일 형식 오류")
        legacy_actions=source["actions"]
    with control.lock:
        current=copy.deepcopy(control.actions())
    additions=[]
    for row in legacy_actions:
        try:
            parsed=clean_action(row)
            aid=parsed["id"]
            if aid in current:
                try:
                    same=signature(parsed)==signature(clean_action(current[aid]))
                except (ValueError,OSError,TypeError,KeyError):
                    same=False
                if not same: report["conflicts"]+=1
                continue
            if len(control.config["actions"])+len(additions)>=50:
                report["skipped"]+=1;continue
            additions.append(parsed);current[aid]=parsed
        except (ValueError,OSError,TypeError):
            report["skipped"]+=1
    commit_actions(control,additions)
    report["added"]=len(additions)
    # Don't copy old devices.json/approved grants, overwrite new active layouts or start programs.
    folder=data_dir/"legacy-profiles"
    old_layouts=legacy_dir/"layouts"
    if old_layouts.is_dir():
        for p in sorted(old_layouts.glob("*.json")):
            if not DEVICE_ID.fullmatch(p.stem):
                continue
            target=folder/(p.stem+".json")
            if target.exists():
                continue
            try:
                row=read_json(p)
                layout=normalize_layout(row["layout"])
                backup=make_backup(layout,legacy_actions)
                write_json(target,backup);report["profiles"]+=1
            except (ValueError,OSError,TypeError,KeyError):
                report["skipped"]+=1
    old_settings=legacy_dir/"agent-settings.json"
    new_settings=data_dir/"agent-settings.json"
    if old_settings.is_file() and not new_settings.exists():
        try:
            prefs=read_json(old_settings)
            if isinstance(prefs,dict) and type(prefs.get("auto_update")) is bool:
                write_json(new_settings,{"auto_update":prefs["auto_update"]})
        except (ValueError,OSError,TypeError):
            report["skipped"]+=1
    write_json(data_dir/MARKER,report)
    logger(f"이전 PC 설정 이전: 동작 {report['added']}개 · 복구 프로필 {report['profiles']}개 · 누락/충돌 {report['skipped']+report['conflicts']}개")
    return report
