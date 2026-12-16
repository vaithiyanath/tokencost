// Exercise the actual panel with a disposable local agent, independent of browser profiles.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {execFileSync} = require("node:child_process");
const {JSDOM} = require("jsdom");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "tc-dashboard-"));
const root = path.resolve(process.argv[2] || "token-waste-calculator");
const run = (cmd,input) => execFileSync(process.env.PYTHON || "python3",["-m","tokencost",cmd],
  {encoding:"utf8",env:{...process.env,TOKENCOST_HOME:tmp},input});
const origin = "https://example.test";
const read = name => fs.readFileSync(path.join(root,name),"utf8");
const dom = new JSDOM(read("index.html"),{url:origin,runScripts:"outside-only"});
const w = dom.window;
const get = id=>w.document.getElementById("live-"+id);
const text = id=>get(id).textContent;
const click = id=>get(id).click();
const pause = () => new Promise(resolve=>setTimeout(resolve,30));
async function waitFor(test) {
  for(let i=0;i<100;i++) { if(test()) return; await pause(); }
  throw Error("Timeout: "+text("state"));
}
let started=false;
(async()=>{
  run("init");
  fs.writeFileSync(path.join(tmp,"settings.json"),JSON.stringify({origins:[origin]}));
  const key=run("pair").trim();
  run("record",JSON.stringify({provider:"openai",model:"gpt-6.2-sol",input_tokens:1000,
    input_tokens_details:{cached_tokens:800},output_tokens:100,status:"success",baseline_usd:.05,
    billed_usd:.02,session:"case1",repository:"repo",project:"one"}));
  run("record",JSON.stringify({provider:"claude",model:"unknown",input_tokens:300,output_tokens:100,session:"case2"}));
  w.fetch = (url,opts)=>fetch(url,{...opts,headers:{...opts.headers,Origin:origin},signal:AbortSignal.timeout(3000)});
  w.eval(read("live.js"));
  assert.equal(get("data").hidden,true);
  click("connect");
  assert.match(text("state"),/enter the full/);
  assert.ok(JSON.parse(run("start")).running);
  started=true;
  get("key").value=key;
  click("connect");
  await waitFor(()=>text("state").startsWith("Connected"));
  assert.equal(get("key").value,"");
  assert.equal(w.localStorage.length,0);
  assert.match(text("summary"),/1,500/);
  for(const [field,value] of Object.entries({provider:"openai",model:"gpt-6.2-sol",repository:"repo",session:"case1",method:"provider",project:"one"})){
    get(field).value=value;
    get(field).dispatchEvent(new w.Event("change",{bubbles:true}));
    if (field==="method") { assert.match(text("summary"),/1,500/); get(field).value=""; continue; }
    assert.match(text("summary"),/1,100/);
    assert.match(text("summary"),/60%/);
    assert.match(text("summary"),/80%/);
    get(field).value="";
  }
  get("range").value="custom";
  get("range").dispatchEvent(new w.Event("change",{bubbles:true}));
  assert.ok(get("results").hidden);
  get("range").value="7";
  run("stop");started=false;
  get("key").value=key;click("connect");
  await waitFor(()=>text("state").includes("Retrying"));
  assert.equal(get("data").hidden,true);
  assert.ok(JSON.parse(run("start")).running);started=true;
  get("key").value=key;click("connect");
  await waitFor(()=>text("state").startsWith("Connected"));
  click("disconnect");
  assert.equal(text("summary"),"");
  Object.defineProperty(get("file"),"files",{value:[{size:20,text:async()=>run("report")}]});
  await get("file").onchange({target:get("file")});
  assert.match(text("state"),/Offline report/);
  assert.match(text("summary"),/1,500/);
  console.log("Dashboard DOM → real HTTP connector, filters, disconnect, recovery and offline import passed.");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{
  if(started) run("stop");
  dom.window.close();
  fs.rmSync(tmp,{recursive:true,force:true});
});
