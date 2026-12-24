(function(){
"use strict";
var TOKEN="__TOKEN__";
var STAGEDEF=__STAGES__;
var STAGES=STAGEDEF.map(function(x){return x[0]});
var BRAND={googlegemini:1,claude:1,github:1,sqlite:1,pytest:1,hyundai:1,kia:1,mahindra:1,suzuki:1,tata:1};
var $=function(id){return document.getElementById(id)};
var st={status:null,prog:null,rows:null,tab:"run",down:false,pending:null,viewLabel:null,sel:null,pinned:false,starting:null,loaded:false,
  histAt:0,wasActive:false,acts:{},sig:{},open:{},lastAnnounce:"",replay:null,loopT:null,logUser:null,quitAt:0,kinds:{},wireT:0,pseq:0,rpend:false};
var REDUCE=window.matchMedia&&window.matchMedia("(prefers-reduced-motion:reduce)").matches;
function el(tag,attrs,kids){var e=document.createElement(tag);for(var k in (attrs||{})){if(k==="class")e.className=attrs[k];else if(k==="text")e.textContent=attrs[k];else e.setAttribute(k,attrs[k])}
  (kids||[]).forEach(function(c){if(c)e.appendChild(typeof c==="string"?document.createTextNode(c):c)});return e}
/* every request goes through here; while a replay is on nothing is sent at all */
function api(method,path,body){
  if(st.replay)return Promise.reject(new Error("replay"));
  return fetch(path,{method:method,headers:{"X-Panel-Token":TOKEN,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){
    st.down=false;$("gone").hidden=true;renderTop();
    return r.json().then(function(j){return {status:r.status,body:j}})
  },function(){st.down=true;$("gone").hidden=false;renderTop();throw new Error("down")});
}
function fmtTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDateTime(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
function fmtDate(iso){if(!iso)return "";var d=new Date(iso);return isNaN(d)?iso:d.toLocaleDateString([],{day:"numeric",month:"short",year:"numeric"})}
function fmtDay(iso){if(!iso)return "";var d=new Date(iso);if(isNaN(d))return iso;var o={day:"numeric",month:"short"};if(d.getFullYear()!==new Date().getFullYear())o.year="numeric";return d.toLocaleDateString([],o)}
function ic(name,color,cls){var s=document.createElementNS("http://www.w3.org/2000/svg","svg");s.setAttribute("aria-hidden","true");s.setAttribute("focusable","false");
  s.setAttribute("class","i "+(BRAND[name]?"br":"ui")+(color?" c-"+color:"")+(cls?" "+cls:""));
  var u=document.createElementNS("http://www.w3.org/2000/svg","use");u.setAttribute("href","#i-"+name);s.appendChild(u);return s}
function fileLink(p,text){return el("a",{href:"/file?path="+encodeURIComponent(p)+"&token="+encodeURIComponent(TOKEN),target:"_blank",rel:"noopener",text:text})}
function showErr(m){var e=$("err");e.textContent=m||"";e.hidden=!m}
function setText(node,t){if(node.textContent!==t)node.textContent=t}
function announce(t,force){if(!t)return;if(!force){if(t===st.lastAnnounce)return;st.lastAnnounce=t}   /* a forced message never changes what the poll has already said */
  $("announce").textContent="";setTimeout(function(){$("announce").textContent=t},30)}
function focusCard(){var e=$("sentence");if(e)e.focus()}
function busy(){var s=st.status;return !!(s&&(s.lock||s.child_alive))}
function cur(){return st.replay?st.replay.view:(st.prog&&st.prog.label?st.prog:null)}

/* ------------------------------------------------------------ the map */
var COLS=[["Sources","ssrc",[["s1","globe","Car sites"],["s2","file-text","Maker brochures"],["s3","star","Review sites"],["s4","bookmark","Your saved pages"]]],
  ["Collect","",["preflight","specs","brochures","reviews","text","saved"]],["Save","",["gate","db"]],["Check","",["audit","export"]],["Publish","",["checks","pages","pr","images","summary"]]];
var SMALL={preflight:1,pages:1,images:1,summary:1};
var EDGES=[["s1","specs"],["s1","reviews"],["s2","brochures"],["s3","reviews"],["s3","text"],["s4","saved"],["specs","gate"],["brochures","gate"],["reviews","gate"],["text","gate"],
  ["saved","gate"],["gate","db",1],["db","audit"],["db","export"],["audit","export",1],["export","checks"],["checks","pages",1],["pages","pr",1],["pr","images",1],["images","summary",1],["preflight","specs",1]];
function toolEl(id,noIcon){var t=TOOLS[id];if(!t)return null;return el("span",{class:"tool"},[noIcon?null:ic(t[0],t[2]),el("span",{text:t[1]})])}
function toolsEl(ids,own,tile){var b=el("div",{class:"tools"});ids.forEach(function(id){if(tile&&TOOLS[id]&&TOOLS[id][0]===own&&(id==="github"||id==="pytest"))return;var t=toolEl(id,TOOLS[id]&&TOOLS[id][0]===own);if(t)b.appendChild(t)});return b}
function mark(cls,warn){var m=el("span",{class:"st"+(cls==="run"?" spin":""),"aria-hidden":"true"});
  var g={done:"check",run:"loader-circle",skip:"circle-minus",neu:"circle-minus",stop:warn?"alert":"pause",bad:"alert"}[cls];if(g)m.appendChild(ic(g));return m}
function buildMap(){
  var ol=$("cols");
  COLS.forEach(function(c){
    var tl=el("ol",{class:"tl"});
    c[2].forEach(function(x){
      if(Array.isArray(x)){var d=el("div",{class:"src","data-n":x[0]},[ic(x[1]),el("span",{text:x[2]})]);tl.appendChild(el("li",{},[d]));return}
      var b=el("button",{class:"t wait",type:"button","data-n":x,"aria-pressed":"false"});
      b.addEventListener("click",function(){pick(x)});tl.appendChild(el("li",{},[b]))});
    ol.appendChild(el("li",{class:"col "+c[1]},[el("h3",{class:"ch",text:c[0]}),tl]))});
}
function fillTile(b,d){
  var sig=[d.cls,d.warn,d.note,d.frac,d.tools.join(),d.aria].join("|");
  b.setAttribute("aria-pressed",String(st.selNow===d.name));
  if(b._sig===sig)return;b._sig=sig;
  var hub=d.name==="gate"||d.name==="db";
  b.className="t "+d.cls+(SMALL[d.name]?" sm":"")+(hub?" hub":"");b.setAttribute("aria-label",d.aria);b.textContent="";
  var own=ICONS[d.name];
  var tx=el("div",{class:"tx"},[el("div",{class:"nm",text:NAMES[d.name]}),el("div",{class:"no",text:d.note})]);
  var tb=d.tools.length?toolsEl(d.tools,own,true):null;if(tb&&tb.childNodes.length)tx.appendChild(tb);
  var col=BRAND[own]&&TOOLS[own]&&d.cls==="done"?TOOLS[own][2]:null;
  b.appendChild(el("div",{class:"ic"},[ic(own,col)]));b.appendChild(tx);b.appendChild(mark(d.cls,d.warn));
  if(d.cls==="run"&&d.frac!=null){var i=el("i"),pc=Math.round(d.frac*100);i.style.width="100%";i.style.transform="scaleX("+(pc/100)+")";b.appendChild(el("div",{class:"pg",role:"progressbar","aria-valuemin":"0","aria-valuemax":"100","aria-valuenow":String(pc),"aria-label":NAMES[d.name]+" progress"},[i]))}
}
/* what every tile shows right now: {by: name -> {k, cls, note, frac, tools, aria}, hubs} */
function viewOf(p){
  var look=isLook(p),by={},kinds={};
  var planned=p?plannedSkips(p.opts):(st.starting&&st.starting.opts?plannedSkips(st.starting.opts):[]);
  var stg={};if(p)p.stages.forEach(function(s){stg[s.name]=s});
  STAGES.forEach(function(n){
    var s=stg[n]||{name:n,status:"pending",tools:[]},k=stageState(s,p&&p.halt,planned,endedRun(p));
    if(k==="pending"&&p&&p.verdict&&p.verdict.run==="finished"&&n!=="summary")k="skipped";     /* a finished run left this step out */
    var note=tileNote(s,k,p&&p.inner,look);if(k==="skipped"&&n==="pr"&&p&&p.verdict&&p.verdict.run==="finished")note="Not opened";
    var cls=VCLASS[k],warn=k==="ended";
    if(k==="done"&&p&&p.verdict&&(p.verdict.error_steps||[]).indexOf(n)>=0){cls="stop";warn=true;note=(s.tile?s.tile+". ":"")+"A save reported an error"}
    by[n]={name:n,k:k,cls:cls,warn:warn,note:note,frac:k==="running"?runFrac(n,p&&p.inner):null,tools:k==="skipped"?[]:(s.tools||[]),aria:tileAria(n,k,note)};kinds[n]=cls});
  var saving=false;
  if(p&&!look&&p.inner){saving=p.inner.phase==="gates"&&KBSTAGES.indexOf(p.inner.stage)>=0}
  var fin=!!(p&&(runKind(p)==="finished"||runKind(p)==="halted"));
  var h=hubViews(p||{},{saving:saving,finished:fin}),hubs={};
  ["gate","db"].forEach(function(n){var v=h[n],note=v.note,w=v.k==="warn",c=w?"stop":v.k;by[n]={name:n,k:v.k,cls:c,warn:w,note:note,frac:null,tools:n==="db"?["sqlite"]:[],aria:NAMES[n]+", "+v.note.toLowerCase()};kinds[n]=c});
  return {by:by,kinds:kinds,hubs:h};
}
function endedRun(p){return !!(p&&p.verdict&&p.verdict.run==="ended")}
function renderMap(p){
  st.selNow=selName(p);
  var v=viewOf(p);st.kinds=v.kinds;
  Array.prototype.forEach.call($("cols").querySelectorAll("button.t"),function(b){fillTile(b,v.by[b.getAttribute("data-n")])});
  $("map").classList.toggle("ph",!st.loaded);
  scheduleWires();return v;
}
function scheduleWires(){if(st.wireT)return;st.wireT=requestAnimationFrame(function(){st.wireT=0;wires()})}
function wireKind(f,t){
  if(f==="skip"||t==="skip"||f==="neu"||t==="neu")return "";
  if(t==="bad")return f==="done"||f==="bad"?"bad":"";
  if(t==="stop")return f==="done"||f==="stop"?"stop":"";
  if(t==="run"&&(f==="done"||f==="run"))return "flow";
  if(f==="done"&&t==="done")return "done";return "";
}
var WIDE=1240;     /* the step panel sits beside the map from this width up; the one place the number lives */
function wires(){
  var c=$("cols"),v=$("wires");if(!c||!v||innerWidth<=900)return;
  var paths=[],o=v.getBoundingClientRect(),q=function(n){return c.querySelector('[data-n="'+n+'"]')};
  EDGES.forEach(function(e){
    var A=q(e[0]),B=q(e[1]);if(!A||!B)return;
    var a=A.getBoundingClientRect(),b=B.getBoundingClientRect(),d;
    if(e[2]){var x=b.left+b.width/2-o.left;d="M"+Math.round(x)+" "+Math.round(a.bottom-o.top)+"V"+Math.round(b.top-o.top)}
    else{var x1=a.right-o.left,x2=b.left-o.left,y1=a.top+a.height/2-o.top,y2=b.top+b.height/2-o.top,m=(x1+x2)/2;x1=Math.round(x1);x2=Math.round(x2);y1=Math.round(y1);y2=Math.round(y2);m=Math.round(m);d="M"+x1+" "+y1+"C"+m+" "+y1+" "+m+" "+y2+" "+x2+" "+y2}
    var f=String(e[0]).charAt(0)==="s"&&e[0].length===2?"done":st.kinds[e[0]],k=wireKind(f,st.kinds[e[1]]);
    paths.push({k:k,d:d,e:e[1]+(e[2]?"v":"h")})});
  var RANK={bad:4,stop:3,flow:2,done:1,"":0},best={};      /* one arrowhead where several lines meet at the same tile: the line with the strongest state carries it */
  paths.forEach(function(x,i){var r=RANK[x.k]||0;if(!(x.e in best)||r>(RANK[paths[best[x.e]].k]||0))best[x.e]=i});
  paths.forEach(function(x,i){x.nh=best[x.e]!==i});
  var sig=JSON.stringify(paths);if(v._sig===sig)return;v._sig=sig;      /* rebuilt only when a wire moved or changed state, so the spinner is not restarted */
  Array.prototype.slice.call(v.querySelectorAll("path.w")).forEach(function(n){v.removeChild(n)});
  paths.forEach(function(x){var p=document.createElementNS("http://www.w3.org/2000/svg","path");p.setAttribute("class","w "+x.k+(x.nh?" nh":""));p.setAttribute("d",x.d);
    if(x.k)v.appendChild(p);else v.insertBefore(p,v.querySelector("path.w"))});
}
addEventListener("resize",scheduleWires);
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(scheduleWires);
if(window.ResizeObserver)new ResizeObserver(scheduleWires).observe($("map"));

/* ------------------------------------------------------------ which step the panel shows */
function pick(n){st.sel=n;st.pinned=true;st.logUser=null;render();if(innerWidth<WIDE)$("side").scrollIntoView({block:"nearest",behavior:REDUCE?"auto":"smooth"})}
function selName(p){
  if(st.pinned&&st.sel)return st.sel;
  if(p&&p.label){
    var order=["running","ended","failed","stopped","stopped_on_limit"],planned=plannedSkips(p.opts),ks={};
    p.stages.forEach(function(s){ks[s.name]=stageState(s,p.halt,planned,endedRun(p))});
    for(var i=0;i<order.length;i++){var f=p.stages.filter(function(s){return ks[s.name]===order[i]})[0];if(f)return f.name}
    if(runKind(p)==="finished"&&gateTrouble(p))return "gate";
    if(ks.pr==="done")return "pr";
    var d=p.stages.filter(function(s){return ks[s.name]==="done"});if(d.length)return d[d.length-1].name;
  }
  return "preflight";
}
function runKind(p){
  if(st.replay)return st.replay.ended?"finished":"replay";
  if(stillStarting(p))return "starting";
  if(!st.loaded)return "loading";
  if(!p||!p.label)return "empty";
  if(p.active)return "running";
  if(p.verdict&&p.verdict.run&&p.verdict.run!=="finished"&&p.verdict.run!=="running")return "halted";
  if(p.verdict&&p.verdict.run)return p.verdict.run==="finished"?"finished":(p.verdict.run==="running"?"running":"halted");
  var open=!!p.halt||p.stages.some(function(x){return (x.status==="pending"&&x.name!=="summary"&&plannedSkips(p.opts).indexOf(x.name)<0)||x.status==="failed"||x.status==="stopped"||x.status==="stopped_on_limit"});
  return open?"halted":"finished";
}
function stillStarting(p){var g=st.starting;if(!g)return false;
  if(Date.now()-g.at>20000){st.starting=null;return false}
  var fresh=p&&p.label&&(g.label?(p.label===g.label&&p.active):p.label!==g.prev);
  if(fresh){st.starting=null;return false}
  return true}

/* ------------------------------------------------------------ the step panel */
function statusLine(name,k,s,v){
  var hub=name==="gate"||name==="db";
  if(hub)return {cls:v.by[name].cls,text:v.by[name].note};
  var cls=VCLASS[k];
  if(k==="done")return {cls:cls,text:"Done"+(s&&s.seconds!=null?" in "+fmtSpan(s.seconds):"")};
  if(k==="running")return {cls:cls,text:"Running now"};
  return {cls:cls,text:{pending:"Waiting",skipped:"Not in this run",stopped:"You stopped here",stopped_on_limit:"Paused: AI quota",failed:"Failed",ended:"Ended unexpectedly"}[k]||k};
}
function liveFacts(p,name){
  var i=p&&p.inner;if(!i||i.stage!==name)return [];
  var out=[],t=runText(name,i,isLook(p));
  if(t)out.push([name==="audit"?"Checked so far":"Done so far",t.replace(/ checked$/,"")]);
  if(i.elapsed!=null)out.push(["Time so far",fmtSpan(i.elapsed)]);
  var e=fmtEta(i.eta_seconds).replace(/ left$/,"");if(e)out.push(["Time left",e.charAt(0).toUpperCase()+e.slice(1)]);
  return out;
}
function dlEl(rows,live){var d=el("dl",live?{"data-live":"1"}:{});rows.forEach(function(r){d.appendChild(el("div",{"data-k":r[0]},[el("dt",{text:r[0]}),el("dd",{text:r[1]})]))});return d}
function setLive(rows){var d=$("s-body").querySelector("dl[data-live]");if(!d)return;
  rows.forEach(function(r){var dd=d.querySelector('[data-k="'+r[0].replace(/"/g,"")+'"] dd');if(dd)setText(dd,r[1])})}
function kbState(){var s=st.status;if(!s)return "Unknown";var run=s.active_label||(s.lock&&s.lock.label)||(s.child_alive&&s.latest_label)||null;
  if(s.lock||s.child_alive)return "In use by run "+(run||"started from this panel");return s.kb_busy?"Busy (another program)":"Free"}
function renderSide(p,v){
  var name=st.selNow,hub=name==="gate"||name==="db",stg={};if(p)p.stages.forEach(function(s){stg[s.name]=s});
  var s=stg[name]||{name:name,status:"pending",tools:[]},d=v.by[name],k=hub?null:d.k;
  var sl=statusLine(name,k,s,v),running=!hub&&k==="running",failed=!hub&&k==="failed";
  var live=running?liveFacts(p,name):[];
  var model=[name,sl,hub?null:[s.facts,s.tools,s.warnings,s.result,s.started,s.finished,s.chips,k,p&&p.summary_info&&p.summary_info.pr_url,p&&p.summary_path,p&&p.review_path]];
  if(hub){model.push(name==="gate"?gateItems(p||{opts:null,stages:[],gates:null}):[p&&p.variants,p&&p.changes,st.status&&[st.status.lock,st.status.child_alive,st.status.kb_busy,st.status.kb_sha1,st.status.changelog],p&&p.kb_sha1_start,p&&p.opts&&p.opts.no_write,p&&p.gates&&p.gates.writes])}
  if(running)model.push(live.map(function(r){return r[0]}));
  var sig=JSON.stringify(model);
  if(st.sig.side!==sig){
    st.sig.side=sig;
    var fk=document.activeElement&&$("s-body").contains(document.activeElement)?document.activeElement.getAttribute("data-fk"):null;
    var top=$("s-top");top.textContent="";
    var own=ICONS[name],col=BRAND[own]&&!hub&&k==="done"?TOOLS[own][2]:(name==="db"?"sql":null);
    var desc=PLAIN[name]+(k==="skipped"?" It was left out of this run.":"");
    top.appendChild(el("div",{class:"hd"},[el("div",{class:"ic"},[ic(own,col)]),el("div",{},[el("h3",{text:FULLNAME[name]||NAMES[name]}),el("div",{class:"sw "+sl.cls,text:sl.text})])]));
    top.appendChild(el("p",{text:desc}));
    var body=$("s-body");body.textContent="";
    if(hub)hubBody(body,name,p,v);else stageBody(body,s,k,live,p);
    if(fk){var f=body.querySelector('[data-fk="'+fk+'"]');if(f)f.focus()}
  }
  if(running)setLive(live);
  // the log: only for the running step, and for a failed one
  var lg=$("logd"),show=!hub&&p&&(running||failed)&&!st.replay&&(p.log||[]).length>0;
  lg.hidden=!show;
  if(show){var want=st.logUser===null?failed:st.logUser;st.logWant=want;if(lg.open!==want)lg.open=want;renderLog(p)}
}
function stageBody(body,s,k,live,p){
  if(k==="failed"){
    var why=(p&&p.halt&&p.halt.stage===s.name&&p.halt.why)||s.result||"",wp=whyParts(why);
    if(wp.why){body.appendChild(el("h4",{text:"What went wrong"}));body.appendChild(el("p",{class:"why",text:shortWhy(wp.why,600)}))}
    if(wp.todo){body.appendChild(el("h4",{text:"What to do"}));body.appendChild(el("p",{class:"why",text:shortWhy(wp.todo,600)}))}}
  if(k==="ended")body.appendChild(el("p",{class:"hint",text:"This step was running when the run stopped without a record of why. Resume runs it again."}));
  var rows=k==="running"?live:(k==="done"?(s.facts||[]):[]);
  if(rows.length)body.appendChild(dlEl(rows,k==="running"));
  var tools=s.tools||[];
  if(tools.length&&k!=="skipped"){body.appendChild(el("h4",{text:"Uses"}));body.appendChild(toolsEl(tools,null))}
  if(s.name==="export"&&k==="done"&&p&&p.label&&!st.replay){
    var rb=el("button",{class:"b sm","data-fk":"redo",type:"button"},[ic("rotate-ccw"),"Redo export"]);rb.disabled=busy();
    rb.addEventListener("click",function(){post("/api/redo-export",{label:p.label})});
    body.appendChild(el("div",{class:"redo"},[rb,el("p",{class:"hint",text:"Use this after you apply review decisions, so the app gets the corrected data. Nothing else is run again."})]))}
  var lk=el("div",{class:"lk"}),su=p&&p.summary_info||{};
  if(s.name==="pr"&&k==="done"&&su.pr_url&&/^https:\/\//.test(su.pr_url)){var n=/\/pull\/(\d+)/.exec(su.pr_url),a=el("a",{href:su.pr_url,target:"_blank",rel:"noopener","data-fk":"pr"},[ic("github","ink"),"Open pull request"+(n?" "+n[1]:"")+" on GitHub"]);lk.appendChild(a)}
  if(s.name==="summary"&&k==="done"&&p&&p.summary_path){var a2=fileLink(p.summary_path,"Open the run summary");a2.setAttribute("data-fk","sum");lk.appendChild(a2)}
  if(s.name==="specs"&&p&&p.review_path&&k==="done"){var a3=fileLink(p.review_path,"Open the review file");a3.setAttribute("data-fk","rev");lk.appendChild(a3)}
  if(lk.childNodes.length)body.appendChild(lk);
  if(s.warnings&&s.warnings.length){var w=el("ul",{class:"warns"});s.warnings.forEach(function(t){var x=plainWarn(t),li=el("li",{},[x.text]);if(x.path)li.appendChild(el("code",{class:"mono",text:" "+x.path}));w.appendChild(li)});body.appendChild(w)}
  var tech=[];
  if(s.started)tech.push("Started "+fmtDateTime(s.started));if(s.finished)tech.push("Finished "+fmtDateTime(s.finished));
  if(s.chips&&s.chips.length)tech.push(s.chips.map(function(c){return c.text}).join(" · "));
  if(s.result)tech.push(s.result);
  if(k==="failed"&&p&&p.halt&&p.halt.stage===s.name&&p.halt.why&&p.halt.why!==s.result)tech.push(p.halt.why);
  var gw=p&&p.gates?(p.gates.writes||[]).filter(function(x){return x.stage===s.name})[0]:null;
  if(gw)tech.push("Safety gate: fingerprint "+short(gw.sha1_before)+" → "+short(gw.sha1_after)+(gw.backup?"; backup "+gw.backup:"")+(gw.rows!=null?"; "+fmtInt(gw.rows)+" rows":"")+(gw.integrity_check?"; integrity "+gw.integrity_check:""));
  if(tech.length)body.appendChild(details("t:"+s.name,"Technical details",el("pre",{text:tech.join("\n")})));
}
function details(key,title,child){
  var d=el("details",{},[el("summary",{text:title,"data-fk":key}),child]);if(st.open[key])d.open=true;
  d.addEventListener("toggle",function(){st.open[key]=d.open});return d}
var GICON={ok:"check",bad:"alert",warn:"alert",run:"loader-circle",wait:"clock",na:"circle-minus",unk:"alert"};
var GWORD={ok:"passed",warn:"reported an error",bad:"failed",run:"in progress",wait:"waiting",na:"not needed",unk:"unknown"};
function hubBody(body,name,p,v){
  if(name==="gate"){
    var vd=(p&&p.verdict)||{};
    if(vd.summary)body.appendChild(el("p",{class:"gsum"},[ic("alert"),vd.summary]));
    var ul=el("ul",{class:"rows"});
    gateItems(p||{opts:null,stages:[],gates:null}).forEach(function(x){var li=el("li",{"data-s":x.s},[ic(GICON[x.s]),el("span",{},[x.t,el("span",{class:"sr",text:", "+GWORD[x.s]})])]);
      if(x.sub)li.appendChild(el("span",{class:"sub",text:x.sub}));ul.appendChild(li)});
    body.appendChild(ul);
    if(p&&p.gates&&!isLook(p)){
      var dcv=vd.db_changed;if(gateTrouble(p)||dcv===true)body.appendChild(el("p",{class:"hint",text:vd.outside?"The database changed outside this run's saves.":(dcv===true?"The database did change during this run.":(dcv===false?"The database was not changed.":"Whether the database changed is not known."))}));
      var ar=attemptRows(p);
      if(ar.length){body.appendChild(el("h4",{text:"Saves recorded, by attempt"}));var al=el("ul",{class:"rows"});
        ar.forEach(function(x){al.appendChild(el("li",{"data-s":x.s},[ic(GICON[x.s]),el("span",{},[x.text,el("span",{class:"sr",text:", "+GWORD[x.s]})])]))});body.appendChild(al)}
      var bk=(p.gates.writes||[]).filter(function(w){return w.backup}).map(function(w){return NAMES[w.stage]+": "+w.backup});
      if(bk.length)body.appendChild(details("t:gate","Technical details",el("pre",{text:"Backups\n"+bk.join("\n")})));
      var ur=(p.gates.unreadable_runs||[]);
      if(ur.length)body.appendChild(el("p",{class:"hint",text:"Could not read: "+ur.join(", ")}))}
    return}
  var s=st.status||{},vr=p&&p.variants,rows=[];
  if(vr&&vr.before!=null)rows.push(["Variants before",fmtInt(vr.before)]);
  if(vr&&vr.after!=null)rows.push(["Variants after",fmtInt(vr.after)]);
  var fs=p&&p.kb_sha1_start,fe=null;((p&&p.stages)||[]).forEach(function(x){if(x.kb_sha1_after&&x.status!=="running")fe=x.kb_sha1_after});      /* a running step keeps a stale one */
  var vd2=(p&&p.verdict)||{},dcf=vd2.db_changed;
  if(fs)rows.push(["Fingerprint",dcf===true&&fe&&fe!==fs?short(fs)+" \u2192 "+short(fe):short(fs)+(dcf===false?" (unchanged)":(st.replay?"":" (end not known)"))]);
  if(rows.length)body.appendChild(dlEl(rows,false));
  var look=isLook(p),c=p&&p.changes;
  if(vd2.outside)body.appendChild(el("p",{class:"hint warnt"},[ic("alert"),"The database changed outside this run's saves."]));
  if(!look&&vd2.nothing_saved==="none"){body.appendChild(el("h4",{text:"Would have changed"}));body.appendChild(el("p",{class:"hint",text:"Nothing was saved, so nothing changed."}))}
  else{
    body.appendChild(el("h4",{text:look?"What would change":"What changed"}));
    var by=(p&&p.saved_by_step)||[];
    if(by.length){var tl=el("ul",{class:"rows plain"});
      by.forEach(function(r){var bits=[];
        if(r.cars>0)bits.push(plural(r.cars,"car")+(r.variants!=null?", "+plural(r.variants,"variant"):""));
        if(r.blanks>0)bits.push(plural(r.blanks,"blank"));
        if(r.entries>0)bits.push(plural(r.entries,r.stage==="reviews"?"review entry":"change",r.stage==="reviews"?"review entries":null));
        if(bits.length)tl.appendChild(el("li",{},[el("span",{text:NAMES[r.stage]+": "+bits.join(", ")+(r.wrote?"":(look?"":" (ready, not saved)"))})]))});
      if(tl.childNodes.length)body.appendChild(tl)}
    if(!body.querySelector("ul.plain")&&!(c&&(c.too_large||(c.rows&&c.rows.length)))){
      var nr=0;((p&&p.gates&&p.gates.writes)||[]).forEach(function(w){nr+=w.rows||0});
      body.appendChild(el("p",{class:"hint",text:nr?plural(nr,"database row")+" written. This run's record does not list them by step.":(dcf===true?"The database changed, but this run did not record what changed.":"This run's record lists no changes.")}))}
    if(c&&c.too_large)body.appendChild(el("p",{class:"hint",text:"The list of changes is too large to show here. Open the full file to read it."}));
    else if(c&&c.rows&&c.rows.length){body.appendChild(el("h4",{text:"Examples"}));
      var cl=el("ul",{class:"rows plain"});c.rows.forEach(function(t){cl.appendChild(el("li",{},[el("span",{text:t})]))});body.appendChild(cl)}
    if(c&&c.file){var l=fileLink(c.file,"Open the full file");l.setAttribute("data-fk","chg");body.appendChild(el("p",{},[l]))}
  }
  var dec=c&&c.decisions;
  if(dec&&dec.rows&&dec.rows.length){body.appendChild(el("h4",{text:"Needs your decision"}));
    body.appendChild(el("p",{class:"hint",text:dec.rows.length<dec.total?"The first "+dec.rows.length+" of "+fmtInt(dec.total)+".":plural(dec.total,"item")+"."}));
    var dl=el("ul",{class:"rows plain"});dec.rows.forEach(function(t){dl.appendChild(el("li",{},[el("span",{text:t})]))});body.appendChild(dl)}
  if(!st.replay){      /* the database as it is today, apart from this run's facts */
    var now=[["Database",kbState()]];if(s.changelog&&s.changelog.date)now.push(["Last written",fmtDate(s.changelog.date)]);now.push(["Fingerprint now",short(s.kb_sha1)]);
    body.appendChild(el("h4",{class:"now",text:"Right now"}));body.appendChild(dlEl(now,false))}
}
$("logd").addEventListener("toggle",function(){if($("logd").open!==st.logWant)st.logUser=$("logd").open});
function renderLog(p){
  var lines=p.log||[],raw=$("rawlines").checked,sig=raw+"|"+lines.length+"|"+(lines[lines.length-1]||"");if(st.sig.log===sig)return;st.sig.log=sig;
  var anchor=p.active?new Date().toISOString():((p.stages.filter(function(s){return s.finished}).map(function(s){return s.finished}).pop())||p.created);
  var L=$("log"),atBottom=L.scrollTop+L.clientHeight>=L.scrollHeight-8;L.textContent="";
  var loc=localizeLog(lines,anchor);
  loc.forEach(function(x,i){if(!(raw||!isJsonLine(lines[i])))return;var d=el("div",{text:x.text||" ",title:x.raw});if(/STOP|FAILED|error|Traceback/.test(x.raw))d.className="bad";L.appendChild(d)});
  if(atBottom)L.scrollTop=L.scrollHeight}
$("rawlines").addEventListener("change",function(){st.sig.log=null;if(st.prog)renderLog(st.prog)});

/* ------------------------------------------------------------ the bottom strip */
function badgeLetters(n){n=String(n||"?").trim();return /^[A-Z]{2,3}$/.test(n)?n:n.charAt(0).toUpperCase()}
function renderOut(p){
  var box=$("out"),cells=p&&p.label?stripCells(p):[],left=p&&p.label&&!st.replay?leftForYou(p):[],sig=JSON.stringify([cells,left]);
  var n=cells.length+(left.length?1:0);
  box.hidden=!n;if(st.sig.out===sig)return;st.sig.out=sig;box.textContent="";
  box.className="out"+(n===2?" two":(n===1?" one":""));
  if(left.length){var ld=el("div",{class:"left"},[el("h3",{text:"Left for you by this run"})]),ll=el("ul",{});
    left.forEach(function(x){var li=el("li");
      var gi={pr:"github",images:"image"}[x.kind==="pr"?"pr":x.step]||"clipboard-check";
      if(x.url){li.appendChild(el("a",{class:"link",href:x.url,target:"_blank",rel:"noopener"},[ic(gi,gi==="github"?"ink":null),x.text]))}
      else{var b=el("button",{class:"link",type:"button"},[ic(gi),x.text]);b.addEventListener("click",function(){pick(x.step)});li.appendChild(b)}
      ll.appendChild(li)});ld.appendChild(ll);box.appendChild(ld)}
  cells.forEach(function(c){
    var d=el("div",{},[el("h3",{text:c.title})]);
    if(c.k==="cars"&&c.makes.length){var w=el("div",{class:"cars"});c.makes.forEach(function(m){var mk=MAKERS[m.make],g=mk?ic(mk[0],mk[1],m.make==="Mahindra"?"wm":""):el("span",{class:"mkb","aria-hidden":"true",text:badgeLetters(m.make)});
      w.appendChild(el("span",{},[g,el("span",{text:m.make+(m.n>1?" × "+m.n:"")})]))});d.appendChild(w)}
    else if(c.sub)d.appendChild(el("p",{text:c.sub}));
    box.appendChild(d)});
}

/* ------------------------------------------------------------ the result bar and the top bar */
function setActs(list){
  var box=$("ract");
  while(box.childNodes.length>list.length)box.removeChild(box.lastChild);
  list.forEach(function(a,i){
    var b=box.childNodes[i];
    if(!b){b=el("button",{type:"button"});b.addEventListener("click",function(ev){if(b._fn)b._fn(ev)});box.appendChild(b)}
    b.className="b"+(a.p?" p":"")+(a.sm?" sm":"");b.disabled=!!a.disabled;b._fn=a.fn;b.textContent="";     /* a button is updated in place, so keyboard focus stays on it */
    if(a.icon)b.appendChild(ic(a.icon));b.appendChild(document.createTextNode(a.text))});
}
function haltCmd(p){return (p.halt&&p.halt.resume)||("./bin/kbpipe update --resume --label "+p.label)}
function copyText(text,b){if(navigator.clipboard)navigator.clipboard.writeText(text).then(function(){setText(b,"Copied")},function(){setText(b,"Copy failed")});else setText(b,"Select and copy")}
function renderRes(p){
  var kind=runKind(p),res=$("res"),sent=$("sentence"),line=$("line"),ico=$("rico"),tone="idle",text="",ln="",icon="clock",acts=[],badge=false;
  var key=kind+"|"+(p&&p.label);
  if(kind==="loading"){text="Checking for runs\u2026"}
  else if(kind==="empty"){text="No runs yet";ln="A look-only run reads the car sites, runs every step on copies and writes nothing.";acts=[{text:"Start a look-only run",fn:function(){openSheet("look")}}]}
  else if(kind==="starting"){tone="run";icon="loader-circle";text="Starting…";ln="Preparing the run. The steps appear in a moment."}
  else if(kind==="replay"){var R=st.replay,at=replayAt(R.plan,R.t),cu=R.plan[at.i];badge=true;tone="run";icon="loader-circle";
    text=cu?NOWV[cu.name]:"Replaying";var rw=R.data.span&&R.data.span.work_seconds;
    ln="Playback, not real time. Final attempt of each step"+(rw!=null?"; the real run took "+fmtSpan(rw):"")+".";
    acts=[{text:R.playing?"Pause":"Continue",icon:R.playing?"pause":"play",fn:replayToggle,sm:1},{text:"Exit",icon:"x",fn:function(){exitReplay(true)},sm:1}]}
  else if(kind==="running"){var rv=resultView(p,"running");tone=rv.tone;text=rv.sentence;ln=rv.line;icon="loader-circle";
    var run=p.stages.filter(function(x){return x.status==="running"})[0];if(run)announce("Step "+run.num+" of "+p.stages.length+": "+(NAMES[run.name]||run.name)+".");
    if(p.stop_requested)ln=(p.inner&&p.inner.stop_scope==="model"?"Stopping after the current model.":"Stopping when this step ends.")}
  else{
    var rv2=resultView(p,kind);tone=rv2.tone;text=rv2.sentence;ln=rv2.line;icon=tone==="ok"?"check":(tone==="bad"?"alert":((p.verdict&&(p.verdict.run==="stopped"||p.verdict.run==="limit"))?"pause":"alert"));
    if(st.replay&&st.replay.ended){badge=true;ln="Playback finished"+(ln?" · "+ln:"");acts=[{text:"Play again",icon:"play",fn:function(){startReplay(st.replay.label,true)},sm:1},{text:"Exit",icon:"x",fn:function(){exitReplay(true)},sm:1}]}
    else if(kind==="halted"){acts=[{text:"Resume",p:1,icon:"rotate-ccw",disabled:busy(),fn:function(){post("/api/resume",{label:p.label})},sm:1},{text:"Copy command",sm:1,fn:function(ev){copyText(haltCmd(p),ev.currentTarget)}}]}
    announce(text+(kind==="halted"&&ln?". "+ln:""))}
  res.setAttribute("data-tone",tone);
  var isig=icon+"|"+tone;if(ico._sig!==isig){ico._sig=isig;ico.textContent="";ico.appendChild(ic(icon,null,tone==="run"?"spin":""));ico.className="rico"+(tone==="run"?" spin":"")}
  var ssig=badge+"|"+text;if(sent._sig!==ssig){sent._sig=ssig;sent.textContent="";if(badge)sent.appendChild(el("span",{class:"rbadge"},[ic("play"),"Playback"]));sent.appendChild(document.createTextNode(text))}
  setText(line,ln);line.hidden=!ln;
  var asig=JSON.stringify([acts.map(function(a){return [a.text,a.disabled,a.icon]}),kind,p&&p.label]);
  if(st.sig.acts!==asig){st.sig.acts=asig;setActs(acts)}
}
function renderTop(){
  var p=cur(),b=$("newrun"),stop=!st.replay&&!!(p&&p.active&&runKind(p)==="running");
  var sig=stop?"stop|"+!!p.stop_requested+"|"+(p.inner&&p.inner.stop_scope):"new|"+st.down+"|"+!!st.replay;
  if(b._sig!==sig){b._sig=sig;b.textContent="";
    if(stop){var model=!!(p.inner&&p.inner.stop_scope==="model");
      b.appendChild(ic("pause"));b.appendChild(el("span",{text:p.stop_requested?"Stop requested":(model?"Stop after this model":"Stop after this step")}));
      b.disabled=!!p.stop_requested;b.setAttribute("data-mode","stop")}
    else{b.appendChild(ic("plus"));b.appendChild(el("span",{id:"newtx",text:"New run"}));b.disabled=st.down||!!st.replay;b.setAttribute("data-mode","new")}}
  $("runpick").disabled=!!st.replay||!st.rows||!st.rows.length;
  var rb=$("replaybtn"),tgt=replayTarget();
  rb.hidden=!tgt;
  if(tgt){setText($("replaytx"),tgt.mine?"Play back":"Play back a past run");
    var off=!!st.replay||busy();rb.disabled=off;rb.title=st.replay?"A playback is going.":(busy()?"A run is going, so playback is off until it finishes.":"Shows how it went. Nothing runs again.")}
  $("quitbtn").disabled=!!st.replay;
}
function replayTarget(){
  var p=st.prog;if(st.replay)return {label:st.replay.label,mine:true};
  if(p&&p.label&&p.replayable)return {label:p.label,mine:true};
  var c=replayChoice(st.rows);return c?{label:c,mine:false}:null;
}
$("newrun").addEventListener("click",function(){if($("newrun").getAttribute("data-mode")==="stop")stopRun();else openSheet()});
function stopRun(){$("newrun").disabled=true;focusCard();api("POST","/api/stop",{}).then(function(r){if(r.status!==200){showErr(r.body.error);announce("Stop failed: "+r.body.error,true)}else announce("Stop requested. Stopping after the current "+((st.prog&&st.prog.inner&&st.prog.inner.stop_scope==="model")?"model":"step")+".",true);pollProgress()},function(){})}
function renderPicker(){
  var sel=$("runpick");
  if(st.replay){var rr=(st.rows||[]).filter(function(r){return r.label===st.replay.label})[0];
    sel.textContent="";sel.appendChild(el("option",{value:st.replay.label,text:(rr?runLabel(rr,fmtDay(rr.created)||rr.label):st.replay.label)+" \u00b7 Playback"}));st.sig.pick=null;return}
  var rows=(st.rows||[]).filter(function(r){return r.kind==="update"});
  var shown=st.viewLabel||(st.prog&&st.prog.label)||(rows[0]&&rows[0].label)||"";
  var sig=JSON.stringify(rows.map(function(r){return [r.label,r.status,r.created,r.verdict&&r.verdict.label]}))+"|"+shown;
  if(st.sig.pick===sig)return;st.sig.pick=sig;sel.textContent="";
  if(!rows.length){sel.appendChild(el("option",{value:"",text:"No runs yet"}));return}
  rows.forEach(function(r){var o=el("option",{value:r.label,text:runLabel(r,fmtStamp(r.created)||r.label)});if(r.label===shown)o.selected=true;sel.appendChild(o)});
  sel.value=shown;
}
function fmtStamp(iso){if(!iso)return "";var d=new Date(iso);if(isNaN(d))return iso;return d.toLocaleDateString([],{day:"numeric",month:"short"})+", "+d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",hour12:false})}
$("runpick").addEventListener("change",function(){var v=$("runpick").value;
  st.viewLabel=v||null;      /* the chosen label is always sent; null only means "follow the active run" */st.pinned=false;st.sig={};st.loaded=false;pollProgress()});

/* ------------------------------------------------------------ render everything */
function render(){
  var p=cur(),v=renderMap(p);
  renderRes(p);renderTop();
  renderSide(p,v);
  renderOut(p);
}

/* ------------------------------------------------------------ replay */
function startReplay(label,again){
  if(st.rpend||(st.replay&&!again))return;
  var prev=again&&st.replay?st.replay.prev:st.viewLabel;
  st.rpend=true;clearTimeout(st.loopT);
  if(again&&st.replay){clearInterval(st.replay.timer);st.replay=null}
  function back(msg){st.rpend=false;if(msg)showErr(msg);st.replay=null;renderPicker();render();schedule()}      /* any failure returns to the normal view and polling */
  api("GET","/api/progress?label="+encodeURIComponent(label)).then(function(r){
    if(r.status!==200||!r.body.stages){back("This run cannot be played back.");return}
    var plan=replayPlan(r.body.stages);
    if(!plan.length){back("This run has no finished steps to play back.");return}
    st.rpend=false;
    st.replay={label:label,data:r.body,plan:plan,t:0,last:Date.now(),playing:true,ended:false,prev:prev,view:null,timer:null};
    st.pinned=false;st.sig={};st.loaded=true;
    renderPicker();tick();st.replay.timer=setInterval(tick,150);announce("Playback started. Sped up, not real time.",true);focusCard()},function(){back("The panel could not be reached, so the playback did not start.")})}
function tick(){
  var R=st.replay;if(!R)return;
  var now=Date.now();if(R.playing)R.t+=now-R.last;R.last=now;
  var rv=replayView(R.data,R.plan,R.t);R.view=rv.p;
  if(rv.ended&&!R.ended){R.ended=true;clearInterval(R.timer);R.timer=null;announce("Playback finished.",true)}
  render();
}
function replayToggle(){var R=st.replay;if(!R||R.ended)return;R.playing=!R.playing;R.last=Date.now();render()}
function exitReplay(refresh){
  var R=st.replay;if(!R)return;clearInterval(R.timer);st.replay=null;st.viewLabel=R.prev||null;st.pinned=false;st.sig={};renderPicker();
  if(refresh)render();
  pollAll().then(schedule,schedule);
}
$("replaybtn").addEventListener("click",function(){var t=replayTarget();if(t&&!st.replay&&!busy())startReplay(t.label)});

/* ------------------------------------------------------------ tabs, dialogs */
var TABS=Array.prototype.slice.call(document.querySelectorAll(".tabs button"));
function setTab(t){if(st.replay&&t==="history")exitReplay(false);
  st.tab=t;$("maphint").hidden=t==="history";TABS.forEach(function(b){var on=b.dataset.tab===t;b.setAttribute("aria-selected",on?"true":"false");b.tabIndex=on?0:-1;$("p-"+b.dataset.tab).hidden=!on});
  if(t==="history")loadHist();if(t==="run"){render();pollProgress()}}
TABS.forEach(function(b,i){b.addEventListener("click",function(){setTab(b.dataset.tab)});
  b.addEventListener("keydown",function(e){var n=TABS.length,j=null;
    if(e.key==="ArrowRight")j=(i+1)%n;else if(e.key==="ArrowLeft")j=(i+n-1)%n;else if(e.key==="Home")j=0;else if(e.key==="End")j=n-1;
    if(j!==null){e.preventDefault();setTab(TABS[j].dataset.tab);TABS[j].focus()}})});
$("howbtn").addEventListener("click",function(){$("how").showModal();$("how-close").focus()});
$("how-close").addEventListener("click",function(){$("how").close()});
$("quitbtn").addEventListener("click",function(){var b=$("quitbtn");
  if(st.quitAt&&Date.now()-st.quitAt<4000){st.quitAt=0;b.textContent="Close panel program";api("POST","/api/quit",{}).then(function(){$("gone").hidden=false},function(){})}
  else{st.quitAt=Date.now();b.textContent="Click again to close it. A run that is going keeps running.";setTimeout(function(){if(Date.now()-st.quitAt>=3900){st.quitAt=0;b.textContent="Close panel program"}},4000)}});

/* the New run sheet */
STAGEDEF.slice(0,12).forEach(function(x){var n=x[0],id="sk-"+n;
  var c=el("input",{type:"checkbox",value:n,id:id});if(n==="preflight")c.setAttribute("aria-describedby","r-pf");
  var box=el("div",{},[el("label",{class:"ck",for:id},[c,x[2]])]);
  if(n==="preflight")box.appendChild(el("p",{class:"risk",id:"r-pf"},[ic("alert"),"Turns off the backup step: the database is not checked as free, and its fingerprint is not noted first."]));
  $("o-skip").appendChild(box)});
function preset(){return document.querySelector("input[name=preset]:checked").value}
function options(){var o={};var m=$("o-max").value.trim();if(m)o.max_models=parseInt(m,10);
  var sk=Array.prototype.filter.call($("o-skip").querySelectorAll("input"),function(c){return c.checked}).map(function(c){return c.value});if(sk.length)o.skip_stages=sk;
  if($("o-nopr").checked)o.no_pr=true;if($("o-noverify").checked)o.no_verify=true;var l=$("o-label").value.trim();if(l)o.label=l;return o}
function fillWhen(){["look","weekly","full"].forEach(function(m){var t=usualTime(st.rows,m),e=$("when-"+m);e.textContent=t;e.hidden=!t})}
function openSheet(p){
  var r=document.querySelector("input[name=preset][value="+(p||"look")+"]");r.checked=true;
  $("o-max").value="";$("o-label").value="";$("o-nopr").checked=false;$("o-noverify").checked=false;
  Array.prototype.forEach.call($("o-skip").querySelectorAll("input"),function(c){c.checked=false});
  st.sheetErr="";fillWhen();refreshGo();$("sheet").showModal();r.focus()}
$("sheet-no").addEventListener("click",function(){$("sheet").close()});
function refreshGo(){
  var pr=preset(),w=pr!=="look",g=$("go");
  g.className="b p "+(w?"warnb":"calm");g.textContent="";
  g.appendChild(ic(w?"alert":"eye"));g.appendChild(document.createTextNode(w?"Start: writes the database":"Start look-only run"));
  var s=st.status,why="";
  if(s){if(s.lock||s.child_alive)why="A run is going ("+((s.lock&&s.lock.label)||"started from this panel")+"). Wait for it or stop it from the Pipeline view.";
    else if(s.kb_busy)why="The database is busy: "+s.kb_busy}
  g.disabled=!!why||!s;$("why").textContent=why||st.sheetErr||""}
document.querySelectorAll("input[name=preset]").forEach(function(r){r.addEventListener("change",function(){st.sheetErr="";refreshGo()})});

/* starting, stopping, resuming */
function post(path,body){showErr("");st.sheetErr="";return api("POST",path,body).then(function(r){
  if(r.status===428){confirmDialog(path,body,r.body);return}
  if(r.status!==200){var m=r.body.error||("Request failed ("+r.status+")");showErr(m);if($("sheet").open){st.sheetErr=m;refreshGo()}return}   /* the open sheet covers the banner */
  if($("sheet").open)$("sheet").close();
  var what=path==="/api/start"?"Run started":(path==="/api/resume"?"Resuming":"Redoing the export");
  var so=null;if(path==="/api/start"){var pr=body.preset,o=body.options||{};so={quick:pr!=="full",no_write:pr==="look",skip_stages:o.skip_stages||[]}}
  st.viewLabel=null;st.pinned=false;st.starting={label:r.body.label||null,prev:st.prog&&st.prog.label,at:Date.now(),opts:so};st.sig={};setTab("run");render();announce(what+". Starting…",true);focusCard();pollAll()},function(){})}
function confirmDialog(path,body,info){
  $("dlg-db").textContent=info.db_path||"unknown";$("dlg-cmd").textContent=info.command;$("dlg-sha").textContent=info.kb_sha1||"unknown";
  var ul=$("dlg-may");ul.textContent="";(info.may_do||[]).forEach(function(t){ul.appendChild(el("li",{text:t}))});
  st.pending={path:path,body:body};$("dlg").showModal();$("dlg-no").focus()}
$("dlg-no").addEventListener("click",function(){st.pending=null;$("dlg").close()});
$("dlg-yes").addEventListener("click",function(){var p=st.pending;st.pending=null;$("dlg").close();if(p){p.body.confirm=true;post(p.path,p.body)}});
$("go").addEventListener("click",function(){post("/api/start",{preset:preset(),options:options()})});

/* ------------------------------------------------------------ history */
function renderHist(){
  var body=st.rows?{rows:st.rows,summary:st.histSum}:null;if(!body)return;
  var h=$("hist");h.textContent="";var rows=body.rows||[];
  var hs=$("histsum"),sm=histSummary(body.summary);hs.hidden=!sm;hs.textContent=sm;
  if(!rows.length){h.appendChild(el("p",{class:"empty",text:"No updates yet. Start one with New run."}));return}
  var t=el("table",{},[el("caption",{class:"sr",text:"Past updates and runs, newest first"}),el("thead",{},[el("tr",{},["When","Mode","Result","Time","Database","Steps","Playback"].map(function(x){return el("th",{scope:"col",text:x})}))])]);var tb=el("tbody");
  rows.forEach(function(x){
    var first;
    if(x.kind==="update"){first=el("button",{class:"link",type:"button",text:fmtDateTime(x.created)||x.label});first.addEventListener("click",function(){openUpdate(x.label)})}
    else first=x.summary?fileLink(x.summary,fmtDateTime(x.created)||x.label):document.createTextNode(fmtDateTime(x.created)||x.label);
    var sub=x.kind==="update"?"":(x.sub_run?"sub-run; its update is gone":"");
    var dcx=x.verdict?x.verdict.db_changed:null,kbw=dcx===true?"changed":(dcx===false?"unchanged":(x.kb_start?"not known":"")),
      kbc=dcx===true&&x.kb_start&&x.kb_end?short(x.kb_start)+" \u2192 "+short(x.kb_end):(x.kb_start?short(x.kb_start):"");
    var kbt=el("td",{"data-l":"Database"},[el("div",{text:kbw}),el("code",{class:"mut",text:kbc})]);
    var res=el("td",{"data-tone":histTone(x),"data-l":"Result"},[el("span",{text:histResult(x)})]);
    var did=histDid(x),chip=histChip(x);
    if(did)res.appendChild(el("div",{class:"did",text:did}));
    if(chip)res.appendChild(el("div",{class:"chips"},[el("span",{class:"chip",text:chip})]));
    var gridCell=el("td",{"data-l":"Steps"});
    if(x.grid){var g=el("span",{class:"grid"});x.grid.forEach(function(c){var k=c.status||"pending";
      if(k==="running"&&x.verdict&&x.verdict.run==="ended")k="ended";
      var nm=NAMES[c.name]||c.name,w=VWORD[k]||k;
      g.appendChild(el("span",{class:"sq","data-s":k,title:c.num+". "+nm+": "+w},[ic({done:"check",failed:"alert",stopped:"pause",stopped_on_limit:"pause",skipped:"circle-minus",running:"loader-circle",ended:"alert"}[k]||"clock"),el("span",{class:"sr",text:nm+" "+w+". "})]))});gridCell.appendChild(g)}
    var rp=el("td",{"data-l":"Playback"});
    if(x.replayable){var rb=el("button",{class:"b sm nowrap",type:"button",title:"Shows how it went. Nothing runs again."},[ic("play"),"Play back"]);rb.setAttribute("aria-label","Play back "+(fmtDateTime(x.created)||x.label));rb.addEventListener("click",function(){setTab("run");startReplay(x.label)});rp.appendChild(rb)}
    var du=histDur(x),dcell=el("td",{class:"nw","data-l":"Time"},[el("div",{text:du.main})]);if(du.sub)dcell.appendChild(el("div",{class:"mut",text:du.sub}));
    tb.appendChild(el("tr",{},[el("td",{class:"when"},[first,el("div",{class:"hint",text:x.label+(sub?" \u00b7 "+sub:"")})]),el("td",{class:"nw","data-l":"Mode",text:x.mode_word||x.mode}),res,dcell,kbt,gridCell,rp]))});
  t.appendChild(tb);h.appendChild(el("div",{class:"tablewrap",tabindex:"0",role:"region","aria-label":"History table"},[t]))}
function pollHist(){st.histAt=Date.now();return api("GET","/api/history").then(function(r){if(st.replay)return;st.rows=r.body.rows||[];st.histSum=r.body.summary;renderPicker();renderTop();if(st.tab==="history")renderHist()},function(){})}
function loadHist(){return pollHist()}
function openUpdate(label){st.viewLabel=label;st.pinned=false;st.sig={};st.loaded=false;setTab("run")}

/* ------------------------------------------------------------ header facts and polling */
function niceModel(m){m=String(m||"");if(/gemini.*flash-lite/i.test(m))return "Gemini Flash Lite";if(/gemini.*flash/i.test(m))return "Gemini Flash";if(/gemini/i.test(m))return "Gemini";return m}
function renderStatus(){var s=st.status;if(!s)return;var run=s.active_label||(s.lock&&s.lock.label)||(s.child_alive&&s.latest_label)||null;
  var act=!!(s.lock||s.child_alive);
  document.title=(act?"Run going: "+(run||"started from this panel")+" · ":"")+"CarRec data pipeline";
  var l=s.llm,tx;
  if(l===null)tx="AI quota today: not tracked.";
  else{var u=l.filter(function(x){return x.used>0}).map(function(x){return niceModel(x.model||x.backend)+" "+fmtInt(x.used)+(x.limit?" of "+fmtInt(x.limit):"")+" calls"});tx=u.length?"AI quota today: "+u.join(", ")+".":"AI quota today: none used yet."}
  setText($("llm"),tx);
  if(st.wasActive&&!act){st.histAt=0}
  st.wasActive=act;refreshGo();if(!st.replay)render()}
function pollStatus(){return api("GET","/api/status").then(function(r){if(st.replay)return;st.status=r.body;renderStatus()},function(){})}
function pollProgress(){var seq=++st.pseq,want=st.viewLabel||null,path="/api/progress"+(want?"?label="+encodeURIComponent(want):"");
  return api("GET",path).then(function(r){
    if(st.replay||seq!==st.pseq||(st.viewLabel||null)!==want)return;       /* a reply to a question that is no longer the one being asked */
    if(r.status===200){st.prog=r.body;st.loaded=true;renderPicker();render()}else if(r.status===404&&st.viewLabel){st.viewLabel=null;st.loaded=false}},function(){})}
function pollAll(){return pollStatus().then(pollProgress).then(function(){return Date.now()-st.histAt>30000?pollHist():null})}
function schedule(){clearTimeout(st.loopT);if(st.replay)return;st.loopT=setTimeout(loop,busy()?2000:10000)}
function loop(){if(st.replay)return;pollAll().then(schedule,function(){clearTimeout(st.loopT);st.loopT=setTimeout(loop,10000)})}
buildMap();render();loop();refreshGo();
})();
