# Tea Ceremony Protocol — binding contract

A ritual handshake as anti-abuse friction: deliberate, slow, multi-step
negotiation instead of an instant hello. Borrowed respectfully as a shape —
host and guest roles, temperature windows, whisking, turning the bowl — not a
claim about any real ceremony, and not a security product. Simulation only,
labelled as such. Crazy slate 8, GeltraxGT only.

## Model (Slice A implements exactly this)
Discrete ticks. A `Guest` has: `id:int, kind:str ("legit"|"bot"),
arrival:int, patience:int (max ticks from arrival to admission before
abandoning), jitter:float (timing imprecision), compute:float (relative
compute speed), source:str`.
`CeremonyConfig`: `seats=24` (host can conduct this many ceremonies /
handshakes concurrently), `ceremony_ticks=48`, `instant_ticks=1`,
`pow_work=24.0`, `timing_window=0.35`, `retry_ticks=12`.
`ceremony_steps() -> list[dict]` returns the ordered steps with
`name, ticks, purpose`: greeting/bow, warming the bowl, temperature window
(wait until water is in range — respond neither early nor late), whisking
(entropy mixing, compute cost), turning the bowl (orientation proof),
presenting/accepting. Step ticks sum to `ceremony_ticks` at default config
(document any scaling).
Policies on identical workload, FIFO queue for seats:
- `instant`: 1 tick in a seat, no timing/compute checks.
- `ceremony`: occupies a seat `ceremony_ticks`; whisking adds
  `ceil(8/compute)` ticks; if `jitter > timing_window` the temperature step
  is missed once: +`retry_ticks` in-seat and counted as a retry (second miss
  never happens — the retry is host-guided). Bots are precise (low jitter)
  by construction in workloads; say so.
- `pow`: occupies a seat `ceil(pow_work/compute)` ticks (proof-of-work
  handshake), no timing check.
- `rate_limit`: instant handshake, but at most 3 admissions per `source`
  per 100 ticks (excess wait in queue, patience still applies).
Guests abandon when waiting+service would exceed patience (check at seat
assignment and during service: if completion - arrival > patience, they
abandon at patience expiry, freeing the seat then — implement event-style or
tick loop; either is fine if deterministic and documented).
Metrics dict from `simulate(policy, guests, config=None) -> dict`:
policy, total, legit_total, bot_total, legit_admitted, bot_admitted,
legit_rate, bot_rate, bot_share_admitted, legit_abandoned, bot_abandoned,
retries, mean_legit_latency, p95_legit_latency, mean_bot_latency,
host_busy_ticks, utilisation (busy/(seats*makespan)), makespan.
Latency = admission tick - arrival. Rates are admitted/total of kind
(0.0 if none). All JSON-serialisable.
`generate_workload(scenario, seed=42) -> list[Guest]`, deterministic,
scenarios: `normal` (mostly legit, few bots), `bot_flood` (many impatient
bots + steady legit), `patient_bots` (bots wait as long as legit),
`legit_flash` (legit surge, few bots), `jittery_legit` (legit high jitter /
low compute, bots precise/fast). Bots share few sources except where a
scenario says distributed — document per scenario.
`POLICIES = ("ceremony", "instant", "pow", "rate_limit")`.
Files: `tea/__init__.py`, `tea/core.py`, `tests/test_core.py`
(unittest, stdlib only, Python 3.10+).

## Slice B — SPEC + bench + CLI
`SPEC.md` RFC-style (explicitly not IETF): roles, steps, temperature window,
whisk entropy, bowl turning, seat scarcity, abuse (patient bots, precise
scripted timing, seat squatting, distributed sources, ceremony-as-DoS
against legit guests), measurement rules, honest limits, respectful framing
note. `bench/bench.py` runs all scenarios x policies x seeds 42..46 against
the real core, writes `bench/results.json`; if core absent, refuse (exit 2),
never fabricate. `bin/tea-ceremony` CLI: `demo|bench|sim [--scenario X]
[--policy Y]`, exit 0 ok / 2 usage-or-refusal / 1 error. Tests
`tests/test_bench_cli.py` pass without core (skip/refusal) and with it.

## Slice C — demo
`web/index.html` + `web/tea.js` (+ inline CSS ok), root `index.html`
redirect to `web/`. Self-contained, zero external resources. Animated
ceremony steps (host/guest, bowl, whisk, temperature gauge, bowl turn),
queue of guests vs bot flood toggle, policy toggle (ceremony vs instant vs
PoW counters), status in words, honest "in-browser simulation" label,
loading state, keyboard + reduced-motion support, respectful visual framing
(no caricature). Tests `tests/test_demo.py`: files exist, no external URLs,
label present.

## Integration (coordinator)
Merge PRs only after green CI (3.10 + 3.12). Run real benchmark, commit
results.json, screenshots/GIF via headless Chromium + ffmpeg, full README
with honest losses, exec-bit fix if API push drops it, fresh-clone
verification, Pages 200. No backdating, no credentials, Geltrax69 untouched.
