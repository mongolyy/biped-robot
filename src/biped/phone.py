"""信頼できる LAN 内で使う MuJoCo 通常停止デモの操作画面。"""

import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>歩行リモコン</title>
<style>
body{background:#102331;color:white;font:18px system-ui;margin:10vh auto;width:min(90%,420px)}
small{color:#8be3ca;letter-spacing:.12em}
button{width:100%;border:none;border-radius:18px;padding:26px;margin:8px 0;
font:bold 26px system-ui;color:#102331;background:#80e7c7;touch-action:manipulation}
#stop{background:#ff9986}button:disabled{opacity:.35}
</style>
<small>MUJOCO / SIMULATION</small><h1>歩行リモコン</h1>
<p role="status" id="state">接続中…</p>
<button disabled id="walk">歩く</button><button disabled id="stop">止まる</button>
<p>停止後は初期姿勢からやり直します。<br>実機の非常停止には使えません。</p>
<script>
const walkBtn=document.querySelector('#walk'), stopBtn=document.querySelector('#stop'),
statusLine=document.querySelector('#state');
let trial=0, serial=0;
async function send(action){
 const id=++serial;
 try{
 const res=await fetch(action+'/'+trial,{method:'POST',headers:{'X-Demo':'1'},
 signal:AbortSignal.timeout(1500)});
 if(!res.ok)throw Error();
 const data=await res.json();
 if(id!==serial)return;
 trial=data.trial;
 statusLine.textContent=data.state;
 walkBtn.disabled=!data.ready;
 stopBtn.disabled=data.state!=='歩行中';
 }catch{
 if(id===serial){statusLine.textContent='通信できません。PCを確認してください';walkBtn.disabled=true;}
 }
}
walkBtn.onclick=()=>{walkBtn.disabled=true;send('walk')};
stopBtn.onclick=()=>send('stop');
async function poll(){await send('status');setTimeout(poll,400)}
poll();
</script></html>""".encode()


class Remote:
    def __init__(self):
        self.lock = threading.Condition()
        self.state = "待機中"
        self.trial = 0
        self.ready = True
        self.deadline = 0

    def command(self, action, trial):
        with self.lock:
            if trial == self.trial:
                if action == "walk" and self.ready:
                    self.trial += 1
                    self.ready = False
                    self.state = "歩行中"
                    self.deadline = time.monotonic() + 2
                    self.lock.notify()
                elif self.state == "歩行中":
                    if action == "stop" or time.monotonic() >= self.deadline:
                        self.state = "停止処理中"
                    elif action == "status":
                        self.deadline = time.monotonic() + 2
            return {"state": self.state, "trial": self.trial, "ready": self.ready}

    def should_stop(self, elapsed):
        with self.lock:
            if elapsed or time.monotonic() >= self.deadline:
                self.state = "停止処理中"
            return self.state == "停止処理中"

    def finish(self, result):
        with self.lock:
            self.state = "静止確認済み" if result["stopped"] else "静止未確認"
            if result["fell"]:
                self.state = "転倒"
            self.ready = True


def server(address, remote):
    prefix = "/" + secrets.token_urlsafe(18) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # 操作用 URL を記録しない

        def reply(self, mime, body):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != prefix:
                return self.send_error(404)
            self.reply("text/html; charset=utf-8", PAGE)

        def do_POST(self):
            action, _, trial = self.path.removeprefix(prefix).partition("/")
            if (
                not self.path.startswith(prefix)
                or self.headers.get("X-Demo") != "1"
                or action not in ("walk", "stop", "status")
                or not trial.isdecimal()
                or len(trial) > 10
            ):
                return self.send_error(403)
            self.reply(
                "application/json",
                json.dumps(remote.command(action, int(trial))).encode(),
            )

    return ThreadingHTTPServer(address, Handler), prefix


def serve(host, play):
    remote = Remote()
    http, path = server((host, 8765), remote)
    with http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(f"スマホで開く: http://{host}:8765{path}", flush=True)
        try:
            while True:
                with remote.lock:
                    remote.lock.wait_for(lambda: not remote.ready)
                result = play(remote)
                remote.finish(result)
                print(json.dumps(result), flush=True)
        finally:
            http.shutdown()
