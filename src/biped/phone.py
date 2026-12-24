"""信頼できる LAN 内で使う MuJoCo 通常停止デモの操作画面。"""

import json
import secrets
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = (
    """<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>歩行リモコン</title>
<style>
body{background:#102331;color:white;font:18px system-ui;margin:4vh auto;width:min(90%,420px)}
small{color:#8be3ca;letter-spacing:.12em}
button{width:100%;border:none;border-radius:18px;padding:18px;margin:8px 0;
font:bold 26px system-ui;color:#102331;background:#80e7c7;touch-action:manipulation}
#stop{background:#ff9986}button:disabled{opacity:.35}
#mic,form button{font-size:18px;padding:12px;background:#d9eafa}
#mic[aria-pressed=true]{background:#ffe19b}
input{font:inherit;padding:10px;width:100%;box-sizing:border-box}
details,summary{margin:12px 0}small{font-size:14px;letter-spacing:.04em}
</style>
<small>MUJOCO / SIMULATION</small><h1>歩行リモコン</h1>
<p role="status" id="state">接続中…</p>
<button disabled id="walk">歩く</button><button disabled id="stop">止まる</button>
<p>「歩いて」「止まって」と話してください。</p>
<button id="mic" aria-pressed="false">音声入力をオン</button>
<p role="status" id="feedback"></p>
<small>音声がブラウザ提供元に送信される場合があります。</small>
<details id="fallback"><summary>キーボードの音声入力で操作</summary>
<form id="dictation"><label for="phrase">キーボードのマイクで話し、送信してください。</label>
<input id="phrase" maxlength="40" autocomplete="off" required>
<button type="submit">指示を送信</button></form></details>
<p>停止後は初期姿勢からやり直します。<br>実機の非常停止には使えません。</p>
<script>""".encode()
    + Path(__file__).with_name("phone.js").read_bytes()
    + b"</script></html>"
)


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


def server(address, remote, tls=None):
    prefix = "/" + secrets.token_urlsafe(18) + "/"

    class PhoneServer(ThreadingHTTPServer):
        def finish_request(self, request, client_address):
            if not tls:
                return super().finish_request(request, client_address)
            # TLS ハンドシェイク中も別の接続で停止指示を受け付ける。
            request.settimeout(5)
            with tls.wrap_socket(request, server_side=True) as secure:
                super().finish_request(secure, client_address)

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

    return PhoneServer(address, Handler), prefix


def serve(host, play, cert_key=None):
    tls = None
    if cert_key:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(*cert_key)
    scheme = "https" if tls else "http"
    remote = Remote()
    http, path = server((host, 8765), remote, tls)
    with http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(f"スマホで開く: {scheme}://{host}:8765{path}", flush=True)
        try:
            while True:
                with remote.lock:
                    remote.lock.wait_for(lambda: not remote.ready)
                result = play(remote)
                remote.finish(result)
                print(json.dumps(result), flush=True)
        finally:
            http.shutdown()
