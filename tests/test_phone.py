import json
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from biped.phone import PAGE, Remote, server


def test_controls():
    remote = Remote()
    http, path = server(("127.0.0.1", 0), remote)
    url = f"http://127.0.0.1:{http.server_port}{path}"

    def post(action):
        with urlopen(
            Request(url + action, headers={"X-Demo": "1"}, method="POST"), timeout=2
        ) as r:
            return json.load(r)

    with http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            assert "歩く" in urlopen(url).read().decode()
            with pytest.raises(HTTPError):
                urlopen(url + "walk/0", data=b"")
            assert post("status/0")["ready"]
            assert post("walk/0")["trial"] == 1
            assert not remote.should_stop(0)
            assert not post("stop/1")["ready"]
            assert remote.should_stop(0)
            remote.finish({"stopped": True, "fell": False})
            assert post("walk/0")["ready"]
            assert post("walk/1")["trial"] == 2
            post("stop/1")
            assert not remote.should_stop(0)
            remote.deadline = 0
            post("status/2")
            assert remote.should_stop(0)
        finally:
            http.shutdown()


@pytest.mark.skipif(
    not shutil.which("node"), reason="音声入力のテストには Node.js が必要"
)
def test_voice_commands():
    script = PAGE.split(b"<script>", 1)[1].split(b"</script>", 1)[0]
    subprocess.run(
        ["node", Path(__file__).with_name("phone_voice.cjs")],
        input=script,
        check=True,
        timeout=10,
    )
