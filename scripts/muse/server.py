"""PC 専用の会話デモ。実機への出力経路は持たない。"""

import argparse
import json
import os
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "127.0.0.1:8765"
ROOT = Path(__file__).parent
MODEL = "muse-spark-1.3"
URL = "https://api.meta.ai/v1/chat/completions"
SYSTEM = (
    "日本語で短く自然に会話する二足ロボットのプレビューです。reply に返答だけを書いてください。"
    "実機操作はできません。動作の実行を約束・報告しないでください。"
    "直近の発話に合う画面動作を gesture に提案できます。挨拶や感謝は bow、"
    "足踏みは march、屈伸は squat。それ以外や曖昧な依頼、否定、危険な動作は none です。"
)
GESTURES = ("none", "bow", "march", "squat")
FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "robot_reply",
        "schema": {
            "type": "object",
            "properties": {
                "reply": {"type": "string"},
                "gesture": {"type": "string", "enum": list(GESTURES)},
            },
            "required": ["reply", "gesture"],
            "additionalProperties": False,
        },
    },
}
DEMO = {
    "こんにちは": "こんにちは！ 今日は何をしましょう？",
    "ありがとう": "どういたしまして！",
    "足踏みして": "画面で足踏みを試せます。",
    "屈伸して": "画面で膝を曲げてみましょう。",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def chat(messages, key):
    if (
        not isinstance(messages, list)
        or not 1 <= len(messages) <= 9
        or len(messages) % 2 == 0
    ):
        raise ValueError
    for i, entry in enumerate(messages):
        role = "assistant" if i % 2 else "user"
        if (
            not isinstance(entry, dict)
            or set(entry) != {"role", "content"}
            or entry["role"] != role
        ):
            raise ValueError
        value = entry["content"]
        if not isinstance(value, str) or not value.strip() or len(value) > 1000:
            raise ValueError
    if not key:
        text = value.strip().rstrip("。！!")
        return {
            "reply": DEMO.get(
                text,
                "デモでは「こんにちは」「ありがとう」「足踏みして」「屈伸して」を試せます。",
            ),
            "gesture": "none",
        }
    req = Request(
        URL,
        data=json.dumps(
            {
                "model": MODEL,
                "messages": [{"role": "developer", "content": SYSTEM}, *messages],
                "reasoning_effort": "minimal",
                "response_format": FORMAT,
            }
        ).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    with build_opener(NoRedirect()).open(req, timeout=15) as response:
        choice = json.loads(response.read(65536))["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError
    result = json.loads(choice["message"]["content"])
    if not isinstance(result, dict) or set(result) != {"reply", "gesture"}:
        raise ValueError
    text = result["reply"]
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 1000
        or result["gesture"] not in GESTURES
    ):
        raise ValueError
    return result


class Handler(BaseHTTPRequestHandler):
    def send_data(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != HOST or self.path not in ("/", "/app.js"):
            return self.send_error(404)
        if self.path == "/":
            mode = "Meta Muse Spark 1.3" if self.server.key else "定型応答デモ"
            self.send_data(
                (ROOT / "index.html")
                .read_text(encoding="utf8")
                .replace("MODE", mode)
                .encode(),
                "text/html",
            )
        else:
            self.send_data((ROOT / "app.js").read_bytes(), "text/javascript")

    def do_POST(self):
        if (
            self.headers.get("Host") != HOST
            or self.path != "/chat"
            or self.headers.get("Origin") != "http://" + HOST
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 40000:
                raise ValueError
            messages = json.loads(self.rfile.read(size))
            reply = chat(messages, self.server.key)
        except HTTPError as error:
            return self.send_error(error.code if error.code in {401, 403, 429} else 502)
        except (
            ValueError,
            AttributeError,
            TypeError,
            KeyError,
            IndexError,
            OSError,
            RecursionError,
        ):
            return self.send_error(502)
        self.send_data(json.dumps(reply).encode(), "application/json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="入力と会話履歴を Meta Model API に送信"
    )
    args = parser.parse_args()
    key = None
    if args.live:
        key = os.getenv("MODEL_API_KEY") or getpass("Meta Model API キー（非表示）: ")
        if not key or not key.isascii() or not key.isprintable() or key.strip() != key:
            raise SystemExit("API キーが無効です。")
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        server.key = key
        print("http://" + HOST, flush=True)
        server.serve_forever()
