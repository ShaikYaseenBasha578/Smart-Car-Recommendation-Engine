/* Pure helpers: no DOM, no network. The tests run this block under node. */
var NOWV={preflight:"Making a backup",specs:"Reading new cars and specs",brochures:"Reading maker brochures",reviews:"Collecting review scores",
  text:"Writing review notes",saved:"Reading the pages you saved",audit:"Auditing what changed",export:"Exporting to the app",checks:"Running the app's checks",
  pages:"Updating the project pages",pr:"Preparing the pull request",images:"Looking for photos",summary:"Writing the report"};
/* what the map calls each step, what it does in one plain sentence, which icon it has */
var NAMES={preflight:"Backup",specs:"New cars",brochures:"Brochures",reviews:"Review scores",text:"Review notes",saved:"Saved pages",audit:"Audit",
  export:"Export to app",checks:"App tests",pages:"Project pages",pr:"Pull request",images:"Photos",summary:"Report",gate:"Safety gate",db:"Database"};
var FULLNAME={specs:"New cars and specs"};
var PLAIN={preflight:"Makes sure nothing else is using the database, then makes a backup.",specs:"Finds new cars, prices and specs on two car sites.",
  brochures:"Fills missing specs from the makers' own brochures.",reviews:"Collects expert scores and owner ratings.",text:"Turns long reviews into short notes.",
  saved:"Reads forum pages you saved by hand.",audit:"Checks a sample of the saved data against its source.",export:"Copies the checked data into the recommender app.",
  checks:"Runs the app's own tests so the new data does not break it.",pages:"Puts the new numbers on the project's web pages.",
  pr:"Sends the update to GitHub for you to review. It is never merged by itself.",images:"Looks for car photos in brochures already on this computer.",
  summary:"Writes one page that sums up the run.",gate:"Protects the database. Every save from the first steps has to pass it.",db:"The car database that the app's data comes from."};
var ICONS={preflight:"database",specs:"car",brochures:"file-text",reviews:"star",text:"message-square-text",saved:"bookmark",audit:"scale",export:"share",
  checks:"pytest",pages:"file-chart-column-increasing",pr:"github",images:"image",summary:"clipboard-check",gate:"shield-check",db:"sqlite"};
var KBSTAGES=["specs","brochures","reviews","text","saved"];
var TOOLS={gemini:["googlegemini","Gemini","gem"],groq:["cpu","Groq",""],claude:["claude","Claude","cla"],pytest:["pytest","pytest","pyt"],github:["github","GitHub","ink"],sqlite:["sqlite","SQLite","sql"]};
var MAKERS={"Hyundai":["hyundai","hyu"],"Kia":["kia","kia"],"Mahindra":["mahindra","mah"],"Maruti Suzuki":["suzuki","suz"],"Tata":["tata","tat"]};
var VCLASS={ended:"stop",pending:"wait",running:"run",done:"done",failed:"bad",stopped:"stop",stopped_on_limit:"stop",skipped:"skip"};
var VWORD={ended:"ended unexpectedly",pending:"waiting",running:"running",done:"done",failed:"failed",stopped:"you stopped here",stopped_on_limit:"paused, AI quota",skipped:"not in this run"};
function pad2(n){return (n<10?"0":"")+n}
/* "HH:MM:SS rest" (UTC) -> local time. The date comes from anchorIso: the last line is the newest, and a time that is later than the
   line after it belongs to the day before. Lines without a leading time are returned unchanged. Returns [{text, raw}]. */
function localizeLog(lines,anchorIso){
  var a=new Date(anchorIso);
  var out=lines.map(function(t){return {text:t,raw:t}});
  if(isNaN(a))return out;
  var day=Date.UTC(a.getUTCFullYear(),a.getUTCMonth(),a.getUTCDate()),next=null,lastIdx=-1;
  for(var i=lines.length-1;i>=0;i--){
    var m=/^(\d\d):(\d\d):(\d\d)(?=\s|$)(.*)$/.exec(lines[i]);if(!m)continue;
    var s=(+m[1])*3600+(+m[2])*60+(+m[3]);
    if(lastIdx<0){if(s>a.getUTCHours()*3600+a.getUTCMinutes()*60+a.getUTCSeconds()+300)day-=86400000}
    else if(s>next)day-=86400000;
    next=s;lastIdx=i;
    var d=new Date(day+s*1000);
    out[i].text=pad2(d.getHours())+":"+pad2(d.getMinutes())+":"+pad2(d.getSeconds())+m[4];
  }
  return out;
}
/* A log line whose message is a JSON blob: "HH:MM:SS [tag] {..." or "[...", or a bare "{...". A bare "[ 2 specs ] ..." runner line stays. */
function isJsonLine(t){
  var m=/^\d\d:\d\d:\d\d \[[^\]]*\] (.*)$/.exec(t);
  if(m)return /^[\[{]/.test(m[1].trim());
  return /^\s*\{/.test(t);
}
function visibleLog(lines,showRaw){return showRaw?lines:lines.filter(function(t){return !isJsonLine(t)})}
function fmtEta(sec){
  if(sec==null||!isFinite(sec)||sec<=0)return "";
  var m=Math.max(1,Math.round(sec/60));
  if(m<60)return "about "+m+" min left";
  var h=Math.floor(m/60),r=m%60;return "about "+h+" h"+(r?" "+r+" min":"")+" left";
}
function fmtDur(s){if(s==null)return "";s=Math.round(s);if(s<60)return s+" s";var m=Math.floor(s/60);if(m<60)return m+" min "+(s%60)+" s";return Math.floor(m/60)+" h "+(m%60)+" min"}
/* a span for the result bar: "45 s", "20 min", "2 h 5 min", "3 days"; unknown gives "" */
function fmtSpan(s){
  if(s==null||!isFinite(s))return "";
  if(s<1)return "under 1 s";
  if(s<60)return Math.round(s)+" s";
  if(s<3600)return Math.round(s/60)+" min";
  if(s<86400){var m=Math.round(s/60),h=Math.floor(m/60),r=m%60;return h+" h"+(r?" "+r+" min":"")}
  var d=Math.round(s/86400);return d+(d===1?" day":" days");
}
/* a short span for tables: "45 s", "17 min", "6 h", "3 days"; unknown gives "" */
function fmtBrief(s){
  if(s==null||!isFinite(s))return "";
  if(s<1)return "<1 s";
  if(s<60)return Math.round(s)+" s";
  if(s<3600)return Math.round(s/60)+" min";
  if(s<86400)return Math.round(s/3600)+" h";
  var d=Math.round(s/86400);return d+(d===1?" day":" days");
}
/* the one sentence of the run card */
function nowSentence(p){
  var i=p&&p.inner;if(!i)return "";
  var v=NOWV[i.stage]||("Running "+i.stage),look=isLook(p);
  if(i.phase==="gates")return look?"Running the safety gates on a copy; nothing is written.":"Running the safety gates before writing.";
  if(i.phase==="verify"&&i.vtotal)return (i.stage==="audit"?"Checking the saved data: ":"Checking changed numbers with AI: ")+i.vdone+" of "+i.vtotal+".";
  if(i.total)return v+": model "+i.done+" of "+i.total+(i.current?" ("+i.current+")":"")+".";
  if(i.done)return v+": model "+i.done+(i.current?" ("+i.current+")":"")+".";
  return v+(i.elapsed!=null?" (running for "+fmtDur(i.elapsed)+")":"")+".";
}
/* stages the run will skip by the owner's choice, from its options (a --no-pr run still runs stage 11) */
function plannedSkips(o){
  var out=[];if(!o)return out;
  var sk=o.skip_stages;if(typeof sk==="string")sk=[sk];
  (sk||[]).forEach(function(x){String(x).split(",").forEach(function(n){n=n.trim();if(n&&out.indexOf(n)<0)out.push(n)})});
  if(o.quick)["brochures","text","saved"].forEach(function(n){if(out.indexOf(n)<0)out.push(n)});
  return out;
}
/* "Look only · stopped by you ..." -> "Stopped by you ..." (the mode has its own badge) */
function plainOutcome(s){
  var t=String(s||"").replace(/^Look only \u00b7 /,"");
  return t.charAt(0).toUpperCase()+t.slice(1);
}
function fmtInt(n){if(n==null||!isFinite(n))return "\u2014";return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g,",")}
function plural(n,one,many){return fmtInt(n)+" "+(n===1?one:(many||one+"s"))}
function short(h){return h?String(h).slice(0,8):"unknown"}
/* the summary line of the History view */
function histSummary(s){
  if(!s)return "";
  var t=s.runs+(s.runs===1?" run":" runs")+" \u00b7 "+s.wrote+" changed the database \u00b7 "+s.failed_writes+(s.failed_writes===1?" save reported an error":" saves reported an error");
  if(s.unknown)t+=" \u00b7 "+s.unknown+(s.unknown===1?" record":" records")+" could not be read";
  if(s.writes>0&&s.failed_writes===0&&s.all_verified)t+=" \u00b7 every write verified";
  return t;
}
/* ---- the map: states, tile texts, hubs */
function stageState(s,halt,planned,ended){
  if(ended&&s.status==="running")return "ended";
  if(halt&&halt.stage===s.name&&halt.kind==="stopped_by_owner"&&s.status==="pending")return "stopped";
  if(s.status==="pending"&&planned.indexOf(s.name)>=0)return "skipped";
  return s.status;
}
/* what a running step is doing, in a few words; "" when the log says nothing yet */
function runText(name,i,look){
  if(!i||i.stage!==name)return "";
  if(i.phase==="gates")return look?"Checking a copy":"Saving";
  if(i.phase==="verify"&&i.vtotal)return name==="audit"?i.vdone+" of "+i.vtotal+" checked":"Checking "+i.vdone+" of "+i.vtotal;
  if(i.total&&i.done!=null)return i.done+" of "+i.total+(name==="specs"?" cars":" models");
  if(i.done)return i.done+(i.done===1?" model":" models")+" so far";
  return "";
}
/* the share of a running step that is done, or null when it is not known (no bar then) */
function runFrac(name,i){
  if(!i||i.stage!==name)return null;
  if(i.phase==="verify"&&i.vtotal)return Math.min(1,i.vdone/i.vtotal);
  if((i.phase==null||i.phase==="models")&&i.total&&i.done!=null)return Math.min(1,i.done/i.total);
  return null;
}
function tileNote(s,k,inner,look){
  if(k==="skipped")return "Not in this run";
  if(k==="pending")return "Waiting";
  if(k==="ended")return "Ended unexpectedly";
  if(k==="stopped")return "You stopped here";
  if(k==="stopped_on_limit")return "Paused: AI quota";
  if(k==="failed")return "Failed";
  if(k==="running")return runText(s.name,inner,look)||"Working";
  return s.tile||"Done";
}
function tileAria(name,k,note){
  var extra=(k==="done"||k==="running")&&note&&note!=="Done"&&note!=="Working"?", "+note:"";
  return (FULLNAME[name]||NAMES[name]||name)+", "+VWORD[k]+extra;
}
/* the gate and the database hub tiles: {k: done|run|wait|neu|stop|bad, note}, all read from the server verdict.
   ctx.saving: a step is writing right now. */
function hubViews(p,ctx){
  var v=(p&&p.verdict)||{},look=isLook(p),g=(p&&p.gates)||{},W=g.writes||[],dc=v.db_changed!==undefined?v.db_changed:null;
  var vr=p&&p.variants,num=vr?(vr.after!=null?vr.after:vr.before):null,saving=!!(ctx&&ctx.saving),fin=!!(ctx&&ctx.finished);
  var tot=num!=null?fmtInt(num)+" variants in total":null,gate,db;
  if(look){gate={k:"neu",note:"Look only"};db={k:"neu",note:"Not changed"}}
  else if(saving){gate={k:"run",note:"Saving"};db={k:"run",note:"Saving"}}      /* a retry is saving now, whatever an earlier attempt said */
  else if(v.saves==="error"){
    if(dc===true){gate={k:"warn",note:"Error recorded"};db={k:"warn",note:"Changed"}}
    else if(dc===false){gate={k:"bad",note:"Save failed"};db={k:"neu",note:"Not changed"}}
    else{gate={k:"bad",note:"Save failed"};db={k:"warn",note:"Change not known"}}}
  else if(v.saves==="unreadable"){gate={k:"warn",note:"Check record"};db={k:dc===true?"warn":"neu",note:dc===true?"Changed":(dc===false?"Not changed":"Not known")}}
  else if(v.outside){gate={k:"neu",note:"No save by this run"};db={k:"warn",note:"Changed outside this run"}}
  else if(W.length&&v.saves==="ok"){gate={k:"done",note:"Passed"};db={k:"done",note:tot||"Saved"}}
  else if(fin&&dc===true){gate={k:"warn",note:"No save record"};db={k:"done",note:tot||"Changed"}}
  else if(fin&&dc===false){gate={k:"neu",note:"No save needed"};db={k:"neu",note:"Not changed"}}
  else if(fin){gate={k:"neu",note:"Not known"};db={k:"neu",note:"Not known"}}
  else{gate={k:"wait",note:"Waiting"};db={k:"wait",note:"Waiting"}}
  return {gate:gate,db:db};
}
/* true when the gate or the database hub is in a state the owner must look at */
function gateTrouble(p){
  var v=(p&&p.verdict)||{};
  return v.saves==="error"||v.saves==="unreadable"||!!v.outside;
}
/* ---- the result bar: tone, one sentence, one line. kind: finished | halted | running */
function shortWhy(t,n){
  t=String(t||"").replace(/\s+/g," ").trim();n=n||140;
  t=t.replace(/(?:\/[^\s\/`'"]+){2,}/g,function(m){return m.slice(m.lastIndexOf("/")+1)}).replace(/^[a-z]/,function(c){return c.toUpperCase()});
  if(t.length<=n)return t;
  var c=t.slice(0,n),i=c.lastIndexOf(" ");return (i>0?c.slice(0,i):c).replace(/[ ,.;:]+$/,"")+"\u2026";
}
function stageByName(p,n){var r=null;((p&&p.stages)||[]).forEach(function(s){if(s.name===n)r=s});return r}
function auditSummary(p){
  var a=stageByName(p,"audit");
  if(!a||a.status==="skipped"||(a.status==="pending"))return {state:"none"};
  if(a.status!=="done"||!a.counts||!a.counts.n)return {state:"unknown"};
  return {state:"done",n:a.counts.n,match:a.counts.match,mismatch:a.counts.mismatch,unchecked:a.counts.unchecked};
}
function workLine(p){
  var sp=p&&p.span,out=[];if(!sp)return "";
  if(sp.work_seconds!=null)out.push(fmtSpan(sp.work_seconds)+" of work");
  if(sp.resumes>0&&sp.wall_seconds!=null&&sp.work_seconds!=null&&sp.wall_seconds>2*sp.work_seconds)
    out.push("resumed "+sp.resumes+(sp.resumes===1?" time":" times")+", finished "+fmtSpan(sp.wall_seconds)+" after it started");
  return out.join("; ");
}
/* a look-only run: the server says so (a run that wrote and was resumed look-only is not one) */
function isLook(p){return p&&p.verdict&&p.verdict.look!==undefined?!!p.verdict.look:!!(p&&p.opts&&p.opts.no_write)}
function confirmWords(ac){return ac&&ac.match>0?"could only confirm "+fmtInt(ac.match)+" of "+fmtInt(ac.n)+" values":"could not verify any value"}
function stepName(p,n){var s=n?stageByName(p,n):null;return s?(NAMES[s.name]||s.short):"a step"}
function keptLine(v){return v.nothing_saved==="none"?"Nothing was saved":(v.nothing_saved==="kept"?"Saved steps are kept":"Whether anything was saved is not known")}
/* the reason a failed step gives and the remedy it names (the part after "then", "Commit or stash them", "Resume with ..."): {why, todo} */
function whyParts(t){
  t=String(t||"").replace(/\s+/g," ").trim();
  var m=/^(.*?[.;])\s+((?:Commit|Run|Fix|Open|Add|Check|Set|Free|Wait|Try|Resume|Re-run|Restart)\b.*)$/.exec(t);
  if(m)return {why:m[1].replace(/[;]$/,"."),todo:m[2]};
  return {why:t,todo:""};
}
/* the result bar: tone, one sentence, one line, all from the server's verdict. kind: finished | halted | running */
function resultView(p,kind){
  var v=p.verdict||{},look=isLook(p),g=p.gates||{},sum=p.summary_info||{};
  if(kind==="running"){
    var run=null;p.stages.forEach(function(s){if(s.status==="running")run=s});
    var i=p.inner,bits=[];
    if(run)bits.push("Step "+run.num+" of "+p.stages.length);
    if(i&&i.elapsed!=null)bits.push(fmtSpan(i.elapsed)+" so far");
    var eta=i&&fmtEta(i.eta_seconds);if(eta)bits.push(eta);
    return {tone:"run",sentence:nowSentence(p)||"Starting\u2026",line:bits.join(" \u00b7 ")};
  }
  var nm=stepName(p,v.at),kept=keptLine(v);
  if(v.run==="ended")return {tone:"warn",sentence:"The run ended unexpectedly during "+nm,line:kept+". Resume runs the steps that are not done."};
  if(v.run==="stopped"){
    var stg=v.at?stageByName(p,v.at):null,during=stg&&stg.status==="stopped";
    return {tone:"warn",sentence:"You stopped this run "+(during?"during ":"before ")+nm,line:kept};
  }
  if(v.run==="limit")return {tone:"warn",sentence:"Paused: the AI quota ran out",line:"Resume runs "+nm+" again once the limit has reset."};
  if(v.run==="failed"){
    var h=p.halt||{},st=v.at?stageByName(p,v.at):null,why=h.why||(st&&st.result)||"",wp=whyParts(why);
    return {tone:"bad",sentence:nm+" failed",line:wp.todo?shortWhy(wp.why,70)+" "+shortWhy(wp.todo,110):shortWhy(why),why:wp.why,todo:wp.todo};
  }
  if(v.run==="unfinished")return {tone:"warn",sentence:plainOutcome(sum.outcome||"The run did not finish."),line:"The run did not finish. Resume runs the steps that are not done."};
  var line=workLine(p),dc=v.db_changed,au=v.audit,ac=v.audit_counts||{};
  if(v.saves==="error"&&!look){
    if(dc===true)return {tone:"warn",sentence:"Run finished, but a save reported an error",line:"The database did change. Open Safety gate to see what was recorded."};
    if(dc===false)return {tone:"bad",sentence:"A save failed",line:"The database was not changed."};
    return {tone:"bad",sentence:"A save failed",line:"Whether the database changed is not known."};
  }
  if(v.saves==="unreadable"&&!look)return {tone:"warn",sentence:"Run finished, but a save record could not be read",line:"Open Safety gate to see which one."};
  if(v.outside)return {tone:"warn",sentence:"The database changed outside this run's saves",line:"This run made no save of its own. Open Database to see what is known."};
  if(look){
    if(au==="wrong")return {tone:"warn",sentence:"Look-only run finished; the audit found "+plural(ac.mismatch,"wrong value"),line:line};
    if(au==="unverified")return {tone:"warn",sentence:"Look-only run finished, but the check "+confirmWords(ac),line:line};
    return {tone:"ok",sentence:"Look-only run finished. Nothing was saved.",line:line};
  }
  if(au==="wrong")return {tone:"warn",sentence:"Run finished; the audit found "+plural(ac.mismatch,"wrong value"),line:plural(ac.mismatch,"value")+" did not match its source."+(line?" "+line:"")};
  if(au==="unverified")return {tone:"warn",sentence:"Run finished, but the check "+confirmWords(ac),line:line};
  if(v.nothing_saved==="none")return {tone:"ok",sentence:"Run finished. Nothing needed saving.",line:line};
  if(dc===false)return {tone:"ok",sentence:"Run finished. Everything was already in the database.",line:line};
  if(dc!==true)return {tone:"ok",sentence:"Run finished.",line:(line?line+"; ":"")+kept};
  var added=p.cars&&p.cars.total;
  var base=added?plural(added,"new car")+" added":"Database updated";
  var checked=au==="ok";
  var pr=sum.pr_url&&/^https:\/\//.test(sum.pr_url);
  var s=base+(checked?", sample check passed":"")+(pr?", pull request opened":"");
  if(au==="none")line=(line?line+"; ":"")+"not audited";
  else if(au==="unknown")line=(line?line+"; ":"")+"audit result unknown";
  var rd=p.totals&&p.totals.ready;if(rd>0)line=(line?line+"; ":"")+plural(rd,"value")+" were ready but not saved";
  return {tone:"ok",sentence:s,line:line};
}
/* ---- the step panel: the gate checklist (failures before success), copied from v3 */
function gateItems(p){
  var look=isLook(p),g=p.gates||{},by={};p.stages.forEach(function(s){by[s.name]=s});
  var pf=by.preflight||{},items=[];
  function it(s,t,sub){items.push({s:s,t:t,sub:sub})}
  var pfs=pf.status,planned=plannedSkips(p.opts);
  if(planned.indexOf("preflight")>=0)it("na","Database free and locked for this run","skipped by you");
  else it(pfs==="done"?"ok":(pfs==="running"?"run":(pfs==="failed"?"bad":"wait")),"Database free and locked for this run","");
  var last=function(x){return x.final!==false};      /* an earlier attempt's error is a record, not the state of the step */
  var W=(g.writes||[]).filter(last),F=(g.failures||[]).filter(last),allSha=W.length>0&&W.every(function(w){return w.sha1_after});
  var U=g.unreadable||[],unk="could not read run record ("+U.map(function(n){return NAMES[n]||n}).join(", ")+")";
  if(look)it("na","Backup taken","not needed: look only");
  else if(U.length&&!F.length)it("unk","Backup taken",unk);
  else if(F.length)it("bad","Backup taken","no backup record for "+(NAMES[F[0].stage]||F[0].stage));
  else if(W.length&&W.every(function(w){return w.backup}))it("ok","Backup taken",W.length+" of "+W.length+(W.length===1?" save":" saves"));
  else it("wait","Backup taken","");
  it(p.kb_sha1_start?"ok":"wait","Fingerprint noted",p.kb_sha1_start?short(p.kb_sha1_start):"");
  var v=g.verify,nv=p.opts&&p.opts.no_verify,ub=g.unverified_batches||0;
  if(U.length&&!ub)it("unk","Numbers cross-checked",unk);
  else if(ub>0)it("bad","Numbers cross-checked","not run: AI quota ran out ("+ub+(ub===1?" batch":" batches")+")"+(v&&v.n?"; "+v.match+" of "+v.n+" agreed in the others":""));
  else if(nv)it("na","Numbers cross-checked","skipped by you");
  else if(v&&v.n>0)it("ok","Numbers cross-checked",v.match+" of "+v.n+" agreed");
  else if(by.specs&&(by.specs.status==="done"||by.specs.status==="skipped"))it("na","Numbers cross-checked","no changed numbers needed re-checking in this run");
  else it("wait","Numbers cross-checked","");
  if(look){it("na","One transaction","not needed: look only");it("na","Fingerprint re-verified","not needed: look only")}
  else if(F.length){it("bad","One transaction",g.write_failed||"a write failed");it("bad","Fingerprint re-verified",g.write_failed||"a write failed")}
  else if(U.length){it("unk","One transaction",unk);it("unk","Fingerprint re-verified",unk)}
  else{
    if(allSha)it("ok","One transaction",W.reduce(function(a,w){return a+(w.rows||0)},0)+" rows written");else it("wait","One transaction","");
    var okv=allSha&&W.every(function(w){return w.integrity_check==="ok"&&w.prod_equals_staging});
    if(okv){var w0=W[W.length-1];it("ok","Fingerprint re-verified",short(w0.sha1_before)+" \u2192 "+short(w0.sha1_after)+" \u00b7 integrity ok")}
    else if(allSha)it("bad","Fingerprint re-verified","the after-write checks did not all pass");
    else it("wait","Fingerprint re-verified","")}
  return items}
function plainWarn(t){var m=/^app_repo (\S+) is not a git checkout; stages 8-11 will fail$/.exec(t);
  if(m)return {text:"The app folder isn't a git checkout, so Export, App tests, Project pages and Pull request will fail.",path:m[1]};
  var q=/(\/[\w.@+~-]+){2,}/.exec(t);return {text:t,path:q?q[0]:null}}
/* ---- the bottom strip: [{k, title, sub}] with a cell left out when its numbers are unknown */
function stripCells(p){
  var cells=[],v=p.verdict||{},look=isLook(p),c=p.cars,t=p.totals||{},F=(p.gates&&p.gates.failures)||[];
  if(!look&&v.db_changed===false){c=null;t={}}     /* nothing was saved, so nothing is shown as added or filled */
  if(c&&c.total&&!look)cells.push({k:"cars",title:plural(c.total,"new car")+(c.variants!=null?", "+plural(c.variants,"variant"):""),makes:c.makes||[]});
  else if(look){var sp=stageByName(p,"specs"),f=sp&&sp.status==="done"?(sp.facts||[]).filter(function(x){return x[0]==="New cars found"})[0]:null;
    if(f)cells.push({k:"found",title:f[1]+(f[1]==="1"?" new car":" new cars")+" found",sub:"Look only: not added"})}
  var fill=look?t.ready:t.filled,chg=look?t.ready_changed:t.changed;
  if(fill>0){
    var by=(p.saved_by_step||[]).filter(function(r){return r.wrote&&r.blanks>0}),src=by.map(function(r){return fmtInt(r.blanks)+" from "+(r.stage==="brochures"?"brochures":"car sites")}).join(", ");
    if(look)cells.push({k:"blanks",title:plural(fill,"blank")+" would be filled",sub:chg===0?"No existing value would be changed":(chg>0?plural(chg,"value")+" would change":"")});
    else cells.push({k:"blanks",title:plural(fill,"blank")+" filled",sub:(by.length>1?src+". ":"")+(F.length?"A save reported an error":(chg===0?"No existing value was changed":(chg>0?plural(chg,"value")+" changed":"")))});
  }
  if(!look&&t.ready>0)cells.push({k:"ready",title:plural(t.ready,"value")+" were ready but not saved",sub:""});
  var a=auditSummary(p),run=null;p.stages.forEach(function(s){if(s.status==="running"&&s.name==="audit")run=s});
  if(a.state==="done"){
    var bits=[];if(a.mismatch===0)bits.push("None wrong");else if(a.mismatch>0)bits.push(plural(a.mismatch,"value")+" wrong");
    if(a.unchecked>0)bits.push(plural(a.unchecked,"value")+" could not be checked");
    cells.push({k:"audit",title:fmtInt(a.match)+" of "+fmtInt(a.n)+(a.n===1?" check matches":" checks match"),sub:bits.join("; ")})}
  else if(run&&p.inner&&p.inner.stage==="audit"&&p.inner.vtotal)cells.push({k:"audit",title:p.inner.vdone+" of "+p.inner.vtotal+" checked",sub:"The final audit"});
  else{var as=stageByName(p,"audit");if(as&&(as.status==="skipped"||(as.status==="pending"&&plannedSkips(p.opts).indexOf("audit")>=0)))cells.push({k:"audit",title:"Audit not in this run",sub:""})}
  return cells.filter(function(x){return x.title&&x.title.indexOf("\u2014")<0});
}
/* what this run left for the owner, from the verdict: [{text, kind, step?, url?}] (a finished run only) */
function leftForYou(p){
  var v=p.verdict||{};if(v.run!=="finished")return [];
  return (v.todo||[]).map(function(t){
    if(t.kind==="pr")return {kind:"pr",text:"Review pull request"+(t.n?" "+t.n:""),url:t.url};
    if(t.kind==="photos")return {kind:"step",step:"images",text:"Pick photos for "+plural(t.n,"car")};
    return {kind:"step",step:t.step||"specs",text:fmtInt(t.n)+(t.n===1?" item":" items")+" to review"};
  });
}
/* ---- replay: only the steps that ran, in number order; real seconds s -> screen ms = clamp(3000, 1500*ln(1+s), 9000);
   over 60 s in all, the part above 3000 ms shrinks so that the total is at most 60 s */
function replayPlan(stages){
  var ran=(stages||[]).filter(function(s){return s&&s.status==="done"}).sort(function(a,b){return (a.num||99)-(b.num||99)});
  var ms=ran.map(function(s){var r=typeof s.seconds==="number"&&isFinite(s.seconds)&&s.seconds>0?s.seconds:0;return Math.min(9000,Math.max(3000,1500*Math.log(1+r)))});
  var n=ms.length,base=3000*n,extra=ms.reduce(function(a,x){return a+x-3000},0),total=base+extra;
  if(total>60000){
    if(base>=60000)ms=ms.map(function(){return 60000/n});
    else{var k=(60000-base)/extra;ms=ms.map(function(x){return 3000+(x-3000)*k})}
  }
  var t=0;
  return ran.map(function(s,i){var d=Math.floor(ms[i]),o={name:s.name,num:s.num,seconds:typeof s.seconds==="number"?s.seconds:null,ms:d,start:t,end:t+d};t+=d;return o});
}
function replayTotal(plan){return plan.length?plan[plan.length-1].end:0}
/* which step is running t ms into the replay: {i, ended}; i is an index into the plan */
function replayAt(plan,t){
  for(var i=0;i<plan.length;i++)if(t<plan[i].end)return {i:i,ended:false};
  return {i:plan.length,ended:true};
}
/* the page as it looks t ms into the replay: finished steps are done with their real numbers, the current one runs, the rest wait */
function replayView(p,plan,t){
  var at=replayAt(plan,t),idx={};plan.forEach(function(x,i){idx[x.name]=i});
  if(at.ended)return {p:p,i:at.i,ended:true};
  var q={};for(var k in p)q[k]=p[k];
  q.active=false;q.inner=null;q.halt=null;
  q.stages=p.stages.map(function(s){
    if(!(s.name in idx))return s;
    var i=idx[s.name],c={};for(var f in s)c[f]=s[f];
    if(i<at.i)return c;
    c.status=i===at.i?"running":"pending";c.tile=null;c.facts=[];c.counts=null;c.chips=[];c.warnings=[];c.finished=null;c.started=null;return c;
  });
  var fin={};p.stages.forEach(function(s){if(s.name in idx&&idx[s.name]<at.i)fin[s.name]=1});
  var g=p.gates||{};
  q.gates={writes:(g.writes||[]).filter(function(w){return fin[w.stage]}),failures:(g.failures||[]).filter(function(w){return fin[w.stage]}),unreadable:[],
    verify:g.verify,unverified_batches:0,write_failed:null};
  var allWrites=p.stages.filter(function(s){return s.wrote===true&&s.name in idx}).every(function(s){return fin[s.name]});
  var specsDone=!!fin.specs||!(("specs") in idx),brochDone=!!fin.brochures||!("brochures" in idx);
  if(!(specsDone&&brochDone)){q.cars=null;q.totals={filled:null,changed:null,wrote:false}}
  if(!allWrites){var v0={};for(var vk in (p.verdict||{}))v0[vk]=p.verdict[vk];v0.saves="none";v0.outside=false;v0.db_changed=null;v0.nothing_saved="unknown";q.verdict=v0}
  q.verdict=q.verdict||{};if(q.verdict.run!==undefined){var v1={};for(var vk2 in q.verdict)v1[vk2]=q.verdict[vk2];v1.run="running";v1.at=(p.stages[at.i]&&p.stages[at.i].name)||null;q.verdict=v1}
  if(p.variants&&!allWrites)q.variants={before:p.variants.before,after:null};
  return {p:q,i:at.i,ended:false};
}
/* ---- the New run cards: the usual time of a mode, from past finished runs of that mode */
function usualTime(rows,mode){
  var want=mode==="look"?"look-only, quick":(mode==="weekly"?"write, quick":"write"),xs=[],spans=[];
  (rows||[]).forEach(function(r){
    if(r.kind!=="update"||r.status!=="finished"||r.write_failed||String(r.mode||"")!==want)return;
    var v=typeof r.work==="number"?r.work:(typeof r.duration==="number"?r.duration:null);
    if(v!=null&&v>0){xs.push(v);spans.push(typeof r.duration==="number"&&r.duration>2*v?r.duration:null)}});
  if(!xs.length)return "";
  var lo=Math.min.apply(null,xs),hi=Math.max.apply(null,xs),a=fmtSpan(lo),b=fmtSpan(hi);
  var over=spans.length===1&&spans[0]&&spans[0]>=86400?", over "+fmtSpan(spans[0]):"";
  if(xs.length===1)return "One past run: "+a+" of work"+over;
  return "Past runs: "+(a===b?a:a+" to "+b)+" of work";
}
/* the label of the Run picker, from the verdict: "18 Nov, 18:23 \u00b7 Finished" */
function runLabel(row,day){
  var v=row.verdict||{},w=v.label||(row.tone==="run"?"Running":String(row.status||"").replace(/_/g," "));
  w=w.charAt(0).toUpperCase()+w.slice(1);
  return day+" \u00b7 "+w;
}
/* the run to replay when the shown one cannot be: the newest replayable run that wrote, else the newest replayable */
function replayChoice(rows){
  var r=(rows||[]).filter(function(x){return x.kind==="update"&&x.replayable});
  var w=r.filter(function(x){return x.wrote});return (w[0]||r[0]||{}).label||null;
}

/* the saves of a run, one row per attempt folder: [{stage, no, s: bad|ok|unk, text}] in step order. Failures and write records are joined by folder. */
function attemptRows(p){
  var g=(p&&p.gates)||{},by={},order=[];
  function get(x){var k=x.attempt||(x.stage+"_"+(x.attempt_no||1));if(!by[k]){by[k]={stage:x.stage,no:x.attempt_no||1,fail:null,write:null};order.push(k)}return by[k]}
  (g.failures||[]).forEach(function(f){get(f).fail=f});
  (g.writes||[]).forEach(function(w){get(w).write=w});
  var rank=["specs","brochures","reviews","text","saved","audit"];
  order.sort(function(a,b){var x=by[a],y=by[b];return rank.indexOf(x.stage)-rank.indexOf(y.stage)||x.no-y.no});
  return order.map(function(k){
    var r=by[k],bits=[],st="ok",nm=NAMES[r.stage]||r.stage;
    if(r.fail){st="bad";bits.push("error: "+r.fail.message.replace(/^write stopped: ?/,""))}
    if(r.write){
      if(r.write.sha1_after)bits.push("fingerprint "+short(r.write.sha1_before)+" \u2192 "+short(r.write.sha1_after)+(r.write.rows!=null?", "+fmtInt(r.write.rows)+" rows":""));
      else{bits.push("no final fingerprint recorded");if(st==="ok")st="unk"}}
    return {stage:r.stage,no:r.no,s:st,text:nm+", attempt "+r.no+": "+bits.join("; ")};
  });
}
/* History: the result column, from the verdict. A saved-but-failed update is never shown as plain "Finished". */
function histResult(x){
  var v=x.verdict||{};
  if(x.kind==="update"&&v.run){
    if(v.run==="ended")return "Ended unexpectedly";
    if(v.run==="finished"&&v.saves==="error"){
      if(v.db_changed===true)return "Finished, but a save reported an error";
      if(v.db_changed===false)return "A save failed; the database was not changed";
      return "A save failed; whether the database changed is not known";}
    if(v.run==="finished"&&(v.saves==="unreadable"||v.audit==="wrong"||v.audit==="unverified"||v.outside)){      /* the bar's own words */
      return resultView({verdict:v,opts:null,stages:[],gates:{},cars:x.cars,totals:x.totals_n,span:x.span,summary_info:{}},"finished").sentence}
  }
  var segs=String(x.outcome||x.status||"").replace(/_/g," ").split(" \u00b7 ").filter(function(t){return !/^(look only|wrote |pull request|database (un)?changed|knowledge base)/i.test(t)});
  var base=segs.join(" \u00b7 ")||String(x.status||"");
  return base.charAt(0).toUpperCase()+base.slice(1);
}
function histTone(x){return (x.verdict&&x.verdict.tone)||x.tone||""}
/* History: what the run did, in the map's words: "13 cars added, 3,240 blanks filled, pull request 41" */
function histDid(x){
  var bits=[],v=x.verdict||{},look=v.look;
  if(!look&&v.db_changed!==false){
    var c=x.cars&&x.cars.total,t=x.totals_n||{};
    if(c)bits.push(plural(c,"car")+" added");
    if(t.filled)bits.push(plural(t.filled,"blank")+" filled");
    if(x.pr)bits.push("pull request "+x.pr);
  }
  if(look&&x.found!=null&&x.found>0)bits.push(plural(x.found,"new car")+" found");
  return bits.join(", ");
}
function histChip(x){var did=x.cars&&x.cars.total;return x.found&&x.found!==did&&!(x.verdict&&x.verdict.look)?plural(x.found,"new car")+" found":""}
function histDur(x){
  var sp=x.span||{};if(sp.work_seconds==null)return {main:x.duration!=null?fmtSpan(x.duration):"",sub:""};
  return {main:fmtSpan(sp.work_seconds)+" of work",sub:sp.wall_seconds!=null&&sp.wall_seconds>2*sp.work_seconds?"over "+fmtSpan(sp.wall_seconds):""};
}
