// node --test scripts/muse/test_app.js
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");

test("許可、否定、応答の分離、時間制限、停止後の遅延応答", async () => {
  const nodes = {};
  const get = id => nodes[id] ??= {setAttribute(){}, append(){}};
  let tick, resolve;
  let recognition;
  const ctx = {
    window: {addEventListener(){}, SpeechRecognition: class { start(){ recognition=this; } }},
    document: {getElementById:get, querySelector:get, addEventListener(){}, createElement:()=>({})},
    performance:{now:()=>0}, requestAnimationFrame:fn => { tick=fn; },
    cancelAnimationFrame:()=>{tick=null;}, AbortController, setTimeout, clearTimeout,
    fetch:()=>new Promise(done => {resolve=done;})
  };
  vm.runInNewContext(fs.readFileSync(__dirname+"/app.js","utf8"),ctx);
  const submit = value => {
    get("entry").value=value;
    return get("form").onsubmit({preventDefault(){}});
  };
  const reply = () => resolve({ok:true,json:async()=>({reply:"足踏みして",gesture:"march"})});
  let p = submit("足踏みして");
  reply();
  await p;
  assert.equal(tick,null);
  get("motion").checked=true;
  p=submit("足踏みしてはいけない");
  reply();
  await p;
  assert.equal(tick,null);
  assert.equal(get("suggest").hidden,false);
  get("mic").onclick();
  assert.equal(get("suggest").hidden,true);
  assert.equal(recognition.lang,"ja-JP");
  recognition.onresult({results:[[{transcript:"少し運動しよう"}]]});
  recognition.onend();
  assert.equal(get("entry").value,"少し運動しよう");
  assert.equal(tick,null);
  p=submit(get("entry").value);
  reply();
  await p;
  assert.equal(tick,null);
  get("suggest").onclick();
  assert.ok(tick);
  assert.equal(get("suggest").onclick,null);
  p=submit("足踏みして");
  tick(500);
  tick(1401);
  assert.equal(tick,null);
  reply();
  await p;
  p=submit("こんにちは");
  assert.ok(tick);
  await submit("止まって");
  reply();
  await p;
  assert.equal(tick,null);
  assert.equal(get("motion").checked,false);
  assert.match(get("status").textContent,/停止/);
});
