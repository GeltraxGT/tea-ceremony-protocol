"""Tests for the Tea Ceremony Protocol simulation core (Slice A).

Stdlib unittest only. Several tests pin the honest losses on purpose:
the ceremony taxes everyone, and precise/patient bots are not stopped
by timing.
"""

import json
import math
import unittest

from tea import (
    POLICIES,
    SCENARIOS,
    CeremonyConfig,
    Guest,
    ceremony_steps,
    generate_workload,
    simulate,
)

METRIC_KEYS = {
    "policy",
    "total",
    "legit_total",
    "bot_total",
    "legit_admitted",
    "bot_admitted",
    "legit_rate",
    "bot_rate",
    "bot_share_admitted",
    "legit_abandoned",
    "bot_abandoned",
    "retries",
    "mean_legit_latency",
    "p95_legit_latency",
    "mean_bot_latency",
    "host_busy_ticks",
    "utilisation",
    "makespan",
}


def guest(
    gid=0,
    kind="legit",
    arrival=0,
    patience=1000,
    jitter=0.1,
    compute=1.0,
    source="src-0",
):
    return Guest(
        id=gid,
        kind=kind,
        arrival=arrival,
        patience=patience,
        jitter=jitter,
        compute=compute,
        source=source,
    )


class CeremonyStepsTest(unittest.TestCase):
    def test_default_steps_order_and_sum(self):
        steps = ceremony_steps()
        self.assertEqual(
            [s["name"] for s in steps],
            [
                "greeting_bow",
                "warming_the_bowl",
                "temperature_window",
                "whisking",
                "turning_the_bowl",
                "presenting_accepting",
            ],
        )
        self.assertEqual(sum(s["ticks"] for s in steps), 48)
        self.assertEqual(
            sum(s["ticks"] for s in steps), CeremonyConfig().ceremony_ticks
        )
        for step in steps:
            self.assertEqual(set(step), {"name", "ticks", "purpose"})
            self.assertTrue(step["purpose"])
            self.assertGreater(step["ticks"], 0)

    def test_scaled_steps_still_sum_exactly(self):
        for total in (6, 12, 24, 47, 49, 96, 100):
            steps = ceremony_steps(CeremonyConfig(ceremony_ticks=total))
            self.assertEqual(sum(s["ticks"] for s in steps), total, total)
            self.assertTrue(all(s["ticks"] >= 1 for s in steps), total)

    def test_config_defaults_match_contract(self):
        cfg = CeremonyConfig()
        self.assertEqual(cfg.seats, 24)
        self.assertEqual(cfg.ceremony_ticks, 48)
        self.assertEqual(cfg.instant_ticks, 1)
        self.assertEqual(cfg.pow_work, 24.0)
        self.assertEqual(cfg.timing_window, 0.35)
        self.assertEqual(cfg.retry_ticks, 12)
        self.assertEqual(POLICIES, ("ceremony", "instant", "pow", "rate_limit"))


class PolicyMechanicsTest(unittest.TestCase):
    def test_instant_admits_in_one_tick(self):
        m = simulate("instant", [guest()])
        self.assertEqual(m["legit_admitted"], 1)
        self.assertEqual(m["mean_legit_latency"], 1.0)
        self.assertEqual(m["host_busy_ticks"], 1)
        self.assertEqual(m["retries"], 0)

    def test_ceremony_latency_includes_whisking_cost(self):
        # 48 base + ceil(8 / 1.0) whisking = 56; precise guest, no retry.
        m = simulate("ceremony", [guest(jitter=0.1, compute=1.0)])
        self.assertEqual(m["mean_legit_latency"], 56.0)
        self.assertEqual(m["retries"], 0)
        # Slower compute pays more whisking ticks: 48 + ceil(8 / 0.5) = 64.
        m = simulate("ceremony", [guest(jitter=0.1, compute=0.5)])
        self.assertEqual(m["mean_legit_latency"], 64.0)
        # Fast compute pays less: 48 + ceil(8 / 4.0) = 50.
        m = simulate("ceremony", [guest(jitter=0.1, compute=4.0)])
        self.assertEqual(m["mean_legit_latency"], 50.0)

    def test_jittery_guest_misses_window_once_and_retries(self):
        m = simulate("ceremony", [guest(jitter=0.9, compute=1.0)])
        self.assertEqual(m["retries"], 1)
        self.assertEqual(m["mean_legit_latency"], 56.0 + 12.0)
        # Jitter exactly at the window does not miss (miss is strictly >).
        m = simulate("ceremony", [guest(jitter=0.35, compute=1.0)])
        self.assertEqual(m["retries"], 0)

    def test_precise_bot_is_not_caught_by_timing(self):
        # The honest core of the model: a precise bot sails through the
        # temperature window while a jittery legit guest retries.
        bot = guest(gid=0, kind="bot", jitter=0.02, compute=3.0, source="bot-0")
        legit = guest(gid=1, kind="legit", jitter=0.9, compute=0.5)
        m = simulate("ceremony", [bot, legit])
        self.assertEqual(m["bot_admitted"], 1)
        self.assertEqual(m["retries"], 1)  # the legit guest, not the bot
        self.assertLess(m["mean_bot_latency"], m["mean_legit_latency"])

    def test_pow_duration_scales_with_compute(self):
        # ceil(24 / 1.0) = 24; ceil(24 / 3.0) = 8; ceil(24 / 0.7) = 35.
        self.assertEqual(
            simulate("pow", [guest(compute=1.0)])["mean_legit_latency"], 24.0
        )
        self.assertEqual(
            simulate("pow", [guest(kind="bot", compute=3.0)])["mean_bot_latency"],
            8.0,
        )
        self.assertEqual(
            simulate("pow", [guest(compute=0.7)])["mean_legit_latency"],
            float(math.ceil(24.0 / 0.7)),
        )

    def test_rate_limit_caps_admissions_per_source(self):
        guests = [
            guest(gid=i, kind="bot", source="bot-0", patience=10000)
            for i in range(10)
        ]
        m = simulate("rate_limit", guests)
        self.assertEqual(m["bot_admitted"], 10)
        # 3 admitted at tick 1, then 3 per sliding 100-tick window:
        # admission ticks 1,1,1, 101,101,101, 201,201,201, 301.
        self.assertAlmostEqual(
            m["mean_bot_latency"], (3 * 1 + 3 * 101 + 3 * 201 + 301) / 10
        )

    def test_rate_limit_does_not_block_other_sources(self):
        guests = [
            guest(gid=i, kind="bot", source="bot-0", patience=10000)
            for i in range(6)
        ] + [guest(gid=99, kind="legit", source="legit-0")]
        m = simulate("rate_limit", guests)
        # The legit guest behind rate-limited bots is admitted instantly.
        self.assertEqual(m["mean_legit_latency"], 1.0)
        self.assertEqual(m["bot_admitted"], 6)

    def test_rate_limit_excess_abandons_when_impatient(self):
        guests = [
            guest(gid=i, kind="bot", source="bot-0", patience=50)
            for i in range(6)
        ]
        m = simulate("rate_limit", guests)
        self.assertEqual(m["bot_admitted"], 3)
        self.assertEqual(m["bot_abandoned"], 3)


class QueueAndAbandonmentTest(unittest.TestCase):
    def test_fifo_single_seat(self):
        cfg = CeremonyConfig(seats=1)
        guests = [guest(gid=i, arrival=0) for i in range(3)]
        m = simulate("instant", guests, cfg)
        # Latencies 1, 2, 3 in FIFO order.
        self.assertEqual(m["mean_legit_latency"], 2.0)
        self.assertEqual(m["makespan"], 3)
        self.assertEqual(m["utilisation"], 1.0)

    def test_waiting_guest_abandons_at_patience_expiry(self):
        cfg = CeremonyConfig(seats=1)
        holder = guest(gid=0, arrival=0, patience=1000)
        waiter = guest(gid=1, arrival=0, patience=30)
        m = simulate("ceremony", [holder, waiter], cfg)
        self.assertEqual(m["legit_admitted"], 1)
        self.assertEqual(m["legit_abandoned"], 1)

    def test_in_seat_abandonment_frees_seat_at_expiry(self):
        cfg = CeremonyConfig(seats=1)
        # Squatter starts the ceremony but patience (20) expires mid-way;
        # the next guest starts at tick 20, not at ceremony end (56).
        squatter = guest(gid=0, kind="bot", arrival=0, patience=20, source="bot-0")
        nxt = guest(gid=1, arrival=0, patience=1000)
        m = simulate("ceremony", [squatter, nxt], cfg)
        self.assertEqual(m["bot_abandoned"], 1)
        self.assertEqual(m["legit_admitted"], 1)
        self.assertEqual(m["mean_legit_latency"], 20.0 + 56.0)
        self.assertEqual(m["host_busy_ticks"], 20 + 56)

    def test_admission_exactly_at_patience_counts(self):
        m = simulate("instant", [guest(patience=1)])
        self.assertEqual(m["legit_admitted"], 1)
        m = simulate("instant", [guest(patience=0)])
        self.assertEqual(m["legit_admitted"], 0)
        self.assertEqual(m["legit_abandoned"], 1)

    def test_retry_not_counted_if_abandoned_before_temperature_step(self):
        # Jittery guest gives up at tick 10, before the temperature
        # window ends (tick 26 at default config): no retry incurred.
        m = simulate("ceremony", [guest(jitter=0.9, patience=10)])
        self.assertEqual(m["legit_abandoned"], 1)
        self.assertEqual(m["retries"], 0)

    def test_input_list_not_mutated_and_order_independent(self):
        guests = generate_workload("normal", seed=7)
        snapshot = list(guests)
        forward = simulate("ceremony", guests)
        self.assertEqual(guests, snapshot)
        shuffled = list(reversed(guests))
        self.assertEqual(simulate("ceremony", shuffled), forward)


class MetricsTest(unittest.TestCase):
    def test_metric_keys_and_json_serialisable(self):
        for policy in POLICIES:
            m = simulate(policy, generate_workload("normal"))
            self.assertEqual(set(m), METRIC_KEYS, policy)
            self.assertEqual(m["policy"], policy)
            json.dumps(m)  # must not raise

    def test_empty_workload(self):
        m = simulate("ceremony", [])
        self.assertEqual(m["total"], 0)
        self.assertEqual(m["legit_rate"], 0.0)
        self.assertEqual(m["bot_rate"], 0.0)
        self.assertEqual(m["bot_share_admitted"], 0.0)
        self.assertEqual(m["makespan"], 0)
        self.assertEqual(m["utilisation"], 0.0)

    def test_rates_and_shares(self):
        guests = [
            guest(gid=0),
            guest(gid=1, kind="bot", source="bot-0"),
            guest(gid=2, kind="bot", source="bot-0", patience=0),
        ]
        m = simulate("instant", guests)
        self.assertEqual(m["legit_rate"], 1.0)
        self.assertEqual(m["bot_rate"], 0.5)
        self.assertEqual(m["bot_share_admitted"], 0.5)
        self.assertEqual(m["bot_abandoned"], 1)

    def test_p95_nearest_rank(self):
        cfg = CeremonyConfig(seats=1)
        guests = [guest(gid=i, arrival=0) for i in range(20)]
        m = simulate("instant", guests, cfg)
        # Latencies 1..20; nearest-rank p95 is the 19th value.
        self.assertEqual(m["p95_legit_latency"], 19.0)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            simulate("captcha", [guest()])
        with self.assertRaises(ValueError):
            generate_workload("ddos")
        with self.assertRaises(ValueError):
            simulate("instant", [guest(kind="alien")])
        with self.assertRaises(ValueError):
            simulate("instant", [guest(compute=0)])
        with self.assertRaises(ValueError):
            simulate("instant", [guest()], CeremonyConfig(seats=0))


class WorkloadTest(unittest.TestCase):
    def test_deterministic_per_seed(self):
        for scenario in SCENARIOS:
            self.assertEqual(
                generate_workload(scenario, seed=42),
                generate_workload(scenario, seed=42),
                scenario,
            )
            self.assertNotEqual(
                generate_workload(scenario, seed=42),
                generate_workload(scenario, seed=43),
                scenario,
            )

    def test_ids_sequential_and_sorted_by_arrival(self):
        for scenario in SCENARIOS:
            guests = generate_workload(scenario)
            self.assertEqual([g.id for g in guests], list(range(len(guests))))
            arrivals = [g.arrival for g in guests]
            self.assertEqual(arrivals, sorted(arrivals))

    def test_bots_precise_and_share_few_sources(self):
        for scenario in SCENARIOS:
            guests = generate_workload(scenario)
            bots = [g for g in guests if g.kind == "bot"]
            self.assertTrue(bots, scenario)
            self.assertTrue(all(g.jitter <= 0.05 for g in bots), scenario)
            self.assertLessEqual(len({g.source for g in bots}), 5, scenario)

    def test_scenario_compositions(self):
        def counts(scenario):
            guests = generate_workload(scenario)
            legit = sum(1 for g in guests if g.kind == "legit")
            return legit, len(guests) - legit

        self.assertEqual(counts("normal"), (120, 15))
        self.assertEqual(counts("bot_flood"), (120, 300))
        self.assertEqual(counts("patient_bots"), (120, 200))
        self.assertEqual(counts("legit_flash"), (300, 20))
        self.assertEqual(counts("jittery_legit"), (150, 80))

        patient = generate_workload("patient_bots")
        bot_patience = [g.patience for g in patient if g.kind == "bot"]
        legit_patience = [g.patience for g in patient if g.kind == "legit"]
        self.assertGreaterEqual(min(bot_patience), max(legit_patience))

        jittery = generate_workload("jittery_legit")
        self.assertTrue(
            all(g.jitter > 0.35 for g in jittery if g.kind == "legit")
        )


class HonestOutcomeTest(unittest.TestCase):
    """Pin the losses: friction is a tax, not a filter for patient bots."""

    def test_ceremony_sheds_impatient_bot_flood_at_latency_cost(self):
        guests = generate_workload("bot_flood")
        ceremony = simulate("ceremony", guests)
        instant = simulate("instant", guests)
        self.assertLess(ceremony["bot_rate"], 0.2)
        self.assertEqual(instant["bot_rate"], 1.0)
        # ...but legit guests pay ~85 ticks of latency for it.
        self.assertGreater(ceremony["mean_legit_latency"], 50.0)
        self.assertEqual(instant["mean_legit_latency"], 1.0)

    def test_patient_bots_are_not_stopped_by_ceremony(self):
        guests = generate_workload("patient_bots")
        ceremony = simulate("ceremony", guests)
        # Every patient bot is admitted; legit guests are the ones shed.
        self.assertEqual(ceremony["bot_rate"], 1.0)
        self.assertLess(ceremony["legit_rate"], 1.0)
        self.assertGreater(ceremony["bot_share_admitted"], 0.5)
        # Rate limiting concentrated sources is what actually helps here.
        rate = simulate("rate_limit", guests)
        self.assertLess(rate["bot_rate"], ceremony["bot_rate"])
        self.assertEqual(rate["legit_rate"], 1.0)

    def test_ceremony_taxes_legit_flash_hardest(self):
        guests = generate_workload("legit_flash")
        ceremony = simulate("ceremony", guests)
        instant = simulate("instant", guests)
        self.assertEqual(instant["legit_rate"], 1.0)
        self.assertLess(ceremony["legit_rate"], 0.6)

    def test_jittery_legit_pay_retries_bots_do_not(self):
        guests = generate_workload("jittery_legit")
        ceremony = simulate("ceremony", guests)
        self.assertEqual(ceremony["retries"], 150)  # every legit guest
        self.assertGreater(
            ceremony["mean_legit_latency"], ceremony["mean_bot_latency"]
        )
        self.assertGreaterEqual(ceremony["bot_rate"], 0.9)


if __name__ == "__main__":
    unittest.main()
