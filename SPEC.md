# Tea Ceremony Protocol

```text
Independent simulation note                              December 2026
Category: Experimental (simulation only)
Status:   NOT an IETF document. Not an RFC. Not standards-track.
          Not a security product. Do not deploy as anti-abuse defence.
```

## Abstract

The Tea Ceremony Protocol is a simulated admission handshake that replaces
an instant "hello" with a deliberate, slow, multi-step negotiation between
a host and a guest. The host can conduct only a limited number of
ceremonies at once (seat scarcity), each ceremony takes many ticks, one
step requires responding inside a timing window, and one step costs
compute. The question the simulation asks is narrow: does ritual friction
of this shape change *who gets admitted* when legitimate guests and bots
compete for the same seats — and at what cost to the legitimate guests?

This document specifies the model exactly as bound by `CONTRACT.md`. It is
written in an RFC-like style for readability only. It is **explicitly not
an IETF RFC**, was not reviewed by any standards body, defines no wire
format, and must not be cited as one.

## 1. Respectful framing note

Tea ceremonies are real practices, in several cultures, with meanings this
project does not represent. This protocol borrows only a generic *shape* —
a host, a guest, a prepared drink, unhurried ordered steps, attention to
temperature and orientation — as a metaphor for slow negotiation. It makes
**no claim about any real ceremony**: its steps, timings, and rules are
invented for a queueing simulation, are not instructions for, a
description of, or a judgement on any actual practice, and its vocabulary
("whisking", "turning the bowl") is metaphorical. Nothing here should be
read as caricature or as borrowed authority; the metaphor is a design
prompt, and the measurements stand or fall on the simulation alone.

## 2. Terminology

- **Tick**: the discrete time unit of the simulation. A tick has no fixed
  mapping to wall-clock time; all durations are relative.
- **Host**: the admitting party. The host conducts ceremonies and admits
  guests who complete them.
- **Guest**: a party seeking admission. Each guest is labelled `legit` or
  `bot` by the workload generator. The host **cannot observe this label**;
  it exists only so the simulation can score outcomes.
- **Seat**: one of a fixed number of concurrent ceremony slots. A guest
  occupies a seat from the start of their handshake until admission or
  abandonment.
- **Patience**: the maximum ticks from a guest's arrival to admission
  before they abandon.
- **Jitter**: a guest's timing imprecision. Higher jitter means less
  precise responses.
- **Compute**: a guest's relative compute speed. Higher is faster.
- **Source**: an identifier for where a guest comes from (the analogue of
  an IP address or account origin), used only by the `rate_limit` policy.

A guest is the tuple
`(id, kind, arrival, patience, jitter, compute, source)`.

## 3. Parameters

Default configuration (`CeremonyConfig`):

| Parameter        | Default | Meaning                                             |
|------------------|---------|-----------------------------------------------------|
| `seats`          | 24      | Ceremonies the host can conduct concurrently        |
| `ceremony_ticks` | 48      | Base seat occupancy of one ceremony                 |
| `instant_ticks`  | 1       | Seat occupancy of an instant handshake              |
| `pow_work`       | 24.0    | Proof-of-work difficulty (see §7)                   |
| `timing_window`  | 0.35    | Maximum jitter that still hits the temperature step |
| `retry_ticks`    | 12      | Extra in-seat ticks after a missed temperature step |

These values are chosen to make effects visible in a small simulation.
They are **not tuned**, not derived from any real system, and no claim is
made that they are good values.

## 4. Roles

### 4.1 Host

The host maintains a FIFO queue for seats and conducts up to `seats`
ceremonies concurrently. The host applies the same steps, in the same
order, to every guest; it has no identity check, no reputation, no
priority lane, and no way to distinguish a legit guest from a bot. The
host's only levers are seat count, ceremony length, the timing window,
and the compute cost of whisking.

### 4.2 Guest

A guest arrives at their `arrival` tick, waits in the queue, occupies a
seat when one frees, performs the steps, and is admitted on completion.
If waiting plus service would exceed their `patience`, the guest abandons
at patience expiry, freeing the seat at that moment. Guests do not adapt
within a run: they do not learn the timing window, buy more compute, or
change source in response to the policy. (That non-adaptation is a major
limit; see §10.)

## 5. Ceremony steps

A ceremony is the following ordered steps. Per-step tick allocations are
implementation-defined, but at the default configuration they **sum to
`ceremony_ticks` (48)**; the additions in §5.3 and §5.4 come on top.

1. **Greeting / bow.** Mutual acknowledgement; the negotiation opens.
   No check is performed. Its cost is time and a seat, nothing else.
2. **Warming the bowl.** Preparation. Again, cost is seat time only.
3. **Temperature window.** The guest must respond when the water is in
   range — neither early nor late. Modelled as a jitter test: if
   `jitter > timing_window`, the guest misses the window once, spends
   `retry_ticks` (12) extra ticks in the seat, and the miss is counted as
   a retry. The retry is host-guided and always succeeds; a second miss
   never happens. See §5.3.
4. **Whisking.** Entropy mixing at a compute cost: whisking adds
   `ceil(8 / compute)` ticks to seat occupancy. See §5.4.
5. **Turning the bowl.** An orientation proof: the guest demonstrates
   they are following the shared state of the negotiation (the bowl is
   presented turned a specific way and must be turned back). In this
   model it is a step with a duration, not a cryptographic proof — see
   §5.5.
6. **Presenting / accepting.** The host presents, the guest accepts, and
   the guest is admitted. Latency is recorded at this tick.

Total seat occupancy under the `ceremony` policy is therefore:

```text
ceremony_ticks + ceil(8 / compute)            (+ retry_ticks if missed)
= 48 + ceil(8 / compute)                      (+ 12 if jitter > 0.35)
```

### 5.3 The temperature window

The window tests *timing precision*, nothing more. It does not test
humanity, intent, or identity. This matters because of how the workloads
are built: **bots are precise (low jitter) by construction, and some
legit guests are jittery** (notably in the `jittery_legit` scenario). The
window therefore tends to tax exactly the guests it is meant to protect
and wave through the scripted ones. That inversion is a finding of the
model, not a bug in it, and any honest reading of results must state it.
A real deployment analogue — "respond within X ms" — has the same flaw:
scripts are better at deadlines than people on bad networks.

### 5.4 Whisk entropy

Whisking is described as entropy mixing, and in a real protocol this is
where each side would contribute randomness so neither controls the
session keys alone. In this simulation there are no keys and no actual
entropy: whisking is modelled purely as a compute cost,
`ceil(8 / compute)` ticks. It must not be described as providing secrecy,
freshness, or unpredictability. Its only effect here is that slow-compute
guests hold seats longer — which, again, can punish low-end legit devices
more than well-provisioned bots.

### 5.5 Bowl turning

Turning the bowl is an orientation / shared-state proof in the metaphor:
both parties track the same object through the same transformations. In
the model it carries no secret and verifies nothing an attacker could not
also do by following the steps. It is included because multi-step state
is the point of the exercise — a handshake with memory — but as specified
it adds duration, not authentication. A guest who performs every step
correctly is admitted, whatever they are.

### 5.6 Seat scarcity

Seats are the real mechanism. With 24 seats and a ~48+ tick ceremony, the
host admits at most roughly 24 guests per ceremony-length, however many
are queueing. Scarcity converts time into a rationing device: under
flood, admission goes to whoever arrived early and can afford to wait.
Scarcity is indiscriminate — it rations legit guests exactly as it
rations bots — so whether it helps depends entirely on differences in
arrival patterns, patience, jitter, and compute between the populations.
Where those differences do not exist (patient bots, §8.1), scarcity alone
buys nothing except delay for everyone.

## 6. Queueing and abandonment

- One FIFO queue for seats; identical workload for every policy.
- A guest who cannot complete by `arrival + patience` abandons at
  patience expiry, whether still queueing or already in a seat; an
  in-seat abandonment frees the seat at that tick.
- Admission tick minus arrival tick is the guest's **latency**. Latency
  is defined only for admitted guests.

## 7. Policies compared

All four policies run on identical workloads with the same queue:

| Policy       | Seat occupancy                                   | Checks        |
|--------------|--------------------------------------------------|---------------|
| `instant`    | `instant_ticks` (1)                              | none          |
| `ceremony`   | `48 + ceil(8/compute)` (+12 on a window miss)    | timing window |
| `pow`        | `ceil(pow_work / compute)` = `ceil(24/compute)`  | compute only  |
| `rate_limit` | `instant_ticks` (1)                              | ≤3 admissions per `source` per 100 ticks; excess wait in queue, patience still applies |

`instant` is the baseline hello. `pow` is a proof-of-work handshake:
friction priced in compute instead of ritual time. `rate_limit` is the
conventional source-based throttle. `ceremony` is the subject. No policy
inspects guest kind; kind is scoring-only.

## 8. Abuse considerations

### 8.1 Patient bots

If bots wait as long as legit guests (`patient_bots` scenario), patience
stops being a filter. The ceremony then admits bots and legit guests in
queue order, merely slower. Any benefit claimed for the ceremony under
impatient-bot workloads must be re-stated as conditional on bot
impatience — an assumption about the attacker, not a property of the
protocol. Attackers who can wait, wait.

### 8.2 Precise scripted timing

Scripted guests hit timing windows better than humans. Bots in these
workloads have low jitter by construction, so the temperature window
almost never retries a bot, while jittery legit guests pay +12 ticks and
hold seats longer. A timing-precision gate is thus an anti-signal: it
selects *for* automation. Results from `jittery_legit` must be reported
alongside any favourable scenario, not instead of it.

### 8.3 Seat squatting

A guest who takes a seat and proceeds as slowly as allowed — low compute
whisking, a deliberate window miss for the retry — holds one of only 24
seats for the maximum duration. Twenty-four squatters can therefore
occupy the entire host for a full ceremony length, and repeat. The model
has no proof-of-progress, no seat preemption, and no penalty for slow
completion beyond the guest's own patience; a squatter with high patience
is indistinguishable from a slow legit guest. Seat scarcity cuts both
ways: it is the defence and the denial-of-service surface.

### 8.4 Distributed sources

`rate_limit` assumes bots share few sources, so a per-source cap bites.
Bots distributed across many sources (a botnet, residential proxies, many
accounts) each stay under the cap and the policy degrades to `instant`.
Conversely, legit guests sharing one source (NAT, a school or office
egress) are throttled as if they were one abuser. The `ceremony` policy
is source-agnostic, which avoids both failure modes but also gives up the
one signal `rate_limit` uses; source-agnostic is not the same as
effective.

### 8.5 Ceremony-as-DoS against legit guests

The ceremony taxes everyone, including during a legit surge
(`legit_flash`) or a bot flood (`bot_flood`). Under flood, seats fill
with whoever queued first; legit guests arriving later wait behind bots,
exceed their patience, and abandon — the friction has become a
denial-of-service amplifier against the population it was meant to
protect, while `instant` would have admitted them in a tick. Slow
admission is only defensible if the population it slows down is mostly
the abusive one; when it is not, the ceremony is the outage. Legit
admission rate and legit latency under flood are therefore first-class
results, not footnotes.

### 8.6 Compute asymmetry

Both whisking and `pow` price admission in compute. Well-provisioned
bots pay less, in ticks, than legit guests on low-end devices. Any
compute-priced friction inherits the attacker's hardware budget as an
advantage; the `jittery_legit` scenario (legit low compute, bots fast)
exists to make that visible.

### 8.7 What is not defended

No identity, no Sybil resistance beyond seat time, no authentication, no
confidentiality, no replay protection, no protection against a guest who
simply performs the ceremony correctly. A completed ceremony proves only
that someone spent the time and compute.

## 9. Measurement rules

Benchmarks (`bench/bench.py`) follow these rules; results that break them
are not comparable and should not be quoted.

1. **Real core only.** The benchmark runs against the actual `tea.core`
   implementation. If the core is absent, the benchmark refuses (exit 2)
   and writes nothing. Results are never fabricated, interpolated, or
   carried over from another run.
2. **Full grid.** Every scenario (`normal`, `bot_flood`, `patient_bots`,
   `legit_flash`, `jittery_legit`) × every policy (`ceremony`,
   `instant`, `pow`, `rate_limit`) × seeds 42, 43, 44, 45, 46 — 100 runs.
   No cherry-picked subsets in headline claims.
3. **Identical workloads.** For a given scenario and seed, each policy
   sees the same generated guests (freshly generated per policy so no
   policy can mutate another's workload).
4. **Deterministic.** Workload generation is seeded; the same seed
   reproduces the same guests and the same metrics.
5. **Metrics.** Each run reports: policy, totals by kind, admitted by
   kind, `legit_rate` and `bot_rate` (admitted ÷ total of that kind,
   0.0 if none), `bot_share_admitted` (bots as a share of all admitted),
   abandoned by kind, retries, mean and p95 legit latency, mean bot
   latency, `host_busy_ticks`, `utilisation`
   (`busy / (seats × makespan)`), and `makespan`. Latency is
   admission tick − arrival tick, admitted guests only.
6. **Raw plus aggregate.** `bench/results.json` contains every raw run
   and per-(scenario, policy) means across seeds. Quote aggregates with
   the seed count; keep raw runs available for inspection.
7. **Report the losses.** Scenarios where the ceremony hurts legit
   guests (expected: `patient_bots`, `jittery_legit`, `legit_flash`, and
   legit outcomes under `bot_flood`) are reported with the same prominence
   as any scenario where it helps.

## 10. Honest limits

- **Simulation only.** Discrete ticks, invented distributions for
  patience, jitter, and compute, and a single host with a FIFO queue.
  Nothing here measures a real network, real users, or real bots.
- **Bots are precise and legit guests may be jittery, by construction.**
  The temperature window's behaviour follows from that assumption; reverse
  the assumption and the conclusion reverses. The assumption is realistic
  for scripted timing, but it is still an assumption.
- **No adaptation.** Guests do not react to the policy within a run. Real
  attackers would: wait longer, distribute sources, add compute, squat
  seats. Each abuse case in §8 is a direction adaptation would take.
- **No cryptography.** Whisk "entropy" and bowl-turn "proof" are
  metaphors with durations attached (§5.4, §5.5). They authenticate
  nobody and protect nothing.
- **Friction is a tax on legit guests too** — latency, seat time,
  abandonment under surge — and may fall hardest on low-compute,
  high-jitter, low-patience legit guests, which can correlate with poor
  connectivity or older devices. A slow ritual is also an accessibility
  cost; this model does not measure who it excludes.
- **Parameters are untuned** (§3). Different seats, ceremony length, or
  window could change outcomes; the benchmark fixes them so policies are
  comparable, not because they are optimal.
- **Kind labels are scoring-only.** Real systems never know which guests
  were bots; metrics like `bot_share_admitted` are knowable here only
  because the simulation cheats.

## 11. IANA considerations

None. This document requests no registries, code points, or port numbers,
because it is not an IETF document and defines no interoperable protocol.

## 12. References

- `CONTRACT.md` in this repository — the binding model this spec
  describes. Where this document and the contract disagree, the contract
  wins and this document is wrong.
