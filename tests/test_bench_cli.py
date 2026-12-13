"""Slice B tests: SPEC, bench, CLI.

Must pass without the core (Slice A may not be merged yet: bench and CLI
refuse with exit 2 and write nothing) and with it (full grid runs).
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_PRESENT = (ROOT / "tea" / "core.py").is_file()
SCENARIOS = {"normal", "bot_flood", "patient_bots", "legit_flash",
             "jittery_legit"}
POLICIES = {"ceremony", "instant", "pow", "rate_limit"}


def run(*args):
    return subprocess.run(
        [sys.executable, *args],
        cwd=ROOT, capture_output=True, text=True, timeout=120)


def run_cli(*args):
    return run(str(ROOT / "bin" / "tea-ceremony"), *args)


class SpecTest(unittest.TestCase):
    def test_spec_covers_contract_topics(self):
        text = (ROOT / "SPEC.md").read_text(encoding="utf-8")
        lowered = text.lower()
        for phrase in (
                "not an ietf", "not a security product",
                "respectful framing", "no claim about any real ceremony",
                "host", "guest", "temperature window", "whisk",
                "turning the bowl", "seat scarcity",
                "patient bots", "precise scripted timing",
                "seat squatting", "distributed sources",
                "ceremony-as-dos", "measurement rules", "honest limits",
                "simulation only"):
            self.assertIn(phrase, lowered, phrase)


class UsageTest(unittest.TestCase):
    """Usage errors are exit 2 with or without the core."""

    def test_no_subcommand_is_usage_error(self):
        self.assertEqual(run_cli().returncode, 2)

    def test_unknown_subcommand_is_usage_error(self):
        self.assertEqual(run_cli("frobnicate").returncode, 2)

    def test_unknown_scenario_is_usage_error(self):
        self.assertEqual(
            run_cli("sim", "--scenario", "nope").returncode, 2)

    def test_unknown_policy_is_usage_error(self):
        self.assertEqual(
            run_cli("sim", "--policy", "nope").returncode, 2)

    def test_help_is_ok(self):
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        for word in ("demo", "bench", "sim"):
            self.assertIn(word, result.stdout)

    def test_cli_is_executable(self):
        mode = os.stat(ROOT / "bin" / "tea-ceremony").st_mode
        self.assertTrue(mode & stat.S_IXUSR, "bin/tea-ceremony not +x")


@unittest.skipIf(CORE_PRESENT, "core present; refusal path not applicable")
class WithoutCoreTest(unittest.TestCase):
    """No core: refuse (exit 2), never fabricate results."""

    def test_bench_refuses_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.json"
            result = run(str(ROOT / "bench" / "bench.py"),
                         "--output", str(output))
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse(output.exists())

    def test_cli_subcommands_refuse(self):
        for args in (("demo",), ("sim",),
                     ("sim", "--scenario", "bot_flood",
                      "--policy", "pow")):
            result = run_cli(*args)
            self.assertEqual(result.returncode, 2, (args, result.stderr))
            self.assertIn("refusal", result.stderr)

    def test_cli_bench_refuses_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.json"
            result = run_cli("bench", "--output", str(output))
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse(output.exists())


@unittest.skipUnless(CORE_PRESENT, "core absent; full-grid tests skipped")
class WithCoreTest(unittest.TestCase):
    def test_bench_full_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.json"
            result = run(str(ROOT / "bench" / "bench.py"),
                         "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(data["seeds"], [42, 43, 44, 45, 46])
        self.assertEqual(set(data["scenarios"]), SCENARIOS)
        self.assertEqual(set(data["policies"]), POLICIES)
        self.assertEqual(len(data["runs"]), 5 * 4 * 5)
        combos = {(r["scenario"], r["policy"], r["seed"])
                  for r in data["runs"]}
        self.assertEqual(len(combos), 100)
        for run_ in data["runs"]:
            metrics = run_["metrics"]
            for key in ("policy", "total", "legit_rate", "bot_rate",
                        "bot_share_admitted", "retries",
                        "mean_legit_latency", "p95_legit_latency",
                        "utilisation", "makespan"):
                self.assertIn(key, metrics)
        self.assertEqual(len(data["aggregate"]), 5 * 4)

    def test_cli_sim(self):
        result = run_cli("sim", "--scenario", "bot_flood",
                         "--policy", "ceremony")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scenario=bot_flood", result.stdout)
        self.assertIn("policy=ceremony", result.stdout)

    def test_cli_sim_json(self):
        result = run_cli("sim", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["scenario"], "normal")
        self.assertIn("legit_rate", data["metrics"])

    def test_cli_demo_lists_steps(self):
        result = run_cli("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ceremony steps", result.stdout)
        self.assertIn("simulation only", result.stdout.lower())

    def test_cli_bench(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.json"
            result = run_cli("bench", "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(data["runs"]), 100)


if __name__ == "__main__":
    unittest.main()
