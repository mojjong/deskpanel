"use strict";
const $=id=>document.getElementById(id), modes=["pet","hybrid","control"], names=["dashboard","editor"];
const copy=v=>JSON.parse(JSON.stringify(v)), standalone=new URLSearchParams(location.search).has("standalone");
let devices=[],states=new Map(),serverRevisions=new Map(),layoutPending=new Set(),current="",mode="hybrid",page=0,slot=0,design=false,metricRows=[],metricNodes=[],widgetMetrics=[],renderedDevices="";
const defaultPanel={order:["clock","monitor","touchpad"],hidden:["touchpad"],width:38,side:"left",sensitivity:1};
const widgetNames={clock:"시계",monitor:"시스템 모니터",touchpad:"터치패드"};
const bridge=window.chrome&&window.chrome.webview;
function el(tag,text,klass){let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(klass)e.className=klass;return e}
function changed(e,value){const s=String(value);if(e.textContent!==s)e.textContent=s}
function val(e,value){value=String(value??"");if(e.value!==value)e.value=value}
function checked(e,yes){if(e.checked!==!!yes)e.checked=!!yes}
function notice(text){changed($("status"),text)}
function rememberRevision(device,revision){
 if(typeof device!=="string"||!Number.isInteger(revision)||revision<0)return;
 const prior=serverRevisions.get(device);
 if(prior===undefined||revision>=prior)serverRevisions.set(device,revision);
}
function updateSyncStatus(){
 const d=devices.find(row=>row.id===current),s=state(),node=$("sync-state");
 let text="기기 확인 중",tone="offline";
 if(current&&!d)text="기기 연결 해제됨";
 else if(d){
  const revision=serverRevisions.get(current)??s?.revision;
  const known=Number.isInteger(revision),ack=Number.isInteger(d.ack)&&d.ack>=0&&known&&d.ack===revision;
  const sync=known?(d.live?(ack?"동기화 완료":"앱 적용 대기"):(ack?"마지막 설정 적용됨":"연결 시 자동 적용")):"설정 확인 중";
  text=(d.live?"연결됨":"연결 대기")+" · "+sync;
  if(s&&known&&s.revision!==revision)text+=" · 서버 설정 변경";else if(s&&(s.dirty||s.saving))text+=" · 저장본 기준";
  tone=d.live?(ack?"":"waiting"):"offline";
 }
 changed(node,text);node.classList.toggle("waiting",tone==="waiting");node.classList.toggle("offline",tone==="offline");
 if(/^저장 완료 · /.test($("status").textContent)&&d&&!s?.dirty&&!s?.saving){
  const rev=serverRevisions.get(current)??s?.revision,applied=Number.isInteger(rev)&&Number.isInteger(d.ack)&&d.ack>=0&&d.ack===rev;
  notice("저장 완료 · "+(s&&s.revision!==rev?"저장본 변경 확인 필요":applied?(d.live?"기기 동기화 완료":"마지막 설정 적용됨"):"기기 동기화 대기"));
 }
}
function options(e,rows,selected){const key=JSON.stringify(rows);if(e.dataset.key!==key){e.dataset.key=key;e.replaceChildren(...rows.map(([v,t])=>new Option(t,v)));}val(e,selected)}
function navigate(name){if(!names.includes(name)||$("deck").dataset.page===name)return;
 cancelWidgetDrag();
 const old=$("deck").dataset.page;
 if($(old).contains(document.activeElement))$("nav-"+name).focus();
 $(old).inert=true;$(name).inert=false;
 $("nav-"+old).removeAttribute("aria-current");$("nav-"+name).setAttribute("aria-current","page");
 $("deck").dataset.page=name;
}
names.forEach(n=>$("nav-"+n).onclick=()=>navigate(n));
function send(msg){
 if(!standalone&&bridge)bridge.postMessage(msg);
 else if(standalone&&msg.type==="request")setTimeout(()=>receive({type:"layout",device:"dev-12345678",revision:0,layout:{pages:[{name:"기본",profile:"",buttons:[],hybrid:[]}]},actions:demoActions,defaults:demoActions.map(a=>({label:a.label,icon:a.icon,ids:[a.id],image:"",color:"",icon_mode:"auto"}))}),0);
 else if(standalone&&msg.type==="actions_refresh")setTimeout(()=>receive({type:"action_list",device:msg.device,actions:demoActions}),0);
 else if(standalone&&msg.type==="presets")setTimeout(()=>receive({type:"presets",device:msg.device,items:[{id:"media",kind:"builtin",name:"미디어",targets:[],count:6}]}),0);
 else if(standalone&&msg.type==="preset_add")setTimeout(()=>receive({type:"preset_page",device:msg.device,page:{name:"미디어",profile:"",buttons:[],hybrid:[]}}),0);
 else if(standalone&&["preset_save","preset_delete","backup","restore"].includes(msg.type))setTimeout(()=>receive({type:"notice",device:msg.device,message:"예시 모드 · 실제 파일 또는 프리셋 저장 없음"}),0);
 else if(standalone&&msg.type==="save")setTimeout(()=>receive({type:"saved",device:msg.device,revision:msg.revision+1,layout:msg.layout}),0);
}
function metricText(n){return typeof n==="number"&&Number.isFinite(n)?Math.round(n)+"%":"—"}
function updateMetrics(rows){
 metricRows=Array.isArray(rows)?rows:[];
 let key=JSON.stringify(metricRows.map(m=>m.name));
 const topologyChanged=$("metrics").dataset.key!==key;
 if(topologyChanged){$("metrics").dataset.key=key;metricNodes=[];
 $("metrics").replaceChildren(...metricRows.map(m=>{const card=el("article",undefined,"card");const name=el("small",m.name,"muted"),model=el("small",m.model||"","muted model"),usage=el("strong","—","metric"),bar=el("div",undefined,"bar"),fill=el("i"),temp=el("p","—","muted");bar.append(fill);card.append(name,model,usage,bar,temp);metricNodes.push([usage,fill,temp,model]);return card;}))}
 metricRows.forEach((m,i)=>{const [usage,fill,temp,model]=metricNodes[i];changed(model,m.model||"");changed(usage,metricText(m.usage));fill.style.width=(typeof m.usage==="number"?Math.max(0,Math.min(100,m.usage)):0)+"%";changed(temp,typeof m.temp==="number"?Math.round(m.temp)+"°C":"온도 —");});
 if(topologyChanged&&state())drawWidgets(mode==="pet"?{...defaultPanel,hidden:["touchpad"]}:state().layout.hybrid_panel||defaultPanel);
 widgetMetrics.forEach(([node,i])=>{const m=metricRows[i];changed(node,m?m.name+" "+metricText(m.usage)+(typeof m.temp==="number"?" · "+Math.round(m.temp)+"°C":""):"")});
}
function state(){return states.get(current)}
function profile(){return state()?.layout.pages[page]}
function keyName(){return mode==="hybrid"?"hybrid":"buttons"}
function valueAt(i){const s=state();if(!s||!profile())return {empty:true};const a=profile()[keyName()]||[];return copy(a[i]??s.defaults[i]??{empty:true})}
function setAt(i,v){const p=profile();if(!p)return;let a=p[keyName()]||(p[keyName()]=[]);while(a.length<=i)a.push(null);a[i]=copy(v);dirty();}
function dirty(){const s=state();if(s){s.dirty=true;notice("수정됨 · 저장 및 동기화 필요");$("save").disabled=s.saving||auxBusy||!!pendingImage||!devices.some(d=>d.id===current);updateSyncStatus();}}
function editorDraftOpen(){return !!document.querySelector("dialog[open]")||!!pendingImage||!!widgetDrag;}
function requestLayout(target){if(!target||layoutPending.has(target))return;layoutPending.add(target);send({type:"request",device:target});}
function chooseDevice(target){
 if(target===current&&state())return;
 current=target;page=0;slot=0;val($("device"),target);
 if(!target){updateEditor();return}
 if(!state())notice("기기 설정 읽는 중…");requestLayout(target);
 updateEditor();
}
function receive(msg){if(!msg||typeof msg!=="object")return;
 if(receiveAux(msg))return;
 if(msg.type==="snapshot"){
  updateMetrics(msg.metrics);changed($("board"),msg.board||"미확인");
  const settings=msg.settings||{};changed($("connection"),settings.connection||"—");changed($("paired"),"등록된 기기 "+(settings.paired??0)+"대");changed($("sensor"),settings.sensor||"측정 대기");checked($("update-auto"),settings.auto);checked($("startup"),settings.startup);$("update-auto").disabled=standalone||!settings.can_update;$("startup").disabled=standalone||!settings.can_startup;for(const b of document.querySelectorAll("[data-native]"))b.disabled=standalone||(["permission","driver","remove_permission"].includes(b.dataset.native)&&!settings.can_startup)||(b.dataset.native==="check_update"&&!settings.can_update);changed($("connection-state"),standalone?"● 예시 데이터":"● 서버 실행 중");
  devices=Array.isArray(msg.devices)?msg.devices:[];
  for(const id of serverRevisions.keys())if(!devices.some(d=>d.id===id))serverRevisions.delete(id);
  const watched=msg.layout_revision;if(watched)rememberRevision(watched.device,watched.revision);
  const rows=devices.map(d=>[d.id,(d.live?"연결됨":"연결 대기")+" · "+d.name]);
  options($("device"),rows.length?rows:[["","먼저 QR로 앱을 연결하세요"]],current||rows[0]?.[0]||"");
  if(!current&&rows.length)chooseDevice(rows[0][0]);
  if(current&&!devices.some(d=>d.id===current)){notice("현재 기기가 연결 목록에서 제거되었습니다. 초안은 유지합니다.");$("save").disabled=true}
  updateSyncStatus();const hint=msg.layout_revision,s=state();if(hint&&hint.device===current&&!auxBusy&&!editorDraftOpen()&&(!s||(!s.dirty&&!s.saving&&hint.revision!==s.revision)))requestLayout(current);
 }else if(msg.type==="layout"){
  rememberRevision(msg.device,msg.revision);updateSyncStatus();layoutPending.delete(msg.device);if(msg.device!==current&&current)requestLayout(current);const prev=states.get(msg.device);if(prev?.dirty||prev?.saving||auxBusy||editorDraftOpen())return;
  if(prev&&JSON.stringify(prev.layout)===JSON.stringify(msg.layout)){const changedActions=JSON.stringify(prev.actions)!==JSON.stringify(msg.actions);prev.revision=msg.revision;prev.actions=msg.actions;prev.defaults=msg.defaults;if(changedActions&&msg.device===current){drawPreview();loadForm();}updateSyncStatus();return;}
  states.set(msg.device,{revision:msg.revision,layout:msg.layout,actions:msg.actions,defaults:msg.defaults,dirty:false,saving:false});
  if(msg.device===current){page=Math.min(page,msg.layout.pages.length-1);resetActionRows();updateEditor();notice("저장 시 페어링된 앱으로 자동 동기화");}
 }else if(msg.type==="saved"){
  const s=states.get(msg.device);if(!s)return;
  rememberRevision(msg.device,msg.revision);s.revision=msg.revision;s.layout=msg.layout;s.dirty=s.saving=false;
  if(current===msg.device){resetActionRows();updateEditor();notice("저장 완료 · 기기 동기화 대기");updateSyncStatus();}
 }else if(msg.type==="error"){
  if(handleOperationError(msg))return;
  layoutPending.delete(msg.device);const s=states.get(msg.device),wasSaving=!!s?.saving;if(s)s.saving=false;
  if(!msg.device||msg.device===current){
   updateEditor();notice(msg.message);
   if(wasSaving)showMessage({title:msg.message?.includes("다른 기기")?"설정이 변경되었습니다":"저장 실패",description:"현재 초안은 유지됩니다.",text:msg.message||"설정을 확인해 주세요.",note:"자동 덮어쓰기는 하지 않습니다. 편집을 유지하거나 기기 새로고침에서 저장된 데이터를 다시 읽으세요.",tone:"warn",apply:"편집 계속"});
  }
 }}
if(bridge)bridge.addEventListener("message",e=>receive(e.data));
function icon(v){
 const a=state()?.actions.find(x=>x.id===v.ids?.[0]),image=v.image||(v.icon_mode==="auto"?a?.image:"");
 if(/^data:image\/(png|gif);base64,/.test(image||"")){const im=el("img");im.src=image;im.alt="";im.className="key-image";return im}
 const key=v.icon_mode==="library"?v.icon_key:v.icon_mode==="glyph"?"":a?.icon_key||builtinIcons[v.ids?.[0]];
 const m=maskIcon(key,v.icon_tint||"#92dec8",v.icon_scale||"normal");if(m)return m;
 return el("span",v.empty?"＋":v.icon||"◇","key-icon");
}
function drawKey(b,v,i){
 b.style.background=v.color||"";
 b.setAttribute("aria-label",v.empty?"빈 슬롯 "+(i+1):v.label||"버튼 "+(i+1));
 b.replaceChildren(icon(v),el("span",v.empty?"빈 슬롯":v.label||"동작"));
}
// Hybrid preview is an editor, never the live device touchpad. Only the
// visible widgets are sortable; hidden widgets keep their canonical positions.
let widgetDrag=null;
function visibleWidgets(panel){return panel.order.filter(k=>!panel.hidden.includes(k))}
function currentPanel(){return state()?.layout.hybrid_panel||defaultPanel}
function canMoveWidgets(){
 const s=state();
 return mode==="hybrid"&&$("deck").dataset.page==="editor"&&!!s&&!s.saving&&!auxBusy&&!pendingImage&&
  !document.querySelector("dialog[open]")&&visibleWidgets(currentPanel()).length>1;
}
function widgetOrderAfterMove(panel,source,target){
 const visible=visibleWidgets(panel),from=visible.indexOf(source),to=visible.indexOf(target);
 if(from<0||to<0||from===to)return null;
 visible.splice(to,0,...visible.splice(from,1));
 let i=0;
 return panel.order.map(k=>panel.hidden.includes(k)?k:visible[i++]);
}
function labelWidgets(panel){
 const w=$("widgets-preview"),visible=visibleWidgets(panel);
 for(const node of w.querySelectorAll("[data-widget]")){
  node.setAttribute("aria-label",widgetNames[node.dataset.widget]+" · "+(visible.indexOf(node.dataset.widget)+1)+"/"+visible.length+"번째 위치");
 }
}
function moveWidget(source,target){
 if(!canMoveWidgets())return false;
 const s=state(),panel=currentPanel(),order=widgetOrderAfterMove(panel,source,target);
 if(!order)return false;
 const w=$("widgets-preview"),nodes=new Map([...w.querySelectorAll("[data-widget]")].map(node=>[node.dataset.widget,node]));
 if(visibleWidgets(panel).some(k=>!nodes.has(k)))return false;
 // Commit only the device-wide panel order, not profile buttons or widget settings.
 s.layout.hybrid_panel={...copy(panel),order};
 const visible=visibleWidgets(s.layout.hybrid_panel);
 w.append(...visible.map(k=>nodes.get(k)));
 labelWidgets(s.layout.hybrid_panel);nodes.get(source).focus({preventScroll:true});
 dirty();notice(widgetNames[source]+" · "+(visible.indexOf(source)+1)+"/"+visible.length+"번째 · 저장 및 동기화 필요");
 return true;
}
function cancelWidgetDrag(){
 const g=widgetDrag;if(!g)return;
 widgetDrag=null;g.source.classList.remove("widget-dragging");g.target?.classList.remove("widget-drop-target");
 // Native WebView focus changes can end capture before the corresponding DOM event.
 try{if(g.source.hasPointerCapture(g.pointerId))g.source.releasePointerCapture(g.pointerId)}catch(_){}
}
function widgetTarget(e){
 const n=document.elementFromPoint(e.clientX,e.clientY)?.closest("#widgets-preview [data-widget]");
 return n&&!n.disabled?n:null;
}
function startWidgetDrag(e,node){
 if(widgetDrag||!e.isPrimary||e.button!==0||node.disabled||!canMoveWidgets())return;
 e.preventDefault();node.focus({preventScroll:true});
 // Capture is an optimization, not a prerequisite: document handlers own the gesture.
 try{node.setPointerCapture(e.pointerId)}catch(_){}
 widgetDrag={source:node,target:null,pointerId:e.pointerId,x:e.clientX,y:e.clientY,moved:false,
  device:current,context:state(),panel:JSON.stringify(currentPanel())};
}
function validWidgetDrag(g){
 return g&&g.device===current&&g.context===state()&&g.panel===JSON.stringify(currentPanel())&&g.source.isConnected&&canMoveWidgets();
}
function trackWidgetDrag(e){
 const g=widgetDrag;if(!g||g.pointerId!==e.pointerId)return;
 if(!validWidgetDrag(g)||(e.pointerType!=="touch"&&!(e.buttons&1))){cancelWidgetDrag();return}
 if(!g.moved&&Math.hypot(e.clientX-g.x,e.clientY-g.y)<6)return;
 if(!g.moved){g.moved=true;g.source.classList.add("widget-dragging");}
 const candidate=widgetTarget(e),target=candidate===g.source?null:candidate;
 if(target!==g.target){g.target?.classList.remove("widget-drop-target");g.target=target;target?.classList.add("widget-drop-target");}
}
function finishWidgetDrag(e){
 const g=widgetDrag;if(!g||g.pointerId!==e.pointerId)return;
 const target=e.button===0&&g.moved&&validWidgetDrag(g)?widgetTarget(e):null;
 cancelWidgetDrag();
 if(target)moveWidget(g.source.dataset.widget,target.dataset.widget);
}
// WebView2 can silently drop pointer capture. Central capture-phase handlers
// still observe movement/release over keys or elsewhere in the document, and
// a fresh pointerdown always clears any unreported outside-window release.
document.addEventListener("pointerdown",cancelWidgetDrag,true);
document.addEventListener("pointermove",trackWidgetDrag,true);
document.addEventListener("pointerup",finishWidgetDrag,true);
document.addEventListener("pointercancel",e=>{if(widgetDrag?.pointerId===e.pointerId)cancelWidgetDrag()},true);
document.addEventListener("pointerleave",e=>{
 if(widgetDrag?.pointerId===e.pointerId&&!widgetDrag.source.hasPointerCapture(e.pointerId))cancelWidgetDrag();
});
document.addEventListener("visibilitychange",()=>{if(document.hidden)cancelWidgetDrag()});
window.addEventListener("pagehide",cancelWidgetDrag);
window.addEventListener("blur",cancelWidgetDrag);
function bindWidget(node,k){
 node.dataset.widget=k;
 node.setAttribute("aria-describedby","widget-drag-help");
 node.setAttribute("aria-keyshortcuts","ArrowUp ArrowDown");
 node.onpointerdown=e=>startWidgetDrag(e,node);
 node.onlostpointercapture=e=>{if(widgetDrag?.pointerId===e.pointerId)cancelWidgetDrag()};
 node.onkeydown=e=>{
  if(e.key==="Escape"&&widgetDrag){e.preventDefault();cancelWidgetDrag();return}
  if(!["ArrowUp","ArrowDown"].includes(e.key)||e.altKey||e.shiftKey||e.ctrlKey||e.metaKey||widgetDrag||!canMoveWidgets())return;
  e.preventDefault();
  const visible=visibleWidgets(currentPanel()),to=visible.indexOf(k)+(e.key==="ArrowUp"?-1:1);
  if(to>=0&&to<visible.length)moveWidget(k,visible[to]);
 };
}
function drawWidgets(panel){
 cancelWidgetDrag();
 const w=$("widgets-preview");w.replaceChildren();widgetMetrics=[];
 const sort=mode==="hybrid",visible=visibleWidgets(panel),help=$("widget-drag-help");
 help.hidden=!sort;
 if(sort)changed(help,visible.length>1?"위젯 드래그로 순서 변경 · 위/아래 방향키로 이동":"위젯을 두 개 이상 표시하면 순서를 변경할 수 있습니다.");
 if(mode==="control"){w.hidden=true;return}
 w.hidden=false;
 w.style.width=mode==="pet"?"100%":panel.width+"%";
 w.style.order=panel.side==="right"?"2":"0";
 for(const k of visible){
 const div=el(sort?"button":"div",undefined,"widget "+k+(sort?" widget-sort":""));
 if(sort){div.type="button";div.disabled=auxBusy||!state()||state().saving||visible.length<2;bindWidget(div,k)}
 const line=text=>el(sort?"span":"p",text,sort?"widget-line":undefined);
 if(k==="clock")div.append(el("strong","12:34"),line("시계"));
 else if(k==="monitor"){metricRows.forEach((m,i)=>{const row=line(m.name+" "+metricText(m.usage)+(typeof m.temp==="number"?" · "+Math.round(m.temp)+"°C":""));widgetMetrics.push([row,i]);div.append(row)})}
 else div.append(el("span","터치패드"),el("small","미리보기 · 입력 전송 없음"));
 w.append(div);
 }
 if(sort)labelWidgets(panel);
}
function drawPreview(){
 const s=state(), grid=$("key-grid"),panel=s?.layout.hybrid_panel||defaultPanel;
 changed($("preview-title"),"DESKPANEL · "+({pet:"펫",hybrid:"하이브리드",control:"컨트롤"}[mode]));
 $("widgets").hidden=mode!=="hybrid";$("widgets").disabled=auxBusy||!s||s.saving;
 grid.hidden=mode==="pet";grid.classList.toggle("control",mode==="control");
 if(mode==="pet"){drawWidgets({...defaultPanel,hidden:["touchpad"]});return}
 drawWidgets(panel);grid.replaceChildren(...Array.from({length:mode==="hybrid"?9:15},(_,i)=>{
 const b=el("button");b.dataset.slot=i;b.setAttribute("aria-pressed",String(i===slot));drawKey(b,valueAt(i),i);
 b.disabled=auxBusy||!s||s.saving;b.draggable=!b.disabled;b.ondragstart=e=>{e.dataTransfer.setData("text/plain","slot:"+i);e.dataTransfer.effectAllowed="move";};b.ondragover=e=>{e.preventDefault();e.dataTransfer.dropEffect="move"};b.ondrop=e=>{e.preventDefault();const v=e.dataTransfer.getData("text/plain");if(/^slot:\d+$/.test(v))swapSlot(Number(v.slice(5)),i);};b.onclick=()=>{slot=i;for(const key of grid.children)key.setAttribute("aria-pressed",String(Number(key.dataset.slot)===slot));loadForm();};return b;
 }))}
function swapSlot(a,b){const limit=mode==="hybrid"?9:15;if(auxBusy||!state()||state().saving||mode==="pet"||!Number.isInteger(a)||a<0||a>=limit||b<0||b>=limit||a===b)return;const x=valueAt(a),y=valueAt(b);setAt(a,y);setAt(b,x);slot=b;drawPreview();loadForm();}

function updateSlot(){
 if(mode==="pet")return;const b=$("key-grid").children[slot],v=valueAt(slot);
 if(b)drawKey(b,v,slot);
 $("sample").replaceChildren(icon(v),el("span",v.label||"빈 슬롯"));$("sample").style.background=v.color||"";changed($("icon-description"),v.image?"사용자 지정 이미지":v.icon_mode==="library"?catalog[v.icon_key]?.name||"라이브러리":v.icon_mode==="glyph"?"문자 아이콘":"자동 아이콘");
}
let actionContext="",actionCount=1;
function renderActionRows(v,disabled){
 const context=JSON.stringify([current,page,mode,slot]);
 const stored=Math.max(1,(v.ids||[]).length);
 if(context!==actionContext){actionContext=context;actionCount=stored;}
 actionCount=Math.max(stored,Math.min(5,actionCount));
 for(let i=0;i<5;i++)$("action-row"+i).hidden=i>=actionCount;
 $("add-action").disabled=disabled||auxBusy||actionCount>=5;
 changed($("action-count"),actionCount+" / 5");
}
function resetActionRows(){actionContext="";actionCount=1;}
function loadForm(){
 const s=state(),v=valueAt(slot),disabled=!s||s.saving||mode==="pet";$("inspector").hidden=mode==="pet";
 for(const input of $("inspector").querySelectorAll("input,select,button"))input.disabled=disabled||auxBusy;
 val($("draft"),v.label||"");val($("glyph"),v.icon||"◇");val($("color"),v.color||"#20373d");

 const rows=[["","사용 안 함"],...(s?.actions||[]).map(a=>[a.id,a.label])];
 for(const id of [...(v.ids||[]),...(v.hold_id?[v.hold_id]:[])])if(!rows.some(a=>a[0]===id))rows.push([id,"미등록 동작 · "+id]);
 for(let i=0;i<5;i++)options($("action"+i),rows,v.ids?.[i]||"");
 renderActionRows(v,disabled);
 $("register-action").disabled=disabled||auxBusy||pendingImage||standalone||!devices.some(d=>d.id===current)||(v.ids||[]).length>=5||(v.ids||[]).some(id=>id.startsWith("power_"));
 options($("hold"),[["","자동 닫기"],["-","사용 안 함"],...rows.slice(1)],v.hold_disabled?"-":v.hold_id||"");updateSlot();
}
function updateEditor(){
 const s=state(),p=profile();
 options($("profile"),s?s.layout.pages.map((p,i)=>[i,(i+1)+". "+p.name+(i===(s.layout.default_page||0)?" (기본)":"")]):[],page);
 checked($("auto-profile"),s?.layout.auto_profile!==false);
 for(const id of ["profile","auto-profile","profile-add","profile-default","profile-delete","profile-edit"])$(id).disabled=auxBusy||!s||s.saving;
 $("save").disabled=auxBusy||!!pendingImage||!s||s.saving||!s.dirty||!devices.some(d=>d.id===current); for(const id of ["backup","restore","presets"])$(id).disabled=auxBusy||!s||s.saving;
 drawPreview();loadForm();updateSyncStatus();
}
$("device").onchange=e=>chooseDevice(e.target.value);
$("profile").onchange=e=>{page=Number(e.target.value);slot=0;updateEditor();};
$("auto-profile").onchange=e=>{if(state()){state().layout.auto_profile=e.target.checked;dirty()}};
$("reload").onclick=()=>{
 if(!current||auxBusy||state()?.saving||pendingImage)return;
 const target=current,s=state(),run=()=>{if(current!==target||state()!==s)return;states.delete(target);chooseDevice(target)};
 if(s?.dirty)showMessage({title:"저장되지 않은 편집",description:"현재 변경사항을 버리기 전에 확인하세요.",text:"현재 초안을 버리고 저장된 설정을 다시 읽을까요?",detail:"수정한 버튼과 프로필 배치가 아직 저장되지 않았습니다.",targetName:profile()?.name,targetInfo:"저장된 설정 다시 읽기",note:"편집을 유지하려면 취소하세요. 저장된 PC 및 기기 데이터는 그대로 남습니다.",tone:"danger",cancel:"편집 유지",apply:"변경사항 버리기",onApply:run});
 else run();
};
for(const m of modes)$("mode-"+m).onclick=()=>{mode=m;slot=0;modes.forEach(n=>$("mode-"+n).setAttribute("aria-pressed",String(m===n)));drawPreview();loadForm()};
$("draft").oninput=e=>{const v=valueAt(slot);if(!v.empty){v.label=e.target.value;setAt(slot,v);updateSlot()}};
$("glyph").oninput=e=>{const v=valueAt(slot);if(!v.empty){v.icon=e.target.value.slice(0,4);v.icon_mode="glyph";v.image="";delete v.icon_key;setAt(slot,v);updateSlot()}};
$("color").oninput=e=>{const v=valueAt(slot);if(!v.empty){v.color=e.target.value;setAt(slot,v);updateSlot()}};
$("clear-color").onclick=()=>{const v=valueAt(slot);if(!v.empty){v.color="";setAt(slot,v);loadForm()}};
function changeActions(){
 const s=state();if(!s)return;
 const old=valueAt(slot), ids=Array.from({length:5},(_,i)=>$("action"+i).value).filter(Boolean),hold=$("hold").value;
 if(!ids.length){setAt(slot,{empty:true});loadForm();return}
 if(ids.length>1&&ids.some(i=>i.startsWith("power_"))){notice("전원 동작은 단독으로 등록하세요.");loadForm();return}
 const a=s.actions.find(a=>a.id===ids[0])||{};
 const v={...(old.empty?{}:old),ids,label:$("draft").value||a.label||"동작",icon:old.icon||a.icon||"◇",image:old.image||"",color:old.color||"",icon_mode:old.icon_mode||"auto"};
 delete v.hold_id;delete v.hold_disabled;if(hold==="-")v.hold_disabled=true;else if(hold&&!hold.startsWith("power_")&&!ids.some(i=>i.startsWith("power_")))v.hold_id=hold;
 setAt(slot,v);loadForm();
}
for(let i=0;i<5;i++)$("action"+i).onchange=changeActions;
$("add-action").onclick=()=>{
 if(!state()||state().saving||auxBusy||mode==="pet"||actionCount>=5)return;
 actionCount++;renderActionRows(valueAt(slot),false);
 $("action"+(actionCount-1)).focus();
};
for(const b of document.querySelectorAll("[data-remove-action]"))b.onclick=()=>{
 if(!state()||state().saving||auxBusy)return;
 const i=Number(b.dataset.removeAction);
 if(i<=0||i>=actionCount)return;
 if(!$("action"+i).value){actionCount--;renderActionRows(valueAt(slot),false);return;}
 // Only an explicit minus click removes that row from the draft.
 for(let j=i;j<4;j++)val($("action"+j),$("action"+(j+1)).value);
 val($("action4"),"");actionCount--;
 changeActions();
};
$("hold").onchange=changeActions;
$("empty").onclick=()=>{setAt(slot,{empty:true});resetActionRows();loadForm()};$("reset").onclick=()=>{setAt(slot,state().defaults[slot]||{empty:true});resetActionRows();loadForm()};
for(const n of ["action","design"])$("tab-"+n).onclick=()=>{design=n==="design";$("action-pane").hidden=design;$("design-pane").hidden=!design;$("tab-action").setAttribute("aria-pressed",String(!design));$("tab-design").setAttribute("aria-pressed",String(design));};
// Dialog callbacks are scoped to the exact local object/page and never run on cancel.
function editorTarget(includeSlot=false){
 const s=state(),p=profile();return s&&p?{device:current,state:s,profile:p,page,mode,slot,revision:s.revision,value:includeSlot?JSON.stringify(valueAt(slot)):null}:null;
}
function sameTarget(t,requireSlot=false,requireRemote=false){
 return !!t&&current===t.device&&state()===t.state&&profile()===t.profile&&page===t.page&&t.state.revision===t.revision&&!t.state.saving&&devices.some(d=>d.id===t.device)&&
 (!requireSlot||(mode===t.mode&&slot===t.slot&&JSON.stringify(valueAt(slot))===t.value))&&
 (!requireRemote||(serverRevisions.get(t.device)??t.revision)===t.revision);
}
let messageApply=null;
function showMessage(o){
 const d=$("message-dialog");if(d.open)return false;
 messageApply=typeof o.onApply==="function"?o.onApply:null;
 for(const [id,key] of [["message-title","title"],["message-description","description"],["message-text","text"],["message-detail","detail"],["message-target-name","targetName"],["message-target-info","targetInfo"],["message-note","note"],["message-badge","badge"]])changed($(id),o[key]||"");
 $("message-target").hidden=!o.targetName;$("message-note").hidden=!o.note;$("message-badge").hidden=!o.badge;
 const tone=o.tone==="danger"?"danger":o.tone==="warn"?"warn":"";
 $("message-symbol").className="popup-message-symbol"+(tone?" "+tone:"");changed($("message-symbol"),tone==="danger"?"!":tone==="warn"?"!":"✓");
 $("message-note").classList.toggle("warn",!!tone);$("message-badge").classList.toggle("warning",!!tone);
 $("message-cancel").hidden=!messageApply;changed($("message-cancel"),o.cancel||"취소");
 $("message-apply").className=tone==="danger"&&messageApply?"popup-danger":"accent";changed($("message-apply"),o.apply||"확인");
 d.showModal();(messageApply?$("message-cancel"):$("message-apply")).focus();return true;
}
$("message-cancel").onclick=()=>$("message-dialog").close();
$("message-apply").onclick=()=>{const fn=messageApply;messageApply=null;$("message-dialog").close();if(fn)fn()};
$("message-dialog").onclose=()=>{if(!$("message-dialog").open)messageApply=null};
for(const dialog of document.querySelectorAll("dialog.studio-modal"))dialog.querySelector("form").onsubmit=e=>e.preventDefault();
let profileForm=null;
function openProfile(create){
 const t=editorTarget();if(!t||auxBusy||pendingImage)return;
 if(create&&t.state.layout.pages.length>=12){showMessage({title:"페이지 최대 12개",text:"기존 페이지를 정리한 뒤 새 페이지를 추가하세요.",tone:"warn"});return}
 profileForm={target:t,create};const p=t.profile;
 changed($("profile-dialog-title"),create?"새 프로필 만들기":"프로필 설정");
 changed($("profile-dialog-description"),create?"현재 기기에 새 빈 페이지를 추가합니다.":"선택한 페이지 이름과 자동 전환 대상 앱을 설정하세요.");
 changed($("profile-dialog-badge"),create?(t.state.layout.pages.length+1)+" / 12":"편집 중");
 changed($("profile-summary-heading"),create?"새 프로필":"현재 프로필");
 changed($("profile-summary-name"),create?"새 빈 페이지":p.name);
 changed($("profile-summary-app"),create?"기존 프로필과 버튼은 유지됩니다.":p.profile||"연동 앱 없음");
 $("profile-summary-default").hidden=create||t.page!==(t.state.layout.default_page||0);
 val($("profile-name"),create?"새 페이지":p.name);val($("profile-app"),create?"":p.profile);
 changed($("profile-error"),"");changed($("profile-apply"),create?"페이지 추가":"적용");
 $("profile-dialog").showModal();$("profile-name").focus();
}
$("profile-add").onclick=()=>openProfile(true);
$("profile-edit").onclick=()=>openProfile(false);
$("profile-cancel").onclick=()=>$("profile-dialog").close();
$("profile-dialog").onclose=()=>{if(!$("profile-dialog").open)profileForm=null};
$("profile-apply").onclick=()=>{
 const f=profileForm;if(!f||!sameTarget(f.target)||auxBusy){changed($("profile-error"),"선택한 기기 또는 프로필이 바뀌었습니다. 다시 열어 주세요.");return}
 const s=state(),name=$("profile-name").value.trim()||(f.create?"새 페이지":"기본"),app=$("profile-app").value.trim().toLowerCase();
 if(f.create&&s.layout.pages.length>=12){changed($("profile-error"),"페이지 최대 12개");return}
 if(f.create){s.layout.pages.push({name,profile:app,buttons:[],hybrid:[]});page=s.layout.pages.length-1;slot=0;dirty();updateEditor()}
 else if(name!==profile().name||app!==profile().profile){profile().name=name;profile().profile=app;dirty();updateEditor()}
 $("profile-dialog").close();
};
$("profile-default").onclick=()=>{
 const t=editorTarget();if(!t||auxBusy||pendingImage)return;
 const s=t.state;if((s.layout.default_page||0)===page){notice("이미 기본 프로필입니다.");return}
 showMessage({title:"기본 프로필 지정",description:"앱의 시작 프로필을 변경합니다.",text:"기본 프로필을 변경할까요?",detail:"현재 기본: "+s.layout.pages[s.layout.default_page||0].name,targetName:t.profile.name,targetInfo:t.profile.profile||"앱 연동 없음",note:"자동 전환 설정과 다른 페이지 내용은 유지됩니다.",apply:"기본 지정",onApply:()=>{if(sameTarget(t)){s.layout.default_page=t.page;dirty();updateEditor()}}});
};
$("profile-delete").onclick=()=>{
 const t=editorTarget();if(!t||auxBusy||pendingImage||t.state.layout.pages.length<=1)return;
 showMessage({title:"프로필 삭제",description:"삭제할 대상을 확인하세요.",text:"현재 프로필을 삭제할까요?",detail:"이 페이지의 버튼 배치가 제거됩니다.",targetName:t.profile.name,targetInfo:t.profile.profile||"앱 연동 없음",note:"다른 프로필과 등록된 전체 사용자 동작은 삭제되지 않습니다.",tone:"danger",apply:"삭제",onApply:()=>{
  if(!sameTarget(t))return;const s=t.state;if(s.layout.pages.length<=1)return;
  const d=s.layout.default_page||0;s.layout.pages.splice(page,1);s.layout.default_page=d===page?0:d>page?d-1:d;page=Math.max(0,page-1);slot=0;dirty();updateEditor();
 }});
};
let panelDraft=null,panelDraftState=null,panelDraftDevice="";
const widgetChoiceDetails={clock:["clock","현재 시간 · 날짜","◷"],monitor:["monitor","CPU · GPU · RAM","▦"],touchpad:["mouse","PC 마우스 제어","▧"]};
function validWidgetWidth(v){return Number.isInteger(v)&&v>=30&&v<=60}
function validWidgetSensitivity(v){return Number.isFinite(v)&&v>=.5&&v<=3}
function widgetSettingsAvailable(){return !!panelDraft&&state()===panelDraftState&&current===panelDraftDevice&&mode==="hybrid"&&!auxBusy&&!state().saving}
function updateWidgetMini(){
 const p=panelDraft;if(!p)return;
 const shown=visibleWidgets(p),mini=$("widget-mini-preview"),panel=$("widget-mini-panel");
 const key=shown.join(",");
 if(panel.dataset.widgets!==key){panel.dataset.widgets=key;panel.replaceChildren(...shown.map(k=>{
  const box=el("div",undefined,"widget-mini-item "+k);
  const symbol=maskIcon(widgetChoiceDetails[k][0],"#92dec8","small")||el("span",widgetChoiceDetails[k][2],"widget-choice-fallback");
  symbol.setAttribute("aria-hidden","true");box.append(symbol,el("span",k==="monitor"?"모니터":widgetNames[k]));return box;
 }))}
 mini.dataset.side=p.side;
 mini.style.gridTemplateColumns=p.side==="left"?p.width+"fr "+(100-p.width)+"fr":(100-p.width)+"fr "+p.width+"fr";
 mini.setAttribute("aria-label","위젯 "+(p.side==="left"?"왼쪽":"오른쪽")+" "+p.width+"%, "+shown.map(k=>widgetNames[k]).join(", "));
 changed($("widget-mini-ratio"),"위젯 "+p.width+"% · 버튼 "+(100-p.width)+"%");
 changed($("widget-visible-count"),shown.length+" / 3 표시");
 $("widget-sensitivity-section").hidden=p.hidden.includes("touchpad");
}
function orderWidgets(){
 const p=panelDraft;
 $("widget-order").replaceChildren(...p.order.map(k=>{
  const row=el("label",undefined,"widget-choice"),box=el("input");box.type="checkbox";box.id="widget-show-"+k;box.checked=!p.hidden.includes(k);
  box.setAttribute("aria-label",widgetNames[k]);box.setAttribute("aria-describedby","widget-detail-"+k);
  const symbol=maskIcon(widgetChoiceDetails[k][0],"#92dec8","small")||el("span",widgetChoiceDetails[k][2],"widget-choice-fallback");symbol.setAttribute("aria-hidden","true");
  const details=el("span",undefined,"widget-choice-text"),caption=el("small",widgetChoiceDetails[k][1],"muted");caption.id="widget-detail-"+k;details.append(el("strong",widgetNames[k]),caption);
  const sync=()=>{row.classList.toggle("selected",box.checked)};
  sync();row.append(symbol,details,box);
  box.onchange=()=>{
   if(box.checked)p.hidden=p.hidden.filter(v=>v!==k);
   else if(p.hidden.length<2)p.hidden.push(k);
   else{box.checked=true;changed($("widget-error"),"한 개 이상 표시해야 합니다.");return}
   changed($("widget-error"),"");sync();updateWidgetMini();
  };return row;
 }));
}
function openWidgetSettings(){
 const s=state();if(!s||s.saving||auxBusy||pendingImage||mode!=="hybrid")return;
 panelDraft=copy(s.layout.hybrid_panel||defaultPanel);panelDraftState=s;panelDraftDevice=current;
 orderWidgets();
 for(const radio of $("widget-side").querySelectorAll("input"))checked(radio,radio.value===panelDraft.side);
 val($("widget-width"),panelDraft.width);val($("widget-width-range"),panelDraft.width);
 val($("widget-sensitivity"),panelDraft.sensitivity);val($("widget-sensitivity-range"),panelDraft.sensitivity);
 changed($("widget-error"),"");updateWidgetMini();$("widget-dialog").showModal();
}
$("widgets").onclick=openWidgetSettings;
for(const radio of $("widget-side").querySelectorAll("input"))radio.onchange=()=>{if(widgetSettingsAvailable()&&radio.checked){panelDraft.side=radio.value;updateWidgetMini();}};
function bindWidgetRange(numberId,rangeId,field,validator){
 const number=$(numberId),range=$(rangeId);
 number.oninput=()=>{if(!widgetSettingsAvailable())return;const n=Number(number.value);if(!validator(n))return;panelDraft[field]=n;val(range,n);changed($("widget-error"),"");updateWidgetMini();};
 range.oninput=()=>{if(!widgetSettingsAvailable())return;const n=Number(range.value);if(!validator(n))return;panelDraft[field]=n;val(number,n);changed($("widget-error"),"");updateWidgetMini();};
}
bindWidgetRange("widget-width","widget-width-range","width",validWidgetWidth);
bindWidgetRange("widget-sensitivity","widget-sensitivity-range","sensitivity",validWidgetSensitivity);
$("widget-dialog").querySelector("form").onsubmit=e=>e.preventDefault();
$("widget-cancel").onclick=()=>$("widget-dialog").close();
$("widget-dialog").onclose=()=>{if(!$("widget-dialog").open){panelDraft=null;panelDraftState=null;panelDraftDevice="";}};
$("widget-apply").onclick=()=>{
 if(!widgetSettingsAvailable())return;
 const width=Number($("widget-width").value),sensitivity=panelDraft.hidden.includes("touchpad")?panelDraft.sensitivity:Number($("widget-sensitivity").value);
 if(!validWidgetWidth(width)||!validWidgetSensitivity(sensitivity)){changed($("widget-error"),"너비 30~60%, 감도 0.5~3배");return}
 const s=state(),before=s.layout.hybrid_panel||defaultPanel,
  layout={...panelDraft,order:panelDraft.order.slice(),hidden:defaultPanel.order.filter(k=>panelDraft.hidden.includes(k)),width,sensitivity};
 if(JSON.stringify(before)!==JSON.stringify(layout)){s.layout.hybrid_panel=layout;dirty();drawPreview();}
 $("widget-dialog").close();
};
$("save").onclick=()=>{const s=state();if(!s||s.saving||auxBusy||pendingImage||!s.dirty||!devices.some(d=>d.id===current))return;s.saving=true;send({type:"save",device:current,revision:s.revision,layout:s.layout});updateEditor();notice("저장 중…")};
const catalog=window.STUDIO_ICONS||{}, builtinIcons=window.STUDIO_BUILTINS||{};
function maskIcon(key,tint="#92dec8",scale="normal"){
 const item=catalog[key];if(!item)return null;
 const e=el("span",undefined,"library-icon");
 const mask="url(data:image/png;base64,"+item.mask+")";
 e.style.maskImage=mask;e.style.webkitMaskImage=mask;
 e.style.backgroundColor=/^#[0-9a-fA-F]{6}$/.test(tint)?tint:"#92dec8";
 const size=scale==="large"?38:scale==="small"?24:30;e.style.width=size+"px";e.style.height=size+"px";return e;
}
let iconChoice="",iconTarget=null,presetItems=[],presetForm=null,presetSelection="",auxBusy=false,nativeBusy=false,pendingAux=null,pendingImage=null,imageDraft=null,pendingRegistration=null,registerTarget=null;
function setAux(busy){
 auxBusy=busy;
 if(busy)cancelWidgetDrag();
 if(busy){for(const c of $("editor").querySelectorAll("button,input,select,textarea"))c.disabled=true;}
 else{
  $("device").disabled=false;$("reload").disabled=false;
  for(const m of modes)$("mode-"+m).disabled=false;
  updateEditor();
 }
 for(const dialog of [$("preset-dialog"),$("preset-form-dialog")]){
  for(const c of dialog.querySelectorAll("button,input,select,textarea"))c.disabled=busy;
 }
 if(!busy)presetDetails();
}
for(const id of ["preset-dialog","preset-form-dialog"])$(id).addEventListener("cancel",e=>{if(auxBusy)e.preventDefault()});
function auxiliaryReady(){
 if(layoutPending.has(current)){notice("기기 설정을 확인 중입니다. 잠시 후 다시 시도하세요.");return false}
 return !auxBusy&&!pendingImage&&!!state()&&!state().saving&&devices.some(d=>d.id===current);
}
function requestAux(type,data={}){
 const s=state();if(!auxiliaryReady())return false;
 pendingAux={type,device:current,state:s,form:presetForm,target:editorTarget()};setAux(true);send({type,device:current,...data});return true;
}
function validTint(){return /^#[0-9a-fA-F]{6}$/.test($("icon-tint-hex").value)}
function refreshIconPreview(){
 const tint=$("icon-tint").value,scale=$("icon-scale").value,preview=$("icon-preview-sample"),item=catalog[iconChoice];
 const v=iconTarget&&sameTarget(iconTarget,true)?valueAt(slot):{empty:true};
 preview.style.background=v.color||"";preview.replaceChildren(item?maskIcon(iconChoice,tint,scale):icon(v),el("span",v.label||"버튼"));
 changed($("icon-preview-name"),item?item.name:"선택 없음");changed($("icon-selected-count"),item?"1개 선택":"선택 없음");
 $("icon-apply").disabled=!item||!validTint()||!sameTarget(iconTarget,true);
 for(const button of $("icon-swatches").children)button.setAttribute("aria-pressed",String(button.dataset.color.toLowerCase()===tint.toLowerCase()));
}
function renderGallery(){
 const query=$("icon-search").value.trim().toLowerCase().replaceAll("-"," "),group=$("icon-group").value;
 const rows=Object.entries(catalog).filter(([k,a])=>(!group||a.group===group)&&query.split(/\s+/).every(w=>(k.replaceAll("-"," ")+" "+a.name+" "+a.group+" "+(a.aliases||"")).toLowerCase().includes(w)));
 $("icon-empty").hidden=rows.length>0;
 $("icon-items").replaceChildren(...rows.map(([k,a])=>{
  const b=el("button");b.type="button";b.dataset.icon=k;b.setAttribute("aria-pressed",String(k===iconChoice));b.append(maskIcon(k,$("icon-tint").value,$("icon-scale").value),el("span",a.name));
  b.onclick=()=>{iconChoice=k;for(const item of $("icon-items").children)item.setAttribute("aria-pressed",String(item.dataset.icon===k));refreshIconPreview()};return b;
 }));
 refreshIconPreview();
}
for(const color of ["#92dec8","#eaf6f4","#8ab9de","#d4a1c2","#e7bf83"]){
 const b=el("button"),swatch=el("span");b.type="button";b.dataset.color=color;b.setAttribute("aria-label","색상 "+color);swatch.style.background=color;b.append(swatch);
 b.onclick=()=>{val($("icon-tint"),color);val($("icon-tint-hex"),color.toUpperCase());changed($("icon-error"),"");renderGallery()};$("icon-swatches").append(b);
}
$("gallery").onclick=()=>{
 const t=editorTarget(true),v=valueAt(slot);if(!t||v.empty||auxBusy||pendingImage){notice("실행 동작을 먼저 선택하세요.");return}
 iconTarget=t;iconChoice=v.icon_key||state().actions.find(a=>a.id===v.ids?.[0])?.icon_key||builtinIcons[v.ids?.[0]]||"";
 val($("icon-tint"),v.icon_tint||"#92dec8");val($("icon-tint-hex"),$("icon-tint").value.toUpperCase());val($("icon-scale"),v.icon_scale||"normal");val($("icon-search"),"");
 changed($("icon-error"),"");options($("icon-group"),[["","전체"],...Array.from(new Set(Object.values(catalog).map(a=>a.group))).map(g=>[g,g])],"");
 renderGallery();$("icon-dialog").showModal();$("icon-search").focus();
};
for(const id of ["icon-search","icon-group","icon-scale"])$(id).addEventListener("input",renderGallery);
$("icon-tint").addEventListener("input",()=>{val($("icon-tint-hex"),$("icon-tint").value.toUpperCase());changed($("icon-error"),"");renderGallery()});
$("icon-tint-hex").addEventListener("input",()=>{
 if(validTint()){val($("icon-tint"),$("icon-tint-hex").value);changed($("icon-error"),"");renderGallery()}
 else{changed($("icon-error"),"#RRGGBB 형식으로 입력하세요.");refreshIconPreview()}
});
$("icon-cancel").onclick=()=>$("icon-dialog").close();
$("icon-dialog").onclose=()=>{if(!$("icon-dialog").open)iconTarget=null};
$("icon-apply").onclick=()=>{
 if(!sameTarget(iconTarget,true)||!catalog[iconChoice]||!validTint()){changed($("icon-error"),"선택한 버튼 또는 색상을 확인하세요.");return}
 const v=valueAt(slot);if(v.empty)return;v.icon_mode="library";v.icon_key=iconChoice;v.icon_tint=$("icon-tint").value;v.icon_scale=$("icon-scale").value;v.image="";setAt(slot,v);loadForm();$("icon-dialog").close();
};
$("icon-auto").onclick=()=>{
 if(!sameTarget(iconTarget,true)){changed($("icon-error"),"선택한 버튼이 변경되었습니다.");return}
 const v=valueAt(slot);if(!v.empty){v.icon_mode="auto";v.image="";delete v.icon_key;delete v.icon_tint;delete v.icon_scale;setAt(slot,v);loadForm()}$("icon-dialog").close();
};
function imagePreview(image=""){
 const v=imageDraft&&sameTarget(imageDraft.target,true)?valueAt(slot):{empty:true};
 if(image){v.image=image;v.icon_mode="auto"}
 const view=$("image-preview");view.style.background=v.color||"";view.replaceChildren(icon(v),el("span",v.label||"버튼"));
}
function imageStatus(text,error=""){
 changed($("image-state"),text);changed($("image-error"),error);
 $("image-browse").disabled=!!pendingImage;$("image-upload").disabled=!!pendingImage;
 $("image-apply").disabled=!!pendingImage||!imageDraft?.image||!sameTarget(imageDraft.target,true);
}
$("image-picker").onclick=()=>{
 const t=editorTarget(true);if(!t||valueAt(slot).empty){notice("실행 동작을 먼저 선택하세요.");return}if(!auxiliaryReady())return;
 imageDraft={target:t,image:"",name:""};val($("image-upload"),"");changed($("image-filename"),"");imagePreview();imageStatus("파일 미선택");$("image-dialog").showModal();$("image-browse").focus();
};
$("image-browse").onclick=()=>{if(imageDraft&&!pendingImage)$("image-upload").click()};
$("image-cancel").onclick=()=>$("image-dialog").close();
$("image-dialog").onclose=()=>{if(!$("image-dialog").open){imageDraft=null;val($("image-upload"),"");if(pendingImage)updateEditor()}};
function finishImageValidation(p,image,error=""){
 if(pendingImage!==p)return;
 pendingImage=null;$("image-upload").disabled=false;
 if(imageDraft!==p.draft||!$("image-dialog").open||!sameTarget(p.draft.target,true)){
  notice("선택이 변경되어 이미지 적용을 취소했습니다.");updateEditor();
  if($("image-dialog").open){changed($("image-error"),"선택한 버튼이 변경되었습니다. 다시 열어 주세요.");changed($("image-state"),"적용 취소");$("image-browse").disabled=true;$("image-apply").disabled=true}
  return;
 }
 if(error){p.draft.image="";imagePreview();imageStatus("적용 실패",error);return}
 p.draft.image=image;imagePreview(image);imageStatus("검증 완료");
}
$("image-upload").onchange=async e=>{
 const file=e.target.files[0];e.target.value="";const draft=imageDraft;if(!file||pendingImage||!draft||!sameTarget(draft.target,true))return;
 draft.image="";draft.name=file.name;changed($("image-filename"),file.name);
 if(!["image/png","image/gif"].includes(file.type)||file.size>65536){imagePreview();imageStatus("적용 실패","PNG/GIF 64KB 이하만 지원합니다.");return}
 // Reserve the exact draft target before FileReader awaits. Cancelled/late
 // validation never applies a file to another button/device.
 const req={draft,device:draft.target.device,submitted:false};pendingImage=req;imageStatus("검증 중");
 try{
  const data=await new Promise((resolve,reject)=>{const f=new FileReader();f.onload=()=>resolve(f.result);f.onerror=reject;f.readAsDataURL(file)});
  if(pendingImage!==req||imageDraft!==draft||!$("image-dialog").open||!sameTarget(draft.target,true)){finishImageValidation(req,"","선택이 변경되었습니다.");return}
  if(standalone){const img=new Image();img.src=data;await img.decode();if(img.width>160||img.height>160)throw Error("size");finishImageValidation(req,data);return}
  req.submitted=true;send({type:"asset_validate",device:req.device,image:data});
 }catch(_){finishImageValidation(req,"","유효한 160×160 PNG/GIF (64KB, 30프레임, 15fps 이하) 파일을 선택하세요.")}
};
$("image-apply").onclick=()=>{
 const d=imageDraft;if(!d||pendingImage||!d.image||!sameTarget(d.target,true)){imageStatus("적용 실패","선택한 버튼이 변경되었습니다.");return}
 const v=valueAt(slot);if(v.empty)return;v.image=d.image;v.icon_mode="auto";setAt(slot,v);loadForm();$("image-dialog").close();
};
$("image-clear").onclick=()=>{const v=valueAt(slot);if(!v.empty){v.image="";v.icon_mode="auto";delete v.icon_key;setAt(slot,v);loadForm()}};
function chosenPreset(){const n=Number($("preset-list").value);return $("preset-list").value!==""?presetItems[n]:undefined}
function presetDetails(){
 const p=chosenPreset(),id=p?.id||"",same=id===presetSelection; presetSelection=id;
 const choices=p?.targets?.length?p.targets.map(t=>[t,t]):[["",p?.process||"없음"]];
 const old=$("preset-target").value;options($("preset-target"),choices,same&&choices.some(x=>x[0]===old)?old:choices[0][0]);
 changed($("preset-selected-name"),p?.name||"프리셋 없음");
 changed($("preset-info"),p?p.count+"개 버튼 · "+(p.kind==="user"?"사용자":"기본")+" · 기존 페이지 유지":"선택 가능한 프리셋을 확인하세요.");
 changed($("preset-page-count"),(state()?.layout.pages.length||0)+" / 12 페이지");
 $("preset-edit").disabled=p?.kind!=="user"||auxBusy;
 $("preset-rename").disabled=p?.kind!=="user"||auxBusy;
 $("preset-delete").disabled=p?.kind!=="user"||auxBusy;
 $("preset-add").disabled=!p||auxBusy||!state()||state().layout.pages.length>=12;
}
function recipeRows(){
 return $("program-recipe").value.split(/\r?\n/).filter(x=>x.trim()).map(line=>{
  const i=line.indexOf("|");
  return {label:i<0?line.trim():line.slice(0,i).trim(),shortcut:i<0?"":line.slice(i+1).trim()};
 });
}
function updateRecipe(){
 const rows=recipeRows();changed($("program-count"),rows.length+" / 15");
 $("program-preview").replaceChildren(...rows.slice(0,15).map((r,i)=>{const d=el("div",undefined,"program-row");d.append(el("span",(i+1)+". "+(r.label||"버튼 이름")),el("kbd",r.shortcut||"단축키 필요"));return d}));
}
$("program-recipe").oninput=updateRecipe;
function openPresetForm(kind,p=null){
 if(auxBusy||!$("preset-dialog").open||!state())return;
 const target=editorTarget(),program=kind==="new-program"||kind==="edit-program";
 // New and rename have completely independent identity. Cancel always clears
 // the immutable form context; failed saves retain this same record ID.
 presetForm={kind,id:kind==="edit-program"||kind==="rename"?p?.id||"":"",target,record:p};
 if((kind==="edit-program"||kind==="rename")&&!presetForm.id){presetForm=null;return}
 val($("preset-name"),kind==="save-page"?profile().name:p?.name||"");
 val($("program-name"),program?p?.process||"":"");
 val($("program-recipe"),program?(p?.recipe||[]).map(b=>b.label+"|"+b.shortcut).join("\n"):"");
 $("program-name-field").hidden=!program;$("program-fields").hidden=!program;
 $("preset-form-summary").hidden=program;
 changed($("preset-form-summary-name"),kind==="save-page"?profile().name:p?.name||"");
 changed($("preset-form-summary-info"),kind==="save-page"?"현재 페이지의 복사본을 저장합니다.":(p?.count||0)+"개 버튼 · 기존 페이지 유지");
 changed($("preset-form-title"),kind==="save-page"?"사용자 프리셋 저장":kind==="rename"?"프리셋 이름 변경":kind==="edit-program"?"프로그램 프리셋 편집":"프로그램 프리셋 만들기");
 changed($("preset-form-description"),program?"활성 프로그램에서 실행할 단축키 버튼을 작성합니다.":kind==="rename"?"저장된 프리셋의 이름만 변경합니다.":"현재 페이지를 재사용할 수 있는 프리셋으로 저장합니다.");
 changed($("preset-form-badge"),kind==="new-program"?"신규":kind==="save-page"?"현재 페이지":"사용자");
 changed($("program-save"),kind==="rename"?"이름 변경":program?"프로그램 저장":"프리셋 저장");
 changed($("preset-form-error"),"");updateRecipe();$("preset-form-dialog").showModal();$("preset-name").focus();
}
$("presets").onclick=()=>{
 if(!auxiliaryReady())return;
 presetItems=[];presetSelection="";options($("preset-list"),[],"");presetDetails();changed($("preset-error"),"프리셋 확인 중…");$("preset-dialog").showModal();requestAux("presets");
};
$("preset-close").onclick=()=>{if(!auxBusy)$("preset-dialog").close()};
$("preset-dialog").onclose=()=>{if(!$("preset-dialog").open){presetItems=[];presetSelection="";changed($("preset-error"),"")}};
$("preset-list").onchange=presetDetails;
$("preset-save").onclick=()=>openPresetForm("save-page");
$("program-new").onclick=()=>openPresetForm("new-program");
$("preset-edit").onclick=()=>{const p=chosenPreset();if(p?.kind==="user")openPresetForm(p.process?"edit-program":"rename",p)};
$("preset-rename").onclick=()=>{const p=chosenPreset();if(p?.kind==="user")openPresetForm("rename",p)};
$("preset-form-cancel").onclick=()=>{if(!auxBusy)$("preset-form-dialog").close()};
$("preset-form-dialog").onclose=()=>{if(!$("preset-form-dialog").open){presetForm=null;val($("preset-name"),"");val($("program-name"),"");val($("program-recipe"),"");changed($("preset-form-error"),"")}};
$("program-save").onclick=()=>{
 const f=presetForm;if(!f||auxBusy||!sameTarget(f.target)){changed($("preset-form-error"),"선택한 기기 또는 프로필이 바뀌었습니다.");return}
 const name=$("preset-name").value.trim();if(!name||name.length>24){changed($("preset-form-error"),"프리셋 이름은 1~24자로 입력하세요.");return}
 let data={name};
 if(f.kind==="save-page")data.page=copy(f.target.profile);
 else if(f.kind==="rename")data.id=f.id;
 else{
  const buttons=recipeRows(),process=$("program-name").value.trim();
  if(!/^[\p{L}\p{N}_. -]{1,96}\.exe$/iu.test(process)){changed($("preset-form-error"),"프로그램 EXE 이름을 입력하세요.");return}
  if(!buttons.length||buttons.length>15||buttons.some(b=>!b.label||b.label.length>35||!b.shortcut||b.shortcut.length>100||b.shortcut.includes("|"))){changed($("preset-form-error"),"버튼 이름|CTRL+S 형식 (1~15개)으로 입력하세요.");return}
  data={name,process,buttons,id:f.kind==="edit-program"?f.id:""};
 }
 changed($("preset-form-error"),"저장 중…");requestAux("preset_save",data);
};
$("preset-add").onclick=()=>{
 const p=chosenPreset();if(!p||!state()||state().layout.pages.length>=12){changed($("preset-error"),"페이지 최대 12개");return}
 changed($("preset-error"),"페이지 추가 중…");requestAux("preset_add",{kind:p.kind,id:p.id,process:$("preset-target").value,layout:state().layout});
};
$("preset-delete").onclick=()=>{
 const p=chosenPreset(),t=editorTarget();if(!p||p.kind!=="user"||!t||auxBusy)return;
 showMessage({title:"사용자 프리셋 삭제",description:"저장된 재사용 프리셋만 삭제합니다.",text:"선택한 프리셋을 삭제할까요?",targetName:p.name,targetInfo:p.count+"개 버튼 · 사용자",note:"이 프리셋으로 이미 추가한 페이지와 버튼은 유지됩니다.",tone:"danger",apply:"삭제",onApply:()=>{if(sameTarget(t)&&chosenPreset()?.id===p.id)requestAux("preset_delete",{id:p.id})}});
};
$("backup").onclick=()=>{if(state())requestAux("backup",{layout:state().layout})};
$("restore").onclick=()=>{
 const t=editorTarget();if(!t||auxBusy||pendingImage)return;
 const run=()=>{if(sameTarget(t))requestAux("restore",{revision:t.revision})};
 if(state().dirty)showMessage({title:"저장되지 않은 편집",description:"현재 초안을 버리고 프로필을 복원할지 확인하세요.",text:"현재 초안을 버리고 프로필을 복원할까요?",targetName:t.profile.name,targetInfo:"현재 PC 초안",note:"파일 선택이나 복원 검토를 취소하면 현재 초안이 유지됩니다.",tone:"danger",cancel:"편집 유지",apply:"복원 계속",onApply:run});
 else run();
};
$("refresh-actions").onclick=()=>requestAux("actions_refresh");
function nativeAction(name){if(nativeBusy||standalone)return;nativeBusy=true;send({type:"action",name})}
for(const button of document.querySelectorAll("[data-native]"))button.onclick=()=>nativeAction(button.dataset.native);
$("update-auto").onchange=e=>nativeAction(e.target.checked?"auto_on":"auto_off");
$("startup").onchange=e=>nativeAction(e.target.checked?"startup_on":"startup_off");
// Register only via the native GUIDED dialog, never supplying an executable,
// key combination or command. Existing normal actions are kept, appended at
// most once, and the resulting action ID is staged only in the exact draft.
$("register-action").onclick=()=>{
 const t=editorTarget(true),v=valueAt(slot),ids=v.ids||[];
 if(!t||standalone||!auxiliaryReady()||mode==="pet"||ids.length>=5||ids.some(id=>id.startsWith("power_")))return;
 if(!sameTarget(t,true,true)){showMessage({title:"설정이 변경되었습니다",text:"기기 설정을 확인한 뒤 동작을 등록하세요.",tone:"warn"});return}
 registerTarget=t;changed($("register-target"),t.profile.name+" · "+(v.label||"빈 슬롯")+" ("+(t.slot+1)+")");
 changed($("register-count"),ids.length+" / 5");changed($("register-note"),ids.length?"기존 실행 동작 뒤에 추가합니다.":"빈 슬롯에 새 실행 동작을 지정합니다.");
 $("register-dialog").showModal();$("register-shortcut").focus();
};
$("register-cancel").onclick=()=>$("register-dialog").close();
$("register-dialog").onclose=()=>{if(!$("register-dialog").open)registerTarget=null};
function startRegistration(kind){
 const t=registerTarget;if(!sameTarget(t,true,true)||!auxiliaryReady()){changed($("register-note"),"기기 또는 버튼이 변경되었습니다. 취소 후 다시 열어 주세요.");return}
 const request_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
 pendingRegistration={target:t,request_id,kind};$("register-dialog").close();setAux(true);notice("동작 등록 중…");
 send({type:"register_action",kind,device:t.device,revision:t.revision,request_id});
}
$("register-shortcut").onclick=()=>startRegistration("shortcut");
$("register-program").onclick=()=>startRegistration("program");
function receiveRegistration(msg){
 const req=pendingRegistration;if(!req||msg.device!==req.target.device||msg.revision!==req.target.revision||msg.request_id!==req.request_id)return true;
 pendingRegistration=null;const t=req.target;
 const matches=sameTarget(t,true,true)&&$("deck").dataset.page==="editor";setAux(false);
 if(msg.status!=="ok"){
  if(matches)notice(msg.status==="cancelled"?"동작 등록 취소":msg.message||"동작을 등록하지 못했습니다.");
  if(msg.status==="error"&&matches)showMessage({title:"동작 등록 실패",text:msg.message||"등록 내용을 확인하세요.",note:"현재 버튼 초안은 유지됩니다.",tone:"warn"});
  return true;
 }
 const actions=msg.actions;
 if(!Array.isArray(actions)||!actions.every(a=>a&&typeof a.label==="string"&&typeof a.id==="string"&&/^[a-z0-9_]{1,48}$/.test(a.id))||new Set(actions.map(a=>a.id)).size!==actions.length||typeof msg.id!=="string"||!/^custom_[a-f0-9]{16}$/.test(msg.id)){
  notice("동작 등록 응답을 확인할 수 없습니다. 동작 새로고침 후 지정하세요.");return true;
 }
 const registered=actions.find(a=>a.id===msg.id);
 if(!registered||!["keys","app"].includes(registered.kind)){notice("등록 동작을 확인할 수 없습니다. 동작 새로고침 후 지정하세요.");return true}
 if(states.get(t.device)===t.state&&devices.some(d=>d.id===t.device))t.state.actions=actions;
 if(!matches){if(state()===t.state)loadForm();notice("동작은 등록되었지만 선택이 바뀌어 버튼에는 적용하지 않았습니다.");return true}
 const old=valueAt(slot),ids=old.ids||[];
 if(ids.length>=5||ids.includes(msg.id)||ids.some(id=>id.startsWith("power_"))){loadForm();notice("동작은 등록되었지만 현재 버튼에 추가할 수 없습니다.");return true}
 const v=old.empty?{ids:[msg.id],label:registered.label,icon:registered.icon||"◇",image:"",color:"",icon_mode:"auto"}:{...old,ids:[...ids,msg.id]};
 setAt(slot,v);resetActionRows();loadForm();notice("동작 등록 완료 · 현재 버튼 수정됨 · 저장 및 동기화 필요");return true;
}
function handleOperationError(msg){
 const image=pendingImage;if(image?.submitted&&msg.device===image.device){finishImageValidation(image,"",msg.message||"이미지 형식을 확인하세요.");return true}
 const op=pendingAux;if(!op||msg.device!==op.device)return false;
 pendingAux=null;setAux(false);if(current!==op.device||state()!==op.state)return true;
 const message=msg.message||"설정을 확인해 주세요.";
 notice(message);
 if(op.type==="preset_save"&&presetForm===op.form&&$("preset-form-dialog").open){changed($("preset-form-error"),message);return true}
 if(op.type.startsWith("preset")&&$("preset-dialog").open){changed($("preset-error"),message);return true}
 showMessage({title:op.type==="restore"?"복원 실패":op.type==="backup"?"백업 실패":"설정 처리 실패",text:message,note:"현재 버튼 초안은 유지됩니다.",tone:"warn"});
 return true;
}
function receiveAux(msg){
 if(msg.type==="action_registered")return receiveRegistration(msg);
 if(msg.type==="image_valid"){
  const p=pendingImage;if(p&&p.submitted&&p.device===msg.device){if(typeof msg.image==="string"&&/^data:image\/(png|gif);base64,/.test(msg.image))finishImageValidation(p,msg.image);else finishImageValidation(p,"","이미지 검증 응답을 확인할 수 없습니다.")}
  return true;
 }
 if(msg.type==="notice"&&msg.native){nativeBusy=false;notice(msg.message);return true}
 if(!["presets","preset_page","restored","notice","action_list"].includes(msg.type))return false;
 const op=pendingAux;if(!op||msg.device!==op.device)return true;
 const expected={presets:["presets"],preset_add:["preset_page"],preset_save:["notice"],preset_delete:["notice"],backup:["notice"],restore:["restored","notice"],actions_refresh:["action_list"]}[op.type];
 if(!expected?.includes(msg.type))return true;
 pendingAux=null;setAux(false);
 const s=states.get(msg.device);if(msg.device!==current||s!==op.state||!devices.some(d=>d.id===current))return true;
 if(msg.type==="action_list"){
  s.actions=msg.actions;drawPreview();loadForm();notice("등록 동작 새로고침 완료");
 }else if(msg.type==="presets"){
  const previous=presetSelection;presetItems=Array.isArray(msg.items)?msg.items:[];
  const index=Math.max(0,presetItems.findIndex(p=>p.id===previous));
  options($("preset-list"),presetItems.map((p,i)=>[i,p.name+(p.kind==="user"?" (사용자)":" (기본)")]),presetItems.length?index:"");presetDetails();changed($("preset-error"),"");
 }else if(msg.type==="preset_page"){
  if(!sameTarget(op.target)||s.layout.pages.length>=12){notice("선택이 바뀌어 페이지를 적용하지 않았습니다.");return true}
  s.layout.pages.push(msg.page);if(msg.actions)s.actions=msg.actions;page=s.layout.pages.length-1;slot=0;dirty();updateEditor();$("preset-dialog").close();
 }else if(msg.type==="restored"){
  if(!sameTarget(op.target)){notice("선택이 바뀌어 복원된 배치를 적용하지 않았습니다.");return true}
  s.layout=msg.layout;if(msg.actions)s.actions=msg.actions;page=0;slot=0;dirty();updateEditor();
  const warnings=Array.isArray(msg.warnings)?msg.warnings.join(" / "):"";
  notice("복원됨 · 저장 및 동기화 필요"+(warnings?" · "+warnings:""));
  showMessage({title:"프로필 복원 완료",description:"복원 배치를 확인하고 현재 기기에 반영할 수 있습니다.",text:"복원된 배치는 아직 기기에 저장되지 않았습니다.",targetName:profile()?.name,targetInfo:"미동기화",detail:warnings,note:"편집기에서 저장 및 동기화를 눌러 적용하세요. 기기 승인 상태는 기존 설정 그대로 유지됩니다.",badge:"복원됨"});
 }else if(msg.type==="notice"){
  notice(msg.message);
  if(op.type==="preset_save"){
   // A backend success closes only the form that sent it. Validation errors
   // instead leave its record ID and fields intact for a corrected retry.
   if(presetForm===op.form&&$("preset-form-dialog").open){presetForm=null;$("preset-form-dialog").close()}
   changed($("preset-error"),msg.message);
  }
  if(op.type==="preset_delete")changed($("preset-error"),msg.message);
  if(msg.refresh==="presets"&&$("preset-dialog").open)requestAux("presets");
  if(op.type==="backup"&&msg.message?.includes("백업 완료"))showMessage({title:"프로필 백업 완료",description:"선택한 파일에 통합 프로필을 저장했습니다.",text:"버튼 배치와 프로그램·단축키·아이콘이 저장되었습니다.",note:"페어링 토큰과 기기 제어 권한은 포함하지 않습니다.",badge:"완료"});
 }
 return true;
}

const demoActions=["volume_up","volume_down","mute","previous","play_pause","next"].map((id,i)=>({id,label:["볼륨 업","볼륨 다운","음소거","이전 곡","재생 / 정지","다음 곡"][i],icon:["+","−","♫","⏮","▶","⏭"][i],kind:"keys"}));
if(standalone){receive({type:"snapshot",metrics:[{name:"CPU",usage:32,temp:54},{name:"GPU",usage:18,temp:48},{name:"RAM",usage:46}],devices:[{id:"dev-12345678",name:"테스트 기기",live:true}],board:"예시 메인보드",settings:{connection:"예시 데이터 · 실제 연결 없음",paired:1,sensor:"예시 온도",auto:true,startup:false}})}
else if(bridge)bridge.postMessage({type:"ready"});
