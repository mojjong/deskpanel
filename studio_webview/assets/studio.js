"use strict";
const $=id=>document.getElementById(id), modes=["pet","hybrid","control"], names=["dashboard","editor"];
const copy=v=>JSON.parse(JSON.stringify(v)), standalone=new URLSearchParams(location.search).has("standalone");
let devices=[],states=new Map(),layoutPending=new Set(),current="",mode="hybrid",page=0,slot=0,design=false,metricRows=[],metricNodes=[],widgetMetrics=[],renderedDevices="";
const defaultPanel={order:["clock","monitor","touchpad"],hidden:["touchpad"],width:38,side:"left",sensitivity:1};
const widgetNames={clock:"시계",monitor:"시스템 모니터",touchpad:"터치패드"};
const bridge=window.chrome&&window.chrome.webview;
function el(tag,text,klass){let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(klass)e.className=klass;return e}
function changed(e,value){const s=String(value);if(e.textContent!==s)e.textContent=s}
function val(e,value){value=String(value??"");if(e.value!==value)e.value=value}
function checked(e,yes){if(e.checked!==!!yes)e.checked=!!yes}
function notice(text){changed($("status"),text)}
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
function dirty(){const s=state();if(s){s.dirty=true;notice("수정됨 · 저장 및 동기화 필요");$("save").disabled=s.saving;}}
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
  const rows=devices.map(d=>[d.id,(d.live?"연결됨":"연결 대기")+" · "+d.name]);
  options($("device"),rows.length?rows:[["","먼저 QR로 앱을 연결하세요"]],current||rows[0]?.[0]||"");
  if(!current&&rows.length)chooseDevice(rows[0][0]);
  if(current&&!devices.some(d=>d.id===current)){notice("현재 기기가 연결 목록에서 제거되었습니다. 초안은 유지합니다.");$("save").disabled=true}
  const hint=msg.layout_revision,s=state();if(hint&&hint.device===current&&!auxBusy&&!editorDraftOpen()&&(!s||(!s.dirty&&!s.saving&&hint.revision!==s.revision)))requestLayout(current);
 }else if(msg.type==="layout"){
  layoutPending.delete(msg.device);if(msg.device!==current&&current)requestLayout(current);const prev=states.get(msg.device);if(prev?.dirty||prev?.saving||auxBusy||editorDraftOpen())return;
  if(prev&&JSON.stringify(prev.layout)===JSON.stringify(msg.layout)){const changedActions=JSON.stringify(prev.actions)!==JSON.stringify(msg.actions);prev.revision=msg.revision;prev.actions=msg.actions;prev.defaults=msg.defaults;if(changedActions&&msg.device===current){drawPreview();loadForm();}return;}
  states.set(msg.device,{revision:msg.revision,layout:msg.layout,actions:msg.actions,defaults:msg.defaults,dirty:false,saving:false});
  if(msg.device===current){page=Math.min(page,msg.layout.pages.length-1);resetActionRows();updateEditor();notice("저장 시 페어링된 앱으로 자동 동기화");}
 }else if(msg.type==="saved"){
  const s=states.get(msg.device);if(!s)return;
  s.revision=msg.revision;s.layout=msg.layout;s.dirty=s.saving=false;
  if(current===msg.device){resetActionRows();updateEditor();notice("저장 완료 · 기기 동기화 대기");}
 }else if(msg.type==="error"){
  layoutPending.delete(msg.device);const s=states.get(msg.device);if(s)s.saving=false;setAux(false);pendingImage=null;$("image-upload").disabled=false;
  if(!msg.device||msg.device===current){updateEditor();notice(msg.message);changed($("preset-info"),msg.message);}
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
 options($("hold"),[["","자동 닫기"],["-","사용 안 함"],...rows.slice(1)],v.hold_disabled?"-":v.hold_id||"");updateSlot();
}
function updateEditor(){
 const s=state(),p=profile();
 options($("profile"),s?s.layout.pages.map((p,i)=>[i,(i+1)+". "+p.name+(i===(s.layout.default_page||0)?" (기본)":"")]):[],page);
 checked($("auto-profile"),s?.layout.auto_profile!==false);
 for(const id of ["profile","auto-profile","profile-add","profile-default","profile-delete","profile-edit"])$(id).disabled=auxBusy||!s||s.saving;
 $("save").disabled=auxBusy||!s||s.saving||!s.dirty||!devices.some(d=>d.id===current); for(const id of ["backup","restore","presets"])$(id).disabled=auxBusy||!s||s.saving;
 drawPreview();loadForm();
}
$("device").onchange=e=>chooseDevice(e.target.value);
$("profile").onchange=e=>{page=Number(e.target.value);slot=0;updateEditor();};
$("auto-profile").onchange=e=>{if(state()){state().layout.auto_profile=e.target.checked;dirty()}};
$("reload").onclick=()=>{if(current&&(!state()?.dirty||confirm("현재 초안을 버리고 저장된 설정을 다시 읽을까요?"))){states.delete(current);chooseDevice(current)}};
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
$("profile-add").onclick=()=>{const s=state();if(s.layout.pages.length>=12){notice("페이지 최대 12개");return}s.layout.pages.push({name:"새 페이지",profile:"",buttons:[],hybrid:[]});page=s.layout.pages.length-1;slot=0;dirty();updateEditor()};
$("profile-default").onclick=()=>{state().layout.default_page=page;dirty();updateEditor()};
$("profile-delete").onclick=()=>{const s=state();if(s.layout.pages.length<=1)return;if(!confirm("현재 프로필을 삭제할까요?"))return;const d=s.layout.default_page||0;s.layout.pages.splice(page,1);s.layout.default_page=d===page?0:d>page?d-1:d;page=Math.max(0,page-1);slot=0;dirty();updateEditor()};
$("profile-edit").onclick=()=>{val($("profile-name"),profile().name);val($("profile-app"),profile().profile);$("profile-dialog").showModal()};
$("profile-apply").onclick=()=>{profile().name=$("profile-name").value.trim()||"기본";profile().profile=$("profile-app").value.trim().toLowerCase();dirty();updateEditor();$("profile-dialog").close()};
let panelDraft;
function orderWidgets(){const p=panelDraft;$("widget-order").replaceChildren(...p.order.map(k=>{const row=el("div",undefined,"order"),label=el("label"),box=el("input");box.type="checkbox";box.checked=!p.hidden.includes(k);box.onchange=()=>{if(box.checked)p.hidden=p.hidden.filter(v=>v!==k);else if(p.hidden.length<2)p.hidden.push(k);else{box.checked=true;changed($("widget-error"),"한 개 이상 표시해야 합니다.");}};label.append(box,document.createTextNode(widgetNames[k]));row.append(label);
 return row;}))}
$("widgets").onclick=()=>{panelDraft=copy(state().layout.hybrid_panel||defaultPanel);orderWidgets();val($("widget-side"),panelDraft.side);val($("widget-width"),panelDraft.width);val($("widget-sensitivity"),panelDraft.sensitivity);changed($("widget-error"),"");$("widget-dialog").showModal()};
$("widget-apply").onclick=()=>{const width=Number($("widget-width").value),sensitivity=Number($("widget-sensitivity").value);if(!Number.isInteger(width)||width<30||width>60||!Number.isFinite(sensitivity)||sensitivity<.5||sensitivity>3){changed($("widget-error"),"너비 30~60%, 감도 0.5~3배");return}state().layout.hybrid_panel={...panelDraft,side:$("widget-side").value,width,sensitivity};dirty();drawPreview();$("widget-dialog").close()};
$("save").onclick=()=>{const s=state();if(!s||s.saving||!s.dirty)return;s.saving=true;send({type:"save",device:current,revision:s.revision,layout:s.layout});updateEditor();notice("저장 중…")};
for(const b of document.querySelectorAll(".legacy"))b.onclick=()=>{
 if(auxBusy||editorDraftOpen()||[...states.values()].some(s=>s.saving)){notice("진행 중인 작업을 완료한 뒤 기존 Studio를 열어 주세요.");return}
 if([...states.values()].some(s=>s.dirty)&&!confirm("저장되지 않은 변경사항을 버리고 기존 Studio를 열까요?"))return;
 send({type:"action",name:"legacy"});
};
const catalog=window.STUDIO_ICONS||{}, builtinIcons=window.STUDIO_BUILTINS||{};
function maskIcon(key,tint="#92dec8",scale="normal"){
 const item=catalog[key];if(!item)return null;
 const e=el("span",undefined,"library-icon");
 const mask="url(data:image/png;base64,"+item.mask+")";
 e.style.maskImage=mask;e.style.webkitMaskImage=mask;
 e.style.backgroundColor=/^#[0-9a-fA-F]{6}$/.test(tint)?tint:"#92dec8";
 const size=scale==="large"?38:scale==="small"?24:30;e.style.width=size+"px";e.style.height=size+"px";return e;
}
let iconChoice="",presetItems=[],editingPreset="",auxBusy=false,nativeBusy=false,pendingImage=null;
function setAux(busy){
 auxBusy=busy;
 if(busy)cancelWidgetDrag();
 if(busy){for(const c of $("editor").querySelectorAll("button,input,select"))c.disabled=true;}
 else {
  $("device").disabled=false;$("reload").disabled=false;
  for(const m of modes)$("mode-"+m).disabled=false;
  updateEditor();if(pendingImage)$("image-upload").disabled=true;
 }
 for(const control of $("preset-dialog").querySelectorAll("button:not([value=cancel])"))control.disabled=busy;
 if(!busy&&presetItems.length)presetDetails();
}
function requestAux(type,data={}){if(auxBusy||pendingImage||!state()||state().saving)return;setAux(true);send({type,device:current,...data});}
function renderGallery(){
 const query=$("icon-search").value.trim().toLowerCase().replaceAll("-"," "),group=$("icon-group").value;
 const rows=Object.entries(catalog).filter(([k,a])=>(!group||a.group===group)&&query.split(/\s+/).every(w=>(k.replaceAll("-"," ")+" "+a.name+" "+a.group+" "+(a.aliases||"")).toLowerCase().includes(w)));
 $("icon-items").replaceChildren(...rows.map(([k,a])=>{const b=el("button");b.type="button";b.dataset.icon=k;b.setAttribute("aria-pressed",String(k===iconChoice));b.append(maskIcon(k,$("icon-tint").value,$("icon-scale").value),el("span",a.name));b.onclick=()=>{iconChoice=k;for(const item of $("icon-items").children)item.setAttribute("aria-pressed",String(item.dataset.icon===k));};return b;}))
}
$("gallery").onclick=()=>{const v=valueAt(slot);if(v.empty){notice("실행 동작을 먼저 선택하세요.");return}iconChoice=v.icon_key||state().actions.find(a=>a.id===v.ids?.[0])?.icon_key||builtinIcons[v.ids?.[0]]||"";
 val($("icon-tint"),v.icon_tint||"#92dec8");val($("icon-scale"),v.icon_scale||"normal");val($("icon-search"),"");
 options($("icon-group"),[["","전체"],...Array.from(new Set(Object.values(catalog).map(a=>a.group))).map(g=>[g,g])],"");
 renderGallery();$("icon-dialog").showModal();
};
for(const id of ["icon-search","icon-group","icon-tint","icon-scale"])$(id).addEventListener("input",renderGallery);
$("icon-apply").onclick=()=>{const v=valueAt(slot);if(!catalog[iconChoice]||v.empty)return;v.icon_mode="library";v.icon_key=iconChoice;v.icon_tint=$("icon-tint").value;v.icon_scale=$("icon-scale").value;v.image="";setAt(slot,v);loadForm();$("icon-dialog").close()};
$("icon-auto").onclick=()=>{const v=valueAt(slot);if(!v.empty){v.icon_mode="auto";v.image="";delete v.icon_key;delete v.icon_tint;delete v.icon_scale;setAt(slot,v);loadForm()}$("icon-dialog").close()};
$("image-upload").onchange=async e=>{const file=e.target.files[0];e.target.value="";if(!file||pendingImage)return;if(valueAt(slot).empty){notice("실행 동작을 먼저 선택하세요.");return}
 if(!["image/png","image/gif"].includes(file.type)||file.size>65536){notice("PNG/GIF 64KB 이하만 지원합니다.");return}
 const target={device:current,page,mode,slot};pendingImage=target;$("image-upload").disabled=true;try{
 const data=await new Promise((resolve,reject)=>{const f=new FileReader();f.onload=()=>resolve(f.result);f.onerror=reject;f.readAsDataURL(file)});
 if(standalone){const img=new Image();img.src=data;await img.decode();if(img.width>160||img.height>160)throw Error("size");const v=valueAt(slot);v.image=data;v.icon_mode="auto";pendingImage=null;$("image-upload").disabled=false;applyImage(target,v);return}
 send({type:"asset_validate",device:target.device,image:data});
 }catch(_){pendingImage=null;$("image-upload").disabled=false;notice("유효한 PNG/GIF 파일을 선택하세요.")}
};
function applyImage(target,v){if(auxBusy||!target||target.device!==current||target.page!==page||target.mode!==mode||target.slot!==slot){notice("선택이 변경되어 이미지 적용을 취소했습니다.");return}setAt(slot,v);loadForm()}
$("image-clear").onclick=()=>{const v=valueAt(slot);if(!v.empty){v.image="";v.icon_mode="auto";delete v.icon_key;setAt(slot,v);loadForm()}};
function chosenPreset(){return presetItems[Number($("preset-list").value)]}
function presetDetails(){const p=chosenPreset();if(!p)return;
 options($("preset-target"),p.targets?.length?p.targets.map(t=>[t,t]):[["","없음"]],p.targets?.[0]||"");
 changed($("preset-info"),p.count+"개 버튼 · 기존 페이지 유지");$("preset-delete").disabled=p.kind!=="user"||auxBusy;$("preset-edit").disabled=p.kind!=="user"||auxBusy;
}
$("presets").onclick=()=>{if(!state())return;$("preset-dialog").showModal();requestAux("presets")};
$("preset-list").onchange=()=>{editingPreset="";presetDetails()};
$("preset-edit").onclick=()=>{const p=chosenPreset();if(!p||p.kind!=="user")return;val($("preset-name"),p.name);
 if(p.process){editingPreset=p.id;val($("program-name"),p.process);val($("program-recipe"),p.recipe.map(b=>b.label+"|"+b.shortcut).join("\n"));changed($("preset-info"),"프로그램 프리셋 수정 중");}
 else {const n=prompt("프리셋 이름",p.name);if(n)requestAux("preset_save",{id:p.id,name:n});}
};
$("preset-add").onclick=()=>{const p=chosenPreset();if(!p||state().layout.pages.length>=12){changed($("preset-info"),"페이지 최대 12개");return}requestAux("preset_add",{kind:p.kind,id:p.id,process:$("preset-target").value,layout:state().layout})};
$("preset-save").onclick=()=>{if(!$("preset-name").value.trim())return;requestAux("preset_save",{name:$("preset-name").value,page:profile()})};
$("preset-delete").onclick=()=>{const p=chosenPreset();if(p?.kind==="user"&&confirm("선택한 프리셋을 삭제할까요? 이미 추가한 페이지는 유지됩니다."))requestAux("preset_delete",{id:p.id})};
$("program-save").onclick=()=>{const buttons=$("program-recipe").value.split(/\r?\n/).filter(x=>x.trim()).map(line=>{const i=line.indexOf("|");return {label:line.slice(0,i).trim(),shortcut:line.slice(i+1).trim()}});if(!buttons.length||buttons.length>15||buttons.some(b=>!b.label||!b.shortcut)){changed($("preset-info"),"버튼 이름|CTRL+S 형식으로 입력하세요.");return}requestAux("preset_save",{name:$("preset-name").value,process:$("program-name").value,buttons,id:editingPreset});editingPreset=""};
$("backup").onclick=()=>{requestAux("backup",{layout:state().layout})};
$("restore").onclick=()=>{if(state().dirty&&!confirm("현재 초안을 버리고 프로필을 복원할까요?"))return;requestAux("restore",{revision:state().revision})};
$("refresh-actions").onclick=()=>requestAux("actions_refresh");
function nativeAction(name){if(nativeBusy||standalone)return;nativeBusy=true;send({type:"action",name})}
for(const button of document.querySelectorAll("[data-native]"))button.onclick=()=>nativeAction(button.dataset.native);
$("update-auto").onchange=e=>nativeAction(e.target.checked?"auto_on":"auto_off");
$("startup").onchange=e=>nativeAction(e.target.checked?"startup_on":"startup_off");
function receiveAux(msg){
 const s=states.get(msg.device);
 if(msg.type==="image_valid"){
  const target=pendingImage;pendingImage=null;$("image-upload").disabled=false;if(!target||target.device!==msg.device)return true;
  const v=valueAt(slot);if(v.empty)return true;v.image=msg.image;v.icon_mode="auto";applyImage(target,v);return true;
 }
 if(msg.type==="action_list"){setAux(false);if(s){s.actions=msg.actions;if(msg.device===current){drawPreview();loadForm();notice("등록 동작 새로고침 완료");}}return true;}
 if(msg.type==="notice"&&msg.native){nativeBusy=false;notice(msg.message);return true}
 if(!["presets","preset_page","restored","notice"].includes(msg.type))return false;
 setAux(false);
 if(msg.device!==current)return true;
 if(msg.type==="presets"){
  presetItems=msg.items||[];options($("preset-list"),presetItems.map((p,i)=>[i,p.name+(p.kind==="user"?" (사용자)":"")]),0);presetDetails();
 }else if(msg.type==="preset_page"&&s){s.layout.pages.push(msg.page);if(msg.actions)s.actions=msg.actions;page=s.layout.pages.length-1;slot=0;dirty();updateEditor();$("preset-dialog").close();}
 else if(msg.type==="restored"&&s){s.layout=msg.layout;if(msg.actions)s.actions=msg.actions;page=0;slot=0;dirty();updateEditor();notice("복원됨 · 저장 및 동기화 필요"+(msg.warnings?.length?" · "+msg.warnings.join(" / "):""))}
 else if(msg.type==="notice"){notice(msg.message);changed($("preset-info"),msg.message);if(msg.refresh==="presets")requestAux("presets");}
 return true;
}

const demoActions=["volume_up","volume_down","mute","previous","play_pause","next"].map((id,i)=>({id,label:["볼륨 업","볼륨 다운","음소거","이전 곡","재생 / 정지","다음 곡"][i],icon:["+","−","♫","⏮","▶","⏭"][i],kind:"keys"}));
if(standalone){receive({type:"snapshot",metrics:[{name:"CPU",usage:32,temp:54},{name:"GPU",usage:18,temp:48},{name:"RAM",usage:46}],devices:[{id:"dev-12345678",name:"테스트 기기",live:true}],board:"예시 메인보드",settings:{connection:"예시 데이터 · 실제 연결 없음",paired:1,sensor:"예시 온도",auto:true,startup:false}})}
else if(bridge)bridge.postMessage({type:"ready"});
