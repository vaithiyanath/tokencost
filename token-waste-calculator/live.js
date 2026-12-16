"use strict";

// Keep provider observations and local estimates in separate ledgers.
function summarizeOptimization(events, days, developers) {
  const usage = events.filter(e => e.kind === "usage");
  const local = events.filter(e => e.kind === "optimization");
  const sum = (rows, field) => rows.reduce((n, e) => n + (e[field] ?? 0), 0);
  const complete = (rows, field) => rows.length && rows.every(e => Number.isFinite(e[field])) ? sum(rows, field) : null;
  const successful = usage.filter(e => e.status === "success");
  const tested = usage.filter(e => ["success", "failed"].includes(e.status));
  const paired = successful.filter(e => Number.isFinite(e.net) && Number.isFinite(e.baseline));
  const billed = complete(usage, "billed");
  const estimated = complete(usage, "estimated");
  const cost = billed ?? estimated;
  const breakdown = Object.fromEntries(["uncached","cached","writes","output","reasoning","tool"].map(k => [k, complete(usage,k)]));
  const input = sum(usage,"uncached") + sum(usage,"cached") + sum(usage,"writes");
  const before = sum(local,"before"), after = sum(local,"after");
  const net = complete(paired,"net");
  const baseline = sum(paired,"baseline");
  const repositories = new Set(usage.map(e => e.repository)).size;
  const ratio = (n,d) => n == null || !d ? null : n/d;
  const recommendations = [];
  if (local.some(e => e.repeated_blocks > 0)) recommendations.push("Content blocks appeared in multiple inputs. Request only changed sections when the recipient has the original.");
  if (local.some(e => e.duplicate && e.content_type === "symbol")) recommendations.push("Repeated symbol reads detected. Reuse unchanged definitions within the task.");
  if (local.some(e => e.duplicate && e.content_type !== "symbol")) recommendations.push("The same output appeared more than once. Reuse the previous result after checking for changes.");
  if (local.some(e => ["terminal","log","ci"].includes(e.content_type) && e.before > 2000)) recommendations.push("Large terminal output detected. Select the failing stage and keep its surrounding lines.");
  if (input > 2000 && sum(usage,"cached") / input < .1) recommendations.push("Under 10% of input came from cache. Check for a reusable prefix and confirm provider eligibility.");
  if (local.some(e => e.reason === "insufficient benefit")) recommendations.push("At least one candidate failed the benefit threshold. Skip that filter on similar inputs.");
  if (usage.some(e => e.retries > 0)) recommendations.push("Retries were reported. Inspect failed tasks and include retry charges in comparisons.");
  if (paired.some(e => e.net < 0)) recommendations.push("Some successful tasks cost more than their baseline. Review the model, extra calls and cache-write fees.");
  if (usage.some(e => e.estimated == null)) recommendations.push("Pricing coverage is incomplete. Check the model, price date and tier in local settings.");
  return {usage:usage.length, local:local.length, breakdown, billed, estimated, before, after,
    tokens:usage.length ? input + sum(usage,"output") : null, avoided:complete(local,"avoided"),
    cacheRatio:ratio(sum(usage,"cached"),input), cacheDelta:complete(usage,"cache_delta"), suppliedCache:complete(usage,"supplied_cache_delta"),
    overhead:complete(local,"latency_ms"), successful:successful.length, tested:tested.length,
    success:ratio(successful.length,tested.length), perTask:tested.length === usage.length ? ratio(cost,successful.length) : null,
    daily:ratio(cost,days), dailySavings:ratio(net,days), perDeveloper:ratio(cost,developers),
    perRepository:ratio(cost,repositories), net, savings:ratio(net,baseline), paired:paired.length,
    extras:complete(usage,"extras"), recommendations,
    methods:["rtk","serena","headroom","retrieval","native","passthrough"].map(method => {
      const rows=local.filter(e => e.method === method);
      return [method,rows.length,sum(rows,"avoided")];
    }), repeats:local.filter(e=>e.duplicate).length};
}

(() => {
  const host = document.getElementById("live-optimization");
  if (!host) return;
  const get = id => host.querySelector("#live-"+id);
  const el = (tag,text) => {
    const node=document.createElement(tag);
    node.textContent=text;
    return node;
  };
  const num = n => n == null ? "—" : n.toLocaleString("en-US",{maximumFractionDigits:2});
  const usd = n => n == null ? "—" : n.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:6});
  const pct = n => n == null ? "—" : num(n*100)+"%";
  const dimension = ["provider","model","project","repository","session","method"];
  let report, key, timer, revision=0;
  function metrics(id, rows) {
    get(id).replaceChildren(...rows.map(([name,value]) => {
      const node=el("div","");
      node.append(el("dt",name),el("dd",value));
      return node;
    }));
  }
  function list(id,items) {
    get(id).replaceChildren(...items.map(t=>el("li",t)));
  }
  function draw() {
    if (!report) return;
    const now = new Date();
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const custom = get("range").value === "custom";
    get("dates").hidden=!custom;
    const start = custom ? new Date(get("from").value+"T00:00:00") : new Date(midnight);
    const end = custom ? new Date(get("to").value+"T00:00:00") : new Date(midnight);
    if (!custom) start.setDate(start.getDate()-Number(get("range").value)+1);
    end.setDate(end.getDate()+1);
    const days=Math.round((end-start)/86400000);
    const people=get("developers").valueAsNumber;
    get("results").hidden=true;
    if (!Number.isFinite(days) || days<=0 || start>now || end>new Date(midnight.getFullYear(),midnight.getMonth(),midnight.getDate()+1) ||
        !Number.isInteger(people) || people<1) {
      get("count").textContent="Choose a valid date range through today and a positive whole developer count.";
      return;
    }
    const rows=report.events.filter(e => e.ts*1000>=start && e.ts*1000<end &&
      dimension.every(k => !get(k).value || get(k).value===e[k]));
    get("count").textContent=rows.length ? rows.length+" records · "+days+" calendar days · "+new Set(rows.map(e=>e.session)).size+" sessions" :
      "No matching usage records. Demo and benchmark data are excluded.";
    if (!rows.length) return;
    get("results").hidden=false;
    const s=summarizeOptimization(rows,days,people);
    metrics("summary",[
      ["Provider tokens",num(s.tokens)],["Local tokens avoided · est.",num(s.avoided)],
      ["Billed USD · supplied",usd(s.billed)],["API equivalent · est.",usd(s.estimated)],
      ["Net savings · est.",usd(s.net)],["Net savings rate",pct(s.savings)],
      ["Per successful task",usd(s.perTask)],["Cache read share",pct(s.cacheRatio)],
      ["Filter time",s.overhead==null?"—":num(s.overhead)+" ms"],["Task success",pct(s.success)],
      ["Local before → after",s.local?num(s.before)+" → "+num(s.after):"—"],["Extra charges",usd(s.extras)]
    ]);
    get("basis").textContent=s.usage+" usage records · "+s.local+" local operations · "+s.paired+" successful baseline comparisons · "+
      s.successful+" passed out of "+s.tested+" rated. Dashes mean missing evidence. Supplied costs are unverified.";
    metrics("tokens",["Uncached input","Cached reads","Cache writes","Output","Reasoning¹","Tool response¹"].map((k,i)=>[k,num(Object.values(s.breakdown)[i])]));
    list("methods",s.methods.map(([name,n,t])=>name+" · "+n+" operations · "+num(t)+" estimated tokens avoided").concat([
      "Duplicate detection · "+s.repeats+" repeats, no separate savings credit",
      "Provider caching · "+usd(s.cacheDelta)+" estimated difference vs. uncached input, including write charges",
      "Supplied cache cost difference · "+usd(s.suppliedCache)+" (unverified)"]));
    metrics("forecast",[
      ["Daily",usd(s.daily)],["30 days",usd(s.daily==null?null:s.daily*30)],["365 days",usd(s.daily==null?null:s.daily*365)],
      ["Projected 30-day savings",usd(s.dailySavings==null?null:s.dailySavings*30)],
      ["Period per developer",usd(s.perDeveloper)],["Period per repository",usd(s.perRepository)]
    ]);
    get("assumption").textContent="Uses "+(s.billed!=null?"supplied billing":"API-equivalent estimates")+" over all selected calendar days, including days without records. Assumes unchanged volume and rates. Savings use only paired tasks. Short or incomplete windows can distort projections.";
    list("advice",s.recommendations.length?s.recommendations:["No recommendation supported by these records yet."]);
  }

  function show(data) {
    if (data.encoding && Array.isArray(data.records) && Array.isArray(data.rows)) {
      data={version:1, events:[],mode:"offline fixtures", benchmark:{rows:data.rows}};
    }
    if (data.version!==1 || !Array.isArray(data.events) || data.events.some(e =>
      !Number.isFinite(e.ts) || !["usage","optimization"].includes(e.kind) ||
      !dimension.every(k => e[k] == null || typeof e[k]==="string") ||
      ["before","after","avoided","uncached","cached","writes","output","reasoning","tool","billed","estimated","baseline","net","extras","latency_ms","cache_delta"].some(k=>e[k]!=null&&!Number.isFinite(e[k]))))
      throw Error("Invalid data");
    report=data;
    for (const k of dimension) {
      const field=get(k), previous=field.value;
      const choices=[...new Set(report.events.map(e=>e[k]).filter(Boolean))].sort();
      field.replaceChildren(new Option("All",""),...choices.map(x=>new Option(x,x)));
      if (choices.includes(previous)) field.value=previous;
    }
    const tools=Object.keys(report.tools||{}).filter(k=>report.tools[k]);
    const observed=[...new Set(report.events.filter(e=>e.kind==="optimization").map(e=>e.method))];
    const readers=Object.entries(report.readers||{}).map(([client,state])=>client+" "+state);
    get("tools").textContent="Detected executables (connections unverified) · "+(tools.join(", ")||"none")+
      ". Observed methods · "+(observed.join(", ")||"none")+". Active policy · "+report.mode+". Session readers · "+(readers.join(", ")||report.collection?.join(", ")||"none")+".";
    get("bench").parentElement.open=!!report.benchmark && !report.events.length;
    list("bench",report.benchmark?.rows?.map(x=>x.name+" · "+x.runs+" fixture runs · "+pct(x.reduction)+" input reduction · "+
      num(x.passed)+" checks passed · "+num(x.skipped)+" skipped") || ["No benchmark recorded. Run tokencost benchmark locally."]);
    get("data").hidden=false;
    draw();
  }
  function reset(message) {
    clearTimeout(timer);
    revision++;
    report=null;
    key="";
    get("key").value="";
    get("data").hidden=true;
    get("file").value="";
    get("disconnect").hidden=true;
    get("state").textContent=message;
    for(const k of [...dimension,"tools","summary","tokens","methods","forecast","advice","bench","basis","count"]) get(k).replaceChildren();
  }
  async function refresh(id) {
    if (id!==revision) return;
    try {
      const response=await fetch("http://127.0.0.1:8878/report",{headers:{Authorization:"Bearer "+key},
        cache:"no-store",redirect:"error",credentials:"omit",targetAddressSpace:"loopback",signal:AbortSignal.timeout(6000)});
      if(!response.ok) throw Error();
      const data=await response.json();
      if(id!==revision) return;
      show(data);
      get("state").textContent="Connected · last refresh "+new Date().toLocaleTimeString();
    } catch {
      if(id!==revision) return;
      get("data").hidden=true;
      get("state").textContent="Disconnected · check the key, allowed origin and local network permission. Retrying in 15 seconds.";
    }
    if(id===revision) timer=setTimeout(()=>refresh(id),15000);
  }
  get("connect").onclick=()=>{
    const value=get("key").value.trim();
    reset("Connecting…");
    if(value.length<32) { get("state").textContent="Disconnected · enter the full tokencost pair key."; return; }
    key=value;
    get("disconnect").hidden=false;
    refresh(revision);
  };
  get("disconnect").onclick=()=>reset("Disconnected");
  get("file").onchange=async event=>{
    const file=event.target.files[0];
    if(!file) return;
    reset("Reading…");
    const id=revision;
    try {
      if(file.size>10000000) throw Error();
      const data=JSON.parse(await file.text());
      if(id!==revision) return;
      show(data);
      get("state").textContent="Offline report · unverified · no live connection";
      get("disconnect").hidden=false;
    } catch {
      if(id===revision) reset("Choose a TokenCost report JSON up to 10 MB.");
    } finally {event.target.value="";}
  };
  get("filters").addEventListener("change",draw);
  window.addEventListener("pagehide",()=>reset("Disconnected"));
})();
