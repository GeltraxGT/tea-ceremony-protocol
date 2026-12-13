#!/usr/bin/env python3
"""Benchmark the Tea Ceremony Protocol core over the full grid.

Runs every scenario x every policy x seeds 42..46 against the real
``tea.core`` implementation and writes ``bench/results.json`` (raw runs
plus per-(scenario, policy) means across seeds).

If the core is absent this refuses: exit 2, nothing written. Results are
never fabricated. A core that exists but is broken is an error: exit 1.

Usage: python3 bench/bench.py [--output PATH]
Exit: 0 ok / 2 refusal-or-usage / 1 error.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDS = (42, 43, 44, 45, 46)
SCENARIOS = ("normal", "bot_flood", "patient_bots", "legit_flash",
             "jittery_legit")
REQUIRED = ("POLICIES", "generate_workload", "simulate")


class CoreAbsent(Exception):
    """tea/core.py is not present; benchmark must refuse, not fabricate."""


def load_core():
    """Import the real core, or raise CoreAbsent / ImportError."""
    if not (ROOT / "tea" / "core.py").is_file():
        raise CoreAbsent(
            "tea/core.py not found; refusing to benchmark without the "
            "real core (results are never fabricated)")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tea import core  # noqa: PLC0415 - deliberate late import
    missing = [name for name in REQUIRED if not hasattr(core, name)]
    if missing:
        raise ImportError(
            f"tea.core is present but missing required names: {missing}")
    return core


def run_bench(core):
    """Full grid: scenarios x policies x seeds. Returns results dict."""
    policies = tuple(core.POLICIES)
    runs = []
    for scenario in SCENARIOS:
        for policy in policies:
            for seed in SEEDS:
                # Fresh workload per policy: identical guests, but no
                # policy can mutate another policy's input.
                guests = core.generate_workload(scenario, seed=seed)
                metrics = core.simulate(policy, guests)
                runs.append({
                    "scenario": scenario,
                    "policy": policy,
                    "seed": seed,
                    "metrics": metrics,
                })
    return {
        "generated_by": "bench/bench.py against tea.core (simulation only)",
        "seeds": list(SEEDS),
        "scenarios": list(SCENARIOS),
        "policies": list(policies),
        "runs": runs,
        "aggregate": aggregate(runs),
    }


def aggregate(runs):
    """Mean of each numeric metric per (scenario, policy) across seeds."""
    groups = {}
    for run in runs:
        groups.setdefault((run["scenario"], run["policy"]), []).append(run)
    out = []
    for (scenario, policy), group in sorted(groups.items()):
        means = {}
        keys = set()
        for run in group:
            keys.update(run["metrics"])
        for key in sorted(keys):
            values = [r["metrics"][key] for r in group
                      if isinstance(r["metrics"].get(key), (int, float))
                      and not isinstance(r["metrics"].get(key), bool)]
            if values:
                means[key] = sum(values) / len(values)
        out.append({
            "scenario": scenario,
            "policy": policy,
            "seeds": [r["seed"] for r in group],
            "mean_metrics": means,
        })
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run all scenarios x policies x seeds 42..46 "
                    "against the real tea.core and write results JSON.")
    parser.add_argument(
        "--output", default=str(ROOT / "bench" / "results.json"),
        help="where to write results (default: bench/results.json)")
    args = parser.parse_args(argv)

    try:
        core = load_core()
    except CoreAbsent as exc:
        print(f"refusal: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # core present but broken
        print(f"error: could not import tea.core: {exc}", file=sys.stderr)
        return 1

    try:
        results = run_bench(core)
    except Exception as exc:
        print(f"error: benchmark failed: {exc}", file=sys.stderr)
        return 1

    output = Path(args.output)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2) + "\n",
                          encoding="utf-8")
    except OSError as exc:
        print(f"error: could not write {output}: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {output}: {len(results['runs'])} runs "
          f"({len(SCENARIOS)} scenarios x {len(results['policies'])} "
          f"policies x {len(SEEDS)} seeds)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
