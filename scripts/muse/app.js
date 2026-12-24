"use strict";
const $ = id => document.getElementById(id);
const say = text => { $("status").textContent = text; };
const speech = window.speechSynthesis;
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let historyTurns = [], pending, listener, frame;

function draw(drop = 0, lift = 0) {
  const y = 54 + drop;
  $("hip").setAttribute("y", y - 24);
  for (const [name, x, sign] of [["left", 138, -1], ["right", 182, 1]]) {
    const foot = 166 - Math.max(0, sign * lift);
    const bend = Math.sqrt(57 ** 2 - ((foot - y) / 2) ** 2);
    $(name).setAttribute("d", `M${x} ${y} L${x + bend} ${(foot+y)/2} L${x} ${foot} h19`);
  }
}
function dismiss() {
  $("suggest").hidden = true;
  $("suggest").onclick = null;
}
function suggest(gesture) {
  const label = new Map([["bow","お辞儀"], ["squat","屈伸"], ["march","足踏み"]]).get(gesture);
  if (!label || !$("motion").checked || document.hidden) return;
  $("suggest").textContent = label + "を1回表示";
  $("suggest").hidden = false;
  $("suggest").onclick = () => {
    dismiss();
    if ($("motion").checked && !document.hidden) animate(gesture);
  };
}
function idle() {
  cancelAnimationFrame(frame);
  draw();
}
function stop() {
  $("motion").checked = false;
  idle();
  dismiss();
  pending?.abort();
  pending = null;
  listener?.abort();
  listener = null;
  speech?.cancel();
  $("mic").disabled = !Recognition;
  $("send").disabled = false;
  say("停止しました。画面の動作は無効です。");
}
function animate(gesture) {
  idle();
  if (!$("motion").checked) return;
  const action = new Map([["bow",16],["squat",34],["march",0]]).get(gesture);
  if (action === undefined) return;
  const start = performance.now();
  function tick(now) {
    const t = Math.max(0, now - start) / 1400;
    if (t >= 1 || !$("motion").checked) return idle();
    draw(action * Math.sin(Math.PI*t)**2, action ? 0 : 26*Math.sin(2*Math.PI*t)**3);
    frame = requestAnimationFrame(tick);
  }
  frame = requestAnimationFrame(tick);
}
function log(name, text) {
  const p = document.createElement("p");
  p.textContent = name + "　" + text;
  $("log").append(p);
  $("log").scrollTop = $("log").scrollHeight;
}
$("stop").onclick = stop;
$("clear").onclick = () => {
  stop();
  historyTurns = [];
  $("entry").value = $("log").textContent = "";
};
$("motion").onchange = () => { idle(); dismiss(); say(""); };
window.addEventListener("pagehide", stop);
document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") stop(); });
$("voice").disabled = !speech;
$("voice").onchange = () => speech?.cancel();
$("mic").disabled = !Recognition;
if (!Recognition) say("音声入力に未対応です。文字で入力できます。");
$("mic").onclick = () => {
  speech?.cancel();
  dismiss();
  const r = listener = new Recognition();
  r.lang = "ja-JP";
  $("mic").disabled = $("send").disabled = true;
  say("聞いています…");
  r.onresult = e => {
    if (listener !== r) return;
    $("entry").value = e.results[0][0].transcript.slice(0,500);
    if (/停止|止ま|とまって|ストップ|やめて/.test($("entry").value)) return stop();
    say("認識結果を確認して送信してください。");
  };
  r.onerror = () => { if (listener === r) say("音声入力に失敗しました。文字で入力できます。"); };
  r.onend = () => {
    if (listener !== r) return;
    listener = null;
    $("mic").disabled = $("send").disabled = false;
    if ($("status").textContent === "聞いています…") say("音声を認識できませんでした。");
  };
  try { r.start(); } catch { r.onerror(); r.onend(); }
};
document.querySelector("form").onsubmit = async e => {
  e.preventDefault();
  const text = $("entry").value.trim();
  if (/停止|止ま|とまって|ストップ|やめて/.test(text)) return stop();
  if (!text || pending || listener) return;
  speech?.cancel();
  $("entry").value = "";
  $("mic").disabled = true;
  log("あなた", text);
  dismiss();
  const direct = new Map([["こんにちは","bow"],["ありがとう","bow"],["屈伸して","squat"],["足踏みして","march"]]).get(text.replace(/[。！!]+$/, ""));
  const allowed = $("motion").checked;
  animate(direct);
  say("返答を待っています…");
  const messages = [...historyTurns, {role:"user",content:text}];
  const ctrl = pending = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 20000);
  try {
    const res = await fetch("/chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(messages), signal:ctrl.signal});
    if (!res.ok) throw Error(String(res.status));
    const {reply:answer, gesture} = await res.json();
    if (pending !== ctrl) return;
    historyTurns = [...messages, {role:"assistant",content:answer}].slice(-8);
    log("ロボット", answer);
    if (!direct && allowed) suggest(gesture);
    say("");
    if (speech && $("voice").checked) {
      const voice = new SpeechSynthesisUtterance(answer);
      voice.lang = "ja-JP";
      speech.speak(voice);
    }
  } catch (err) {
    if (pending === ctrl) {
      stop();
      const reason = {"401":"API キーを確認してください。","403":"アクセス権を確認してください。","429":"利用上限です。時間をおいてください。"}[err.message];
      say((reason || "返答を取得できませんでした。接続設定を確認してください。") + "動作は無効です。");
    }
  } finally {
    clearTimeout(timer);
    if (pending === ctrl) {
      pending = null;
      $("mic").disabled = !Recognition;
    }
  }
};
draw();
