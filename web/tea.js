"use strict";
/* Tea Ceremony Protocol — in-browser simulation.
   Mirrors CONTRACT.md at demo scale: 6 seats shown (model uses 24),
   ceremony 48 ticks + whisk compute + one host-guided temperature retry,
   instant 1 tick, proof-of-work ceil(24 / compute) ticks.
   Bots are precise (low jitter) and faster at compute by construction;
   in a flood they are also impatient. That is the honest shape of the model. */

var SEATS = 6;
var CEREMONY_STEPS = [
  { key: "greeting",    name: "Greeting",          ticks: 6,
    why: "Host and guest acknowledge each other. Deliberate, not instant." },
  { key: "warming",     name: "Warming the bowl",  ticks: 8,
    why: "The bowl is warmed so the tea is not shocked. Seat time is spent." },
  { key: "temperature", name: "Temperature window", ticks: 10,
    why: "Respond neither early nor late: the water must be in range (70–80°C here)." },
  { key: "whisking",    name: "Whisking",          ticks: 12,
    why: "Entropy mixing with a compute cost: slower guests whisk longer." },
  { key: "turning",     name: "Turning the bowl",  ticks: 6,
    why: "Orientation proof — the bowl is turned before it is offered." },
  { key: "presenting",  name: "Presenting",        ticks: 6,
    why: "The bowl is presented and accepted. Admission complete." }
];
var TIMING_WINDOW = 0.35, RETRY_TICKS = 12, POW_WORK = 24.0;
var TEMP_MIN = 40, TEMP_MAX = 95, WINDOW_LO = 70, WINDOW_HI = 80;

/* Deterministic RNG so a reset replays the same arrivals. */
var rngState = 42;
function rng() {
  rngState = (rngState * 1103515245 + 12345) % 2147483648;
  return rngState / 2147483648;
}

var state = null;
var timer = null;
var tickMs = 120;
var reducedMotion = false;

function $(id) { return document.getElementById(id); }

function makeGuest(kind, tick) {
  var flood = state.scenario === "flood";
  var g = {
    id: state.nextId++,
    kind: kind,
    arrival: tick,
    patience: kind === "guest" ? 240 : (flood ? 70 : 100),
    jitter: kind === "guest" ? 0.08 + rng() * 0.55 : 0.02 + rng() * 0.12,
    compute: kind === "guest" ? 0.7 + rng() * 0.6 : 1.6 + rng() * 1.4,
    segments: null, segIndex: 0, segProgress: 0, seatedAt: null, retried: false
  };
  return g;
}

function planFor(g) {
  if (state.policy === "instant") {
    return [{ key: "hello", name: "Instant hello", ticks: 1,
              why: "One tick, no checks. Everyone is admitted at once." }];
  }
  if (state.policy === "pow") {
    return [{ key: "pow", name: "Proof-of-work",
              ticks: Math.max(1, Math.ceil(POW_WORK / g.compute)),
              why: "Hashing until the work is done. Faster hardware finishes sooner." }];
  }
  var segs = CEREMONY_STEPS.map(function (s) {
    return { key: s.key, name: s.name, ticks: s.ticks, why: s.why };
  });
  segs[3].ticks += Math.ceil(8 / g.compute); /* whisking compute cost */
  if (g.jitter > TIMING_WINDOW) {
    segs[2].ticks += RETRY_TICKS; /* missed window once, host-guided retry */
    segs[2].retry = true;
    g.retried = true;
  }
  return segs;
}

function reset(announce) {
  rngState = 42;
  state = {
    scenario: state ? state.scenario : "normal",
    policy: state ? state.policy : "ceremony",
    tick: 0, nextId: 1, queue: [], seats: [],
    counts: { guestTotal: 0, botTotal: 0, guestAdmitted: 0, botAdmitted: 0,
              guestAbandoned: 0, botAbandoned: 0, retries: 0,
              guestLatencySum: 0, botLatencySum: 0 },
    running: state ? state.running : true,
    lastStatus: ""
  };
  for (var i = 0; i < SEATS; i++) state.seats.push(null);
  /* Prefill so the scene is alive immediately. */
  var prefill = state.scenario === "flood"
    ? ["guest","bot","bot","guest","bot","bot","bot","guest","bot","bot","guest","bot"]
    : ["guest","guest","bot","guest","guest","guest"];
  prefill.forEach(function (kind) { arrive(kind); });
  seatGuests();
  render();
  if (announce) setStatus(announce);
}

function arrive(kind) {
  var g = makeGuest(kind, state.tick);
  if (kind === "guest") state.counts.guestTotal++; else state.counts.botTotal++;
  state.queue.push(g);
}

function seatGuests() {
  for (var i = 0; i < SEATS; i++) {
    if (!state.seats[i] && state.queue.length) {
      var g = state.queue.shift();
      g.segments = planFor(g);
      g.segIndex = 0; g.segProgress = 0; g.seatedAt = state.tick;
      if (g.retried) state.counts.retries++;
      state.seats[i] = g;
    }
  }
}

function totalTicks(g) {
  return g.segments.reduce(function (a, s) { return a + s.ticks; }, 0);
}
function elapsedTicks(g) {
  var done = 0;
  for (var i = 0; i < g.segIndex; i++) done += g.segments[i].ticks;
  return done + g.segProgress;
}

function tick() {
  state.tick++;
  /* Arrivals */
  var pGuest = state.scenario === "flood" ? 0.08 : 0.08;
  var pBot = state.scenario === "flood" ? 0.50 : 0.015;
  if (rng() < pGuest) arrive("guest");
  if (rng() < pBot) arrive("bot");
  /* Queue abandonment: patience is arrival-to-admission. */
  state.queue = state.queue.filter(function (g) {
    if (state.tick - g.arrival > g.patience) {
      if (g.kind === "guest") state.counts.guestAbandoned++;
      else state.counts.botAbandoned++;
      return false;
    }
    return true;
  });
  seatGuests();
  /* Advance seats */
  for (var i = 0; i < SEATS; i++) {
    var g = state.seats[i];
    if (!g) continue;
    if (state.tick - g.arrival > g.patience) {
      /* Would finish after patience expires: abandons, seat frees. */
      if (g.kind === "guest") state.counts.guestAbandoned++;
      else state.counts.botAbandoned++;
      state.seats[i] = null;
      continue;
    }
    g.segProgress++;
    if (g.segProgress >= g.segments[g.segIndex].ticks) {
      g.segIndex++; g.segProgress = 0;
      if (g.segIndex >= g.segments.length) {
        var latency = state.tick - g.arrival;
        if (g.kind === "guest") {
          state.counts.guestAdmitted++; state.counts.guestLatencySum += latency;
        } else {
          state.counts.botAdmitted++; state.counts.botLatencySum += latency;
        }
        state.seats[i] = null;
      }
    }
  }
  seatGuests();
  render();
}

function featured() {
  for (var i = 0; i < SEATS; i++) if (state.seats[i]) return { seat: i, guest: state.seats[i] };
  return null;
}

function temperatureFor(g) {
  if (!g) return 45;
  var seg = g.segments[g.segIndex];
  var p = seg.ticks ? g.segProgress / seg.ticks : 0;
  switch (seg.key) {
    case "greeting": return 44 + 4 * p;
    case "warming": return 48 + 20 * p;
    case "temperature": return seg.retry && p < 0.5
      ? 84 - 18 * p            /* overshot, host guides it back */
      : 68 + 9 * p;            /* settles into the window */
    case "whisking": return 77 - 4 * p;
    case "turning": return 73 - 2 * p;
    case "presenting": return 71 - 2 * p;
    case "pow": return 45 + 30 * p;
    default: return 45;
  }
}

function setStatus(text) {
  if (text !== state.lastStatus) {
    state.lastStatus = text;
    $("status-words").textContent = text;
  }
}

function renderSteps(g) {
  var list = $("steps-list");
  var segs = g ? g.segments : (state.policy === "ceremony" ? CEREMONY_STEPS
    : planFor({ compute: 1, jitter: 0 }));
  var html = "";
  segs.forEach(function (s, i) {
    var cls = g ? (i < g.segIndex ? "done" : i === g.segIndex ? "active" : "") : "";
    var extra = s.retry && g && i === g.segIndex
      ? " Missed once — host-guided retry, +" + RETRY_TICKS + " ticks." : "";
    html += '<li class="' + cls + '"><span class="step-name">' + s.name +
      '</span><span class="step-why">' + s.why + extra + "</span></li>";
  });
  list.innerHTML = html;
}

function renderScene(f) {
  var g = f ? f.guest : null;
  var seg = g ? g.segments[g.segIndex] : null;
  var p = seg && seg.ticks ? g.segProgress / seg.ticks : 0;
  $("scene-step").textContent = seg ? seg.name : "Waiting for a guest";
  $("guest-label").textContent = g ? (g.kind === "guest" ? "GUEST" : "BOT") : "GUEST";
  $("guest-label").setAttribute("fill", g && g.kind === "bot" ? "#a86a12" : "#b4663a");

  var bow = (!reducedMotion && seg && seg.key === "greeting") ? Math.sin(p * Math.PI) * 5 : 0;
  $("host-figure").setAttribute("transform", "rotate(" + bow + " 150 292)");
  $("guest-figure").setAttribute("transform", "rotate(" + (-bow) + " 490 292)");

  var whiskX = 0;
  if (seg && seg.key === "whisking") {
    whiskX = reducedMotion ? 0 : Math.sin(state.tick * 1.4) * 12;
    $("whisk").setAttribute("opacity", "1");
  } else if (seg && (seg.key === "turning" || seg.key === "presenting")) {
    $("whisk").setAttribute("opacity", "0.25");
  } else {
    $("whisk").setAttribute("opacity", "0.7");
  }
  $("whisk").setAttribute("transform", "translate(" + whiskX + " 0)");

  var turn = 0;
  if (seg && seg.key === "turning") turn = p * 180;
  else if (seg && seg.key === "presenting") turn = 180;
  $("bowl-mark").setAttribute("transform", "rotate(" + turn + " 320 228)");

  var slide = seg && seg.key === "presenting" && !reducedMotion ? p * 46 : 0;
  $("bowl-group").setAttribute("transform", "translate(" + slide + " 0)");
  $("bowl-steam").setAttribute("opacity",
    seg && (seg.key === "warming" || seg.key === "temperature" || seg.key === "whisking")
      ? "1" : "0.3");

  var temp = temperatureFor(g);
  var pct = function (t) { return ((t - TEMP_MIN) / (TEMP_MAX - TEMP_MIN)) * 100; };
  $("gauge-window").style.left = pct(WINDOW_LO) + "%";
  $("gauge-window").style.width = (pct(WINDOW_HI) - pct(WINDOW_LO)) + "%";
  $("gauge-needle").style.left = pct(temp) + "%";
  var inWindow = temp >= WINDOW_LO && temp <= WINDOW_HI;
  $("gauge-value").textContent = Math.round(temp) + "°C" +
    (seg && seg.key === "temperature"
      ? (inWindow ? " — in the window" : " — outside the window") : "");
}

function renderQueueAndSeats() {
  var guestsWaiting = state.queue.filter(function (g) { return g.kind === "guest"; }).length;
  var botsWaiting = state.queue.length - guestsWaiting;
  $("queue-words").textContent = state.queue.length === 0
    ? "No one is waiting — every arrival is seated or done."
    : state.queue.length + (state.queue.length === 1 ? " arrival is" : " arrivals are") +
      " waiting for a seat: " + guestsWaiting +
      (guestsWaiting === 1 ? " guest" : " guests") + " and " + botsWaiting +
      (botsWaiting === 1 ? " bot" : " bots") + ".";
  var chips = "";
  state.queue.slice(0, 48).forEach(function (g) {
    chips += '<span class="chip ' + g.kind + '"></span>';
  });
  if (state.queue.length > 48) chips += "<span>+" + (state.queue.length - 48) + " more</span>";
  $("queue-chips").innerHTML = chips;

  var html = "";
  state.seats.forEach(function (g, i) {
    if (!g) {
      html += '<div class="seat empty"><span class="who">Seat ' + (i + 1) +
        '</span><div class="meta">empty</div></div>';
      return;
    }
    var seg = g.segments[g.segIndex];
    var progress = Math.round(100 * elapsedTicks(g) / totalTicks(g));
    var patienceLeft = Math.max(0, Math.round(
      100 * (1 - (state.tick - g.arrival) / g.patience)));
    html += '<div class="seat"><span class="who ' + g.kind + '">Seat ' + (i + 1) +
      " — " + (g.kind === "guest" ? "guest" : "bot") + " #" + g.id + "</span>" +
      '<div class="bar"><div style="width:' + progress + '%"></div></div>' +
      '<div class="meta">' + seg.name + " · " + progress + "% through</div>" +
      '<div class="bar patience"><div style="width:' + patienceLeft + '%"></div></div>' +
      '<div class="meta">patience remaining ' + patienceLeft + "%</div></div>";
  });
  $("seats").innerHTML = html;
}

function renderCounters() {
  var c = state.counts;
  var meanGuest = c.guestAdmitted
    ? Math.round(c.guestLatencySum / c.guestAdmitted) : null;
  var busy = state.seats.filter(Boolean).length;
  var policyName = { ceremony: "Ceremony", instant: "Instant",
                     pow: "Proof-of-work" }[state.policy];
  var scenarioName = state.scenario === "flood" ? "a bot flood" : "a normal guest queue";
  $("counter-words").textContent =
    "Under " + policyName.toLowerCase() + " admission during " + scenarioName +
    ", at tick " + state.tick + ": " + c.guestAdmitted + " of " + c.guestTotal +
    " guests and " + c.botAdmitted + " of " + c.botTotal + " bots have been admitted. " +
    c.guestAbandoned + (c.guestAbandoned === 1 ? " guest" : " guests") + " and " +
    c.botAbandoned + (c.botAbandoned === 1 ? " bot" : " bots") +
    " gave up waiting. " +
    (meanGuest === null ? "No guest has finished yet."
      : "An admitted guest waited " + meanGuest + " ticks on average, arrival to admission.") +
    (state.policy === "ceremony"
      ? " Temperature-window retries so far: " + c.retries + "."
      : " This policy has no temperature window, so there are no retries.");
  var tiles = [
    [c.guestAdmitted + " / " + c.guestTotal, "Guests admitted"],
    [c.botAdmitted + " / " + c.botTotal, "Bots admitted"],
    [c.guestAbandoned, "Guests gave up"],
    [c.botAbandoned, "Bots gave up"],
    [state.policy === "ceremony" ? c.retries : "—", "Window retries"],
    [meanGuest === null ? "—" : meanGuest, "Mean guest latency (ticks)"],
    [busy + " / " + SEATS, "Seats busy"],
    [state.tick, "Tick"]
  ];
  $("counters").innerHTML = tiles.map(function (t) {
    return '<div class="counter"><div class="n">' + t[0] +
      '</div><div class="t">' + t[1] + "</div></div>";
  }).join("");
}

function render() {
  var f = featured();
  renderScene(f);
  renderSteps(f ? f.guest : null);
  renderQueueAndSeats();
  renderCounters();
  if (f) {
    var g = f.guest, seg = g.segments[g.segIndex];
    setStatus("Seat " + (f.seat + 1) + ": " +
      (g.kind === "guest" ? "guest" : "bot") + " #" + g.id + " — " +
      seg.name.toLowerCase() + ". " + seg.why +
      (seg.retry ? " The window was missed once; the host guides the retry." : ""));
  } else {
    setStatus("All seats are empty. The host waits for the next arrival.");
  }
}

/* Controls */
function press(ids, activeId) {
  ids.forEach(function (id) {
    $(id).setAttribute("aria-pressed", id === activeId ? "true" : "false");
  });
}
function setScenario(scenario) {
  if (state.scenario === scenario) return;
  state.scenario = scenario;
  press(["sc-normal", "sc-flood"], scenario === "flood" ? "sc-flood" : "sc-normal");
  reset(scenario === "flood"
    ? "Bot flood: impatient bots arrive far faster than guests. Counters reset."
    : "Normal guest queue: mostly guests, the occasional bot. Counters reset.");
}
function setPolicy(policy) {
  if (state.policy === policy) return;
  state.policy = policy;
  press(["pol-ceremony", "pol-instant", "pol-pow"], "pol-" + policy);
  var names = { ceremony: "Ceremony — slow, multi-step, seat-hungry.",
                instant: "Instant — one tick, no checks, bots walk in.",
                pow: "Proof-of-work — compute cost, and bots compute faster." };
  reset(names[policy] + " Counters reset so policies compare fairly.");
}
function setSpeed(ms, id) {
  tickMs = ms;
  press(["sp-half", "sp-one", "sp-two"], id);
  restartTimer();
}
function restartTimer() {
  if (timer) clearInterval(timer);
  timer = state && state.running ? setInterval(tick, tickMs) : null;
}
function togglePause() {
  state.running = !state.running;
  $("btn-pause").textContent = state.running ? "Pause" : "Resume";
  restartTimer();
  setStatus(state.running ? "Simulation resumed." : "Simulation paused.");
}

function init() {
  var mq = window.matchMedia("(prefers-reduced-motion: reduce)");
  reducedMotion = mq.matches;
  $("chk-motion").checked = reducedMotion;
  document.body.classList.toggle("reduced", reducedMotion);

  state = { scenario: "normal", policy: "ceremony", running: true };
  reset(null);
  restartTimer();

  $("sc-normal").addEventListener("click", function () { setScenario("normal"); });
  $("sc-flood").addEventListener("click", function () { setScenario("flood"); });
  $("pol-ceremony").addEventListener("click", function () { setPolicy("ceremony"); });
  $("pol-instant").addEventListener("click", function () { setPolicy("instant"); });
  $("pol-pow").addEventListener("click", function () { setPolicy("pow"); });
  $("sp-half").addEventListener("click", function () { setSpeed(240, "sp-half"); });
  $("sp-one").addEventListener("click", function () { setSpeed(120, "sp-one"); });
  $("sp-two").addEventListener("click", function () { setSpeed(60, "sp-two"); });
  $("btn-pause").addEventListener("click", togglePause);
  $("btn-reset").addEventListener("click", function () {
    reset("Reset. Same arrivals replay from the start.");
  });
  $("chk-motion").addEventListener("change", function () {
    reducedMotion = $("chk-motion").checked;
    document.body.classList.toggle("reduced", reducedMotion);
    render();
  });
  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var tag = (e.target && e.target.tagName) || "";
    var type = (e.target && e.target.type) || "";
    if (tag === "SELECT" || tag === "TEXTAREA") return;
    if (tag === "INPUT" && type !== "checkbox" && type !== "radio") return;
    var k = e.key.toLowerCase();
    if (k === "1") setPolicy("ceremony");
    else if (k === "2") setPolicy("instant");
    else if (k === "3") setPolicy("pow");
    else if (k === "f") setScenario(state.scenario === "flood" ? "normal" : "flood");
    else if (k === "p") togglePause();
    else if (k === "r") reset("Reset. Same arrivals replay from the start.");
  });

  /* Loading state ends once the first frame is on screen. */
  requestAnimationFrame(function () {
    var loading = $("loading");
    if (loading) loading.remove();
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
