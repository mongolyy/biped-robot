"""WSL2/Linux・macOS 上の学習コマンドの経過時間とプロセス群の RSS を記録する。"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def group_rss_kib(group):
    # macOS には /proc が無い。Linux は過去の記録（T07）と同じ測り方を保つ。
    if sys.platform == "darwin":
        return group_rss_kib_ps(group)
    return group_rss_kib_proc(group)


def group_rss_kib_ps(group):
    output = subprocess.run(
        ["ps", "-A", "-o", "pgid=,rss="], capture_output=True, check=True, text=True
    ).stdout
    rows = (line.split() for line in output.splitlines())
    return sum(int(rss) for pgid, rss in rows if int(pgid) == group)


def group_rss_kib_proc(group):
    total = 0
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = path.read_text().rsplit(")", 1)[1].split()
            if int(fields[2]) == group:
                total += int(fields[21])
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return total * os.sysconf("SC_PAGE_SIZE") // 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=["mjx", "sb3"])
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("学習コマンドを指定してください")

    env = dict(os.environ, JAX_PLATFORMS="cpu", CUDA_VISIBLE_DEVICES="")
    start = time.monotonic()
    process = subprocess.Popen(
        args.command, env=env, start_new_session=True, stdout=sys.stderr
    )
    peak = 0
    try:
        while True:
            peak = max(peak, group_rss_kib(process.pid))
            try:
                status = process.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                pass
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise
    print(
        json.dumps(
            {
                "backend": args.backend,
                "command": args.command,
                "elapsed_s": time.monotonic() - start,
                "sampled_peak_group_rss_kib": peak,
                "exit_code": status,
            }
        )
    )
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main())
