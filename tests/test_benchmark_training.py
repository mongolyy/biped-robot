import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_training.py"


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
