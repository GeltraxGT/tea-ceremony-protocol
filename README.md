# Tea Ceremony Protocol

A ritual handshake as anti-abuse friction: instead of an instant hello, a
guest is admitted through a deliberate, slow, multi-step ceremony. Seats are
scarce, the water must be in its temperature window, whisking costs compute,
and the bowl is turned before it is presented.

**Live demo:** https://geltraxgt.github.io/tea-ceremony-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF, not a standard,
not a security product)

> A note on framing: this borrows a *shape* — host and guest, warming,
> waiting for the right temperature, whisking, turning the bowl — respectfully,
> as a design metaphor for admission friction. It is not a depiction of, or a
> claim about, any real ceremony or tradition.

![Demo](docs/screenshots/demo.png)
![Bot flood under ceremony](docs/screenshots/ceremony.gif)

## The idea

Instant handshakes are free, so floods are free. A ceremony makes admission
cost *time in a scarce seat*: the host can conduct only so many ceremonies at
once, each takes 48 ticks of ordered steps (greeting, warming the bowl,
temperature window, whisking, turning the bowl, presenting), whisking adds a
compute cost, and missing the temperature window costs a host-guided retry.
Guests who won't wait abandon. The question the benchmark answers honestly:
who does the friction actually tax?

## Benchmark (real run, `bench/results.json`, 5 seeds averaged)

Legit admitted / bot admitted / mean legit latency (ticks):

| scenario | ceremony | instant | proof-of-work | rate limit |
|---|---|---|---|---|
| normal | 1.000 / 1.000 / 56.8 | 1.000 / 1.000 / 1.0 | 1.000 / 1.000 / 25.4 | 1.000 / 1.000 / 1.5 |
| bot flood | **1.000 / 0.052** / 85.5 | 1.000 / 1.000 / 1.0 | 1.000 / 1.000 / 25.4 | 1.000 / 0.200 / 1.2 |
| patient bots | 0.835 / **1.000** / 158.4 | 1.000 / 1.000 / 1.0 | 1.000 / 1.000 / 25.5 | **1.000 / 0.674** / 1.8 |
| legit flash | **0.491** / 0.060 / 187.9 | 1.000 / 1.000 / 1.0 | 0.988 / 0.410 / 114.7 | 1.000 / 0.840 / 13.0 |
| jittery legit | 1.000 / 0.950 / 133.7 | 1.000 / 1.000 / 1.0 | 1.000 / 1.000 / 51.7 | 1.000 / 0.807 / 1.6 |

## Honest reading

- **Against impatient floods, ceremony is the strongest filter here:** bot
  admission 0.052 vs instant/PoW 1.000, legit still 1.000. But it is not free
  — legit mean latency 85.5 ticks vs 1.0, and host utilisation 0.77 vs 0.03.
  In normal traffic it buys nothing at all: everyone is admitted anyway,
  just ~57x slower.
- **Patient bots defeat it completely.** If bots wait as long as guests,
  ceremony admits 100% of them and legit admission *falls* to 0.835 — the
  seats fill with patient bots and real guests abandon. Friction taxes
  whoever has less patience, not whoever is abusive. Rate limiting, boring
  as it is, is what helps there (bot 0.674, legit 1.000, latency 1.8).
- **A legit surge is ceremony's worst case:** only 0.491 of real guests get
  in. Slow admission is a self-inflicted denial of service exactly when
  demand is genuine.
- **The temperature window taxes the wrong side.** Bots are precise by
  construction; jittery legit guests all miss the window once (150 retries)
  while bots sail through (bot admission 0.950). Any timing-precision test
  favours scripts over humans on bad connections.
- Proof-of-work has the mirror-image flaw: it costs fast hardware least, so
  bot latency (11.4) is *lower* than legit (25.4) in normal traffic.

Seat scarcity is the real mechanism; the ritual steps are how the seat time
is spent. Nothing here authenticates anyone.

## Run it

```sh
./bin/tea-ceremony demo
./bin/tea-ceremony sim --scenario bot_flood --policy ceremony
./bin/tea-ceremony bench        # rewrites bench/results.json
python3 -m unittest discover -s tests -v
```

Python 3.10+, standard library only.

## Honest limits

Simulation only: invented ticks, patience, jitter and compute distributions;
bots are precise/fast and share few sources by construction (a distributed
botnet also weakens the rate-limit baseline — not modelled); no real network,
identity, or cryptography; whisking "entropy" is a compute cost, not secrecy;
bowl turning proves sequence-following, not humanity. The demo mirrors the
model in-browser at smaller scale (6 seats vs 24); benchmark numbers come
from the Python core.

## Future work

Adaptive ceremony length (shorten under legit surge), seat reservation for
returning guests, distributed-source scenarios, patience-aware admission,
second implementation against the SPEC.

MIT. Crazy slate 8 — signals and slow systems. GeltraxGT only.
