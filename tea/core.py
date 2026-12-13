"""Tea Ceremony Protocol -- simulation core (Slice A).

A ritual handshake as anti-abuse friction: deliberate, slow, multi-step
negotiation instead of an instant hello. The shape is borrowed respectfully
(host and guest roles, a temperature window, whisking, turning the bowl);
this is not a claim about any real ceremony and not a security product.
Simulation only, labelled as such.

Honest model notes (binding, per CONTRACT.md):

* The ceremony is a *tax on everyone*, not authentication. It occupies a
  scarce seat for a long time, so under load it delays and sheds legitimate
  guests too -- sometimes more than bots.
* Bots in the generated workloads are precise (low timing ``jitter``) and
  usually fast (high ``compute``) *by construction*. Scripted timing is
  exactly what a machine is good at, so the temperature-window timing check
  does not stop them; it mainly catches jittery legitimate guests.
* Patient bots are not stopped by timing or duration at all. If a bot is
  willing to wait as long as a legitimate guest, the ceremony admits it.
  The only policy here that bites on concentrated bot traffic is
  ``rate_limit``, and only while bots share few sources.
* A guest who starts a ceremony they cannot finish within their patience
  squats in the seat until their patience expires, then abandons and frees
  it. Seat scarcity is therefore itself an abuse surface.

Time is discrete ticks. The simulation is event-driven and deterministic:
guests are served FIFO by ``(arrival, id)`` (for ``rate_limit``, FIFO among
guests currently eligible under the per-source cap -- a rate-limited guest
keeps their queue place but does not block other sources behind them).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

__all__ = [
    "Guest",
    "CeremonyConfig",
    "POLICIES",
    "ceremony_steps",
    "simulate",
    "generate_workload",
    "SCENARIOS",
]

POLICIES = ("ceremony", "instant", "pow", "rate_limit")

SCENARIOS = ("normal", "bot_flood", "patient_bots", "legit_flash", "jittery_legit")

# Rate-limit policy constants (contract: at most 3 admissions per source
# per 100 ticks).
RATE_LIMIT_MAX = 3
RATE_LIMIT_WINDOW = 100

_KINDS = ("legit", "bot")


@dataclass(frozen=True)
class Guest:
    """One guest attempting admission.

    ``patience`` is the maximum ticks from arrival to admission before
    abandoning. ``jitter`` is timing imprecision (compared against the
    config's ``timing_window``). ``compute`` is relative compute speed
    (1.0 = reference; higher is faster). ``source`` groups guests for the
    rate-limit policy.
    """

    id: int
    kind: str  # "legit" | "bot"
    arrival: int
    patience: int
    jitter: float
    compute: float
    source: str


@dataclass(frozen=True)
class CeremonyConfig:
    """Host / policy parameters.

    ``seats`` is how many ceremonies (handshakes) the host can conduct
    concurrently. ``ceremony_ticks`` is the base ceremony duration before
    the whisking compute cost and any temperature-window retry.
    """

    seats: int = 24
    ceremony_ticks: int = 48
    instant_ticks: int = 1
    pow_work: float = 24.0
    timing_window: float = 0.35
    retry_ticks: int = 12


# Ordered ceremony steps at the default config (ticks sum to 48).
# (name, ticks at default ceremony_ticks=48, purpose)
_STEP_TABLE = (
    (
        "greeting_bow",
        6,
        "Host and guest acknowledge each other; the handshake opens "
        "deliberately rather than instantly.",
    ),
    (
        "warming_the_bowl",
        8,
        "The bowl is warmed and prepared; the guest waits while the host "
        "sets up shared state.",
    ),
    (
        "temperature_window",
        12,
        "Wait until the water is in range and respond neither early nor "
        "late; missing the window (jitter above the timing window) costs "
        "one host-guided retry.",
    ),
    (
        "whisking",
        10,
        "Entropy mixing: both sides contribute freshness while the guest "
        "pays a compute cost that scales inversely with compute speed.",
    ),
    (
        "turning_the_bowl",
        6,
        "Orientation proof: the guest turns the bowl as instructed, "
        "showing they followed the sequence rather than replaying a blob.",
    ),
    (
        "presenting_accepting",
        6,
        "The bowl is presented and accepted; the guest is admitted.",
    ),
)

_DEFAULT_CEREMONY_TICKS = 48


def ceremony_steps(config: CeremonyConfig | None = None) -> list[dict]:
    """Return the ordered ceremony steps as ``{name, ticks, purpose}`` dicts.

    At the default config the step ticks sum to ``ceremony_ticks`` (48).
    For a non-default ``ceremony_ticks`` each step is scaled
    proportionally (largest-remainder rounding, minimum 1 tick per step
    when the total allows) so the ticks still sum exactly to
    ``config.ceremony_ticks``.
    """
    cfg = config if config is not None else CeremonyConfig()
    total = cfg.ceremony_ticks
    if total < 0:
        raise ValueError("ceremony_ticks must be >= 0")
    if total == _DEFAULT_CEREMONY_TICKS:
        ticks = [t for _, t, _ in _STEP_TABLE]
    elif total == 0:
        ticks = [0] * len(_STEP_TABLE)
    else:
        raw = [t * total / _DEFAULT_CEREMONY_TICKS for _, t, _ in _STEP_TABLE]
        ticks = [int(math.floor(r)) for r in raw]
        # Largest-remainder distribution so the sum is exact.
        remainder = total - sum(ticks)
        order = sorted(
            range(len(raw)), key=lambda i: (-(raw[i] - ticks[i]), i)
        )
        for i in order[:remainder]:
            ticks[i] += 1
        # Keep every step present when the total allows it, stealing from
        # the currently longest step.
        if total >= len(_STEP_TABLE):
            for i in range(len(ticks)):
                if ticks[i] == 0:
                    donor = max(range(len(ticks)), key=lambda j: ticks[j])
                    ticks[donor] -= 1
                    ticks[i] += 1
    return [
        {"name": name, "ticks": t, "purpose": purpose}
        for (name, _, purpose), t in zip(_STEP_TABLE, ticks)
    ]


def _validate_config(cfg: CeremonyConfig) -> None:
    if cfg.seats < 1:
        raise ValueError("seats must be >= 1")
    if cfg.ceremony_ticks < 0 or cfg.instant_ticks < 0 or cfg.retry_ticks < 0:
        raise ValueError("tick counts must be >= 0")
    if cfg.pow_work < 0:
        raise ValueError("pow_work must be >= 0")
    if cfg.timing_window < 0:
        raise ValueError("timing_window must be >= 0")


def _validate_guest(guest: Guest) -> None:
    if guest.kind not in _KINDS:
        raise ValueError(f"guest kind must be one of {_KINDS}, got {guest.kind!r}")
    if guest.patience < 0:
        raise ValueError("patience must be >= 0")
    if guest.jitter < 0:
        raise ValueError("jitter must be >= 0")
    if guest.compute <= 0:
        raise ValueError("compute must be > 0")


def _service_ticks(policy: str, guest: Guest, cfg: CeremonyConfig) -> tuple[int, bool]:
    """Seat occupancy ticks for ``guest`` under ``policy``.

    Returns ``(ticks, missed_temperature_window)``. The ceremony duration
    is ``ceremony_ticks + ceil(8 / compute)`` for whisking, plus
    ``retry_ticks`` if the guest's jitter misses the temperature window
    (once only; the retry is host-guided, so a second miss never happens).
    """
    if policy == "instant" or policy == "rate_limit":
        return cfg.instant_ticks, False
    if policy == "pow":
        return math.ceil(cfg.pow_work / guest.compute), False
    # ceremony
    ticks = cfg.ceremony_ticks + math.ceil(8 / guest.compute)
    missed = guest.jitter > cfg.timing_window
    if missed:
        ticks += cfg.retry_ticks
    return ticks, missed


def _temperature_miss_offset(cfg: CeremonyConfig) -> int:
    """Ticks into the ceremony at which a temperature miss is known.

    The miss is discovered at the end of the temperature-window step, so a
    guest who abandons before that point never incurs (or is counted for)
    a retry.
    """
    steps = ceremony_steps(cfg)
    offset = 0
    for step in steps:
        offset += step["ticks"]
        if step["name"] == "temperature_window":
            return offset
    return offset  # pragma: no cover - table always contains the step


def _p95(values: list[int]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = math.ceil(0.95 * len(ordered))
    return float(ordered[max(0, rank - 1)])


def simulate(
    policy: str, guests: list[Guest], config: CeremonyConfig | None = None
) -> dict:
    """Simulate ``policy`` on ``guests`` and return a metrics dict.

    Policies (identical workload, FIFO queue for seats):

    * ``instant``: ``instant_ticks`` in a seat, no timing/compute checks.
    * ``ceremony``: ``ceremony_ticks`` in a seat plus whisking
      ``ceil(8 / compute)``; jitter above ``timing_window`` misses the
      temperature window once, adding ``retry_ticks`` in-seat and counting
      one retry (host-guided retry, never a second miss). Precise bots are
      not caught by this -- see the module docstring.
    * ``pow``: ``ceil(pow_work / compute)`` ticks in a seat, no timing
      check. Fast-compute bots pay the least.
    * ``rate_limit``: instant handshake, but at most 3 admissions per
      ``source`` per 100 ticks (sliding window over admission ticks:
      an admission at tick ``t`` counts prior admissions in
      ``(t - 100, t]``, including guests currently in a seat who will be
      admitted). Excess guests wait in queue; patience still applies.
      FIFO is honoured among eligible guests, so a rate-limited guest
      does not head-of-line block other sources.

    Abandonment: a guest abandons when admission would exceed their
    patience (``completion - arrival > patience``). Waiting guests abandon
    at patience expiry in the queue. Guests already in a seat abandon at
    patience expiry, freeing the seat then (seat squatting is modelled,
    not optimised away).

    Latency is ``admission tick - arrival`` for admitted guests.
    ``makespan`` is the span from first arrival to the last admission or
    abandonment (0 for an empty workload); ``utilisation`` is
    ``host_busy_ticks / (seats * makespan)`` (0.0 when makespan is 0).
    ``host_busy_ticks`` counts actual seat occupancy, including time
    squatted by guests who ultimately abandon. All values are
    JSON-serialisable. The input list is not mutated.
    """
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {POLICIES}, got {policy!r}")
    cfg = config if config is not None else CeremonyConfig()
    _validate_config(cfg)
    guests = list(guests)
    for guest in guests:
        _validate_guest(guest)

    legit_total = sum(1 for g in guests if g.kind == "legit")
    bot_total = len(guests) - legit_total

    admitted = {"legit": 0, "bot": 0}
    abandoned = {"legit": 0, "bot": 0}
    latencies: dict[str, list[int]] = {"legit": [], "bot": []}
    retries = 0
    host_busy_ticks = 0

    if not guests:
        return _metrics(
            policy, cfg, legit_total, bot_total, admitted, abandoned,
            latencies, retries, host_busy_ticks, makespan=0,
        )

    pending = sorted(guests, key=lambda g: (g.arrival, g.id))
    first_arrival = pending[0].arrival
    last_event = first_arrival
    now = first_arrival
    next_arrival = 0
    queue: list[Guest] = []
    # In-service entries: dicts with guest, start, end, will_admit, missed.
    in_service: list[dict] = []
    # Admission ticks per source (completed admissions only; in-service
    # projected admissions are counted separately for rate_limit).
    admission_ticks: dict[str, list[int]] = {}
    miss_offset = _temperature_miss_offset(cfg)

    def record_completion(entry: dict) -> None:
        nonlocal last_event, retries
        guest = entry["guest"]
        last_event = max(last_event, entry["end"])
        if entry["missed"] and entry["end"] >= entry["start"] + miss_offset:
            retries += 1
        if entry["will_admit"]:
            admitted[guest.kind] += 1
            latencies[guest.kind].append(entry["end"] - guest.arrival)
            admission_ticks.setdefault(guest.source, []).append(entry["end"])
        else:
            abandoned[guest.kind] += 1

    def rate_limit_eligible(guest: Guest, start: int, duration: int) -> bool:
        admission = start + duration
        count = 0
        for tick in admission_ticks.get(guest.source, ()):
            if admission - RATE_LIMIT_WINDOW < tick <= admission:
                count += 1
        for entry in in_service:
            other = entry["guest"]
            if (
                entry["will_admit"]
                and other.source == guest.source
                and admission - RATE_LIMIT_WINDOW < entry["end"] <= admission
            ):
                count += 1
        return count < RATE_LIMIT_MAX

    def rate_limit_next_start(guest: Guest, duration: int) -> int | None:
        """Earliest start tick at which ``guest`` could become eligible."""
        ticks = sorted(admission_ticks.get(guest.source, ()))
        ticks += sorted(
            entry["end"]
            for entry in in_service
            if entry["will_admit"] and entry["guest"].source == guest.source
        )
        ticks.sort()
        if len(ticks) < RATE_LIMIT_MAX:
            return None
        # The (len - MAX)-th oldest admission must age out of the window:
        # admission at tick + WINDOW no longer counts it.
        freeing = ticks[len(ticks) - RATE_LIMIT_MAX]
        return freeing + RATE_LIMIT_WINDOW - duration

    while next_arrival < len(pending) or queue or in_service:
        # Arrivals join the queue.
        while next_arrival < len(pending) and pending[next_arrival].arrival <= now:
            queue.append(pending[next_arrival])
            next_arrival += 1

        # Completions / in-seat abandonments free seats at their end tick.
        still_busy = []
        for entry in in_service:
            if entry["end"] <= now:
                record_completion(entry)
            else:
                still_busy.append(entry)
        in_service = still_busy

        # Waiting guests whose patience has expired abandon in the queue.
        # (Expiry == now with a positive service duration can never be
        # admitted in time; a zero-duration service still could.)
        waiting = []
        for guest in queue:
            duration, _ = _service_ticks(policy, guest, cfg)
            expiry = guest.arrival + guest.patience
            if expiry < now or (expiry == now and duration > 0):
                abandoned[guest.kind] += 1
                last_event = max(last_event, expiry)
            else:
                waiting.append(guest)
        queue = waiting

        # Assign free seats, FIFO (among rate-limit-eligible guests).
        while len(in_service) < cfg.seats and queue:
            chosen_index = None
            chosen_duration = 0
            chosen_missed = False
            for index, guest in enumerate(queue):
                duration, missed = _service_ticks(policy, guest, cfg)
                if policy == "rate_limit" and not rate_limit_eligible(
                    guest, now, duration
                ):
                    continue
                chosen_index = index
                chosen_duration = duration
                chosen_missed = missed
                break
            if chosen_index is None:
                break
            guest = queue.pop(chosen_index)
            completion = now + chosen_duration
            will_admit = completion - guest.arrival <= guest.patience
            end = completion if will_admit else guest.arrival + guest.patience
            host_busy_ticks += end - now
            entry = {
                "guest": guest,
                "start": now,
                "end": end,
                "will_admit": will_admit,
                "missed": chosen_missed,
            }
            if end <= now:
                # Zero-duration service (or expiry exactly now): resolve
                # immediately so the loop always makes progress.
                record_completion(entry)
            else:
                in_service.append(entry)

        if next_arrival >= len(pending) and not queue and not in_service:
            break

        # Advance to the next event tick.
        candidates: list[int] = []
        if next_arrival < len(pending):
            candidates.append(pending[next_arrival].arrival)
        for entry in in_service:
            candidates.append(entry["end"])
        for guest in queue:
            expiry = guest.arrival + guest.patience
            if expiry > now:
                candidates.append(expiry)
            if policy == "rate_limit" and len(in_service) < cfg.seats:
                duration, _ = _service_ticks(policy, guest, cfg)
                if not rate_limit_eligible(guest, now, duration):
                    nxt = rate_limit_next_start(guest, duration)
                    if nxt is not None and nxt > now:
                        candidates.append(nxt)
        future = [c for c in candidates if c > now]
        if not future:  # pragma: no cover - defensive; loop invariant
            raise RuntimeError("simulation stalled with no future event")
        now = min(future)

    makespan = last_event - first_arrival
    return _metrics(
        policy, cfg, legit_total, bot_total, admitted, abandoned,
        latencies, retries, host_busy_ticks, makespan=makespan,
    )


def _metrics(
    policy: str,
    cfg: CeremonyConfig,
    legit_total: int,
    bot_total: int,
    admitted: dict,
    abandoned: dict,
    latencies: dict,
    retries: int,
    host_busy_ticks: int,
    makespan: int,
) -> dict:
    legit_admitted = admitted["legit"]
    bot_admitted = admitted["bot"]
    total_admitted = legit_admitted + bot_admitted
    legit_lat = latencies["legit"]
    bot_lat = latencies["bot"]
    return {
        "policy": policy,
        "total": legit_total + bot_total,
        "legit_total": legit_total,
        "bot_total": bot_total,
        "legit_admitted": legit_admitted,
        "bot_admitted": bot_admitted,
        "legit_rate": legit_admitted / legit_total if legit_total else 0.0,
        "bot_rate": bot_admitted / bot_total if bot_total else 0.0,
        "bot_share_admitted": (
            bot_admitted / total_admitted if total_admitted else 0.0
        ),
        "legit_abandoned": abandoned["legit"],
        "bot_abandoned": abandoned["bot"],
        "retries": retries,
        "mean_legit_latency": (
            sum(legit_lat) / len(legit_lat) if legit_lat else 0.0
        ),
        "p95_legit_latency": _p95(legit_lat),
        "mean_bot_latency": sum(bot_lat) / len(bot_lat) if bot_lat else 0.0,
        "host_busy_ticks": host_busy_ticks,
        "utilisation": (
            host_busy_ticks / (cfg.seats * makespan) if makespan > 0 else 0.0
        ),
        "makespan": makespan,
    }


def generate_workload(scenario: str, seed: int = 42) -> list[Guest]:
    """Generate a deterministic workload for ``scenario``.

    Bots are precise (jitter 0.01-0.05, far inside the default timing
    window) and fast (compute above 1.0) in every scenario, by
    construction: scripted timing and cheap compute are what bots are
    good at, and the model must not pretend otherwise. Bots share few
    sources in every scenario below (no distributed-source scenario in
    this slice), which is exactly the condition under which
    ``rate_limit`` helps and the ceremony does not.

    Scenarios:

    * ``normal``: 120 legit guests over ~600 ticks, 15 bots. Legit
      sources: 40 households; bots share 3 sources.
    * ``bot_flood``: 120 steady legit guests, 300 impatient bots bursting
      over ~300 ticks from 5 sources.
    * ``patient_bots``: 120 legit guests, 200 bots whose patience matches
      or exceeds legit patience, from 5 sources. Timing/duration friction
      cannot distinguish them; that is the point of the scenario.
    * ``legit_flash``: 300 legit guests surging over ~120 ticks, 20 bots.
      Seat scarcity taxes the legit surge itself.
    * ``jittery_legit``: 150 legit guests with jitter above the timing
      window and slow compute, 80 precise/fast bots from 4 sources. The
      ceremony's retry and whisking costs land on the legit guests.

    Guests are returned sorted by arrival with sequential ids, so FIFO
    order is simply list order. Same ``(scenario, seed)`` always yields
    the identical list.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"scenario must be one of {SCENARIOS}, got {scenario!r}")
    # Per-scenario stream offset; never Python's salted hash().
    rng = random.Random(seed * 1000 + SCENARIOS.index(scenario))

    raw: list[tuple] = []  # (arrival, kind, patience, jitter, compute, source)

    def legit(
        count: int,
        span: int,
        patience: tuple[int, int],
        jitter: tuple[float, float],
        compute: tuple[float, float],
        sources: int,
    ) -> None:
        for _ in range(count):
            raw.append(
                (
                    rng.randrange(span + 1),
                    "legit",
                    rng.randint(*patience),
                    rng.uniform(*jitter),
                    rng.uniform(*compute),
                    f"legit-{rng.randrange(sources)}",
                )
            )

    def bots(
        count: int,
        span: int,
        patience: tuple[int, int],
        compute: tuple[float, float],
        sources: int,
    ) -> None:
        for _ in range(count):
            raw.append(
                (
                    rng.randrange(span + 1),
                    "bot",
                    rng.randint(*patience),
                    rng.uniform(0.01, 0.05),  # precise by construction
                    rng.uniform(*compute),
                    f"bot-{rng.randrange(sources)}",
                )
            )

    if scenario == "normal":
        legit(120, 600, (180, 300), (0.05, 0.30), (0.7, 1.3), sources=40)
        bots(15, 600, (60, 120), (1.5, 3.0), sources=3)
    elif scenario == "bot_flood":
        legit(120, 600, (180, 300), (0.05, 0.30), (0.7, 1.3), sources=40)
        bots(300, 300, (40, 90), (1.5, 3.0), sources=5)
    elif scenario == "patient_bots":
        legit(120, 600, (180, 300), (0.05, 0.30), (0.7, 1.3), sources=40)
        bots(200, 400, (300, 600), (1.5, 3.0), sources=5)
    elif scenario == "legit_flash":
        legit(300, 120, (180, 360), (0.05, 0.30), (0.7, 1.3), sources=100)
        bots(20, 120, (60, 120), (1.5, 3.0), sources=3)
    elif scenario == "jittery_legit":
        legit(150, 600, (240, 420), (0.40, 0.90), (0.3, 0.7), sources=50)
        bots(80, 400, (120, 240), (2.0, 4.0), sources=4)

    raw.sort(key=lambda item: item[0])
    return [
        Guest(
            id=index,
            kind=kind,
            arrival=arrival,
            patience=patience,
            jitter=jitter,
            compute=compute,
            source=source,
        )
        for index, (arrival, kind, patience, jitter, compute, source) in enumerate(raw)
    ]
