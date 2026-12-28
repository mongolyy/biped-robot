import importlib.util
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_training.py"
spec = importlib.util.spec_from_file_location("benchmark_training", SCRIPT)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


class BenchmarkTest(unittest.TestCase):
    def test_cpu_workload(self):
        workload = (
            "import os,time; assert os.environ['JAX_PLATFORMS']=='cpu'; "
            "print('training log'); time.sleep(0.5)"
        )
        run = subprocess.run(
            [sys.executable, SCRIPT, "mjx", sys.executable, "-c", workload],
            capture_output=True,
            check=True,
        )
        metrics = json.loads(run.stdout)
        self.assertIn(b"training log", run.stderr)
        self.assertGreaterEqual(metrics["elapsed_s"], 0.5)
        self.assertGreater(metrics["sampled_peak_group_rss_kib"], 0)

    def test_training_failure(self):
        run = subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "sb3",
                sys.executable,
                "-c",
                "raise SystemExit(7)",
            ],
            capture_output=True,
            check=False,
        )
        self.assertEqual(run.returncode, 7)
        self.assertEqual(json.loads(run.stdout)["exit_code"], 7)

    @unittest.skipUnless(shutil.which("ps"), "ps が無い環境")
    def test_ps_sums_whole_process_group(self):
        # 親と子がそれぞれ 50 MiB を確保する。子の分も合計に入ることを確かめる。
        child = "b=bytearray(b'x')*(50<<20); print('ok',flush=True); input()"
        parent = (
            "import subprocess,sys; b=bytearray(b'x')*(50<<20); "
            f"subprocess.run([sys.executable,'-c',{child!r}])"
        )
        process = subprocess.Popen(
            [sys.executable, "-c", parent],
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        try:
            self.assertEqual(process.stdout.readline().strip(), b"ok")
            rss = benchmark.group_rss_kib_ps(process.pid)
        finally:
            process.communicate(b"\n")
        self.assertGreater(rss, 100 * 1024)
        self.assertLess(rss, 200 * 1024)
        self.assertEqual(benchmark.group_rss_kib_ps(process.pid), 0)

    def test_macos_uses_ps(self):
        with (
            mock.patch.object(benchmark.sys, "platform", "darwin"),
            mock.patch.object(benchmark, "group_rss_kib_ps", return_value=123) as ps,
        ):
            self.assertEqual(benchmark.group_rss_kib(42), 123)
        ps.assert_called_once_with(42)
