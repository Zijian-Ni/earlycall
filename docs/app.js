import { call, interval, mcnemar, shuffled } from "./stats.js";

const $ = (s) => document.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const el = (tag, at = {}, text) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(at)) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
};
const zh = () => document.documentElement.dataset.lang === "zh";
const t = (en, cn) => (zh() ? cn : en);
const num = (x) => x.toLocaleString("en-US");
const css = (v) => `var(${v})`;
const calm = matchMedia("(prefers-reduced-motion: reduce)");

const [data, studies] = await Promise.all(["data/swebench-verified.json", "data/studies.json"].map((u) => fetch(u).then((r) => r.json())));
const N = data.n;
const subs = data.submissions.map((s) => {
  const bits = new Uint8Array(N);
  const hex = s.bits;
  for (let i = 0; i < hex.length; i++) {
    const v = parseInt(hex[hex.length - 1 - i], 16);
    for (let k = 0; k < 4; k++) if (i * 4 + k < N) bits[i * 4 + k] = (v >> k) & 1;
  }
  return { ...s, bits };
});
const discord = (a, b) => {
  let w = 0;
  let l = 0;
  for (let i = 0; i < N; i++) {
    w += a.bits[i] & ~b.bits[i] & 1;
    l += b.bits[i] & ~a.bits[i] & 1;
  }
  return [w, l];
};

/* ---------- tooltip ---------- */
const tip = $("#tip");
function showTip(x, y, strong, lines) {
  tip.replaceChildren();
  const b = document.createElement("b");
  b.textContent = strong;
  tip.append(b);
  for (const l of lines) {
    const d = document.createElement("div");
    d.textContent = l;
    tip.append(d);
  }
  tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(innerWidth - r.width - 8, x + 14))}px`;
  tip.style.top = `${y - r.height - 12 < 8 ? y + 18 : y - r.height - 12}px`;
}
const hideTip = () => (tip.hidden = true);
addEventListener("scroll", hideTip, { passive: true });

/* ---------- race ---------- */
const state = { a: 0, b: 0, seed: 3, steps: null, at: N, frame: 0 };
// Open on a gap of about seven points: clear enough to end early, close enough to be a contest.
state.b = subs.findIndex((s) => subs[0].solved - s.solved >= 35);

function compute() {
  const A = subs[state.a].bits;
  const B = subs[state.b].bits;
  const order = shuffled(N, state.seed);
  const steps = [];
  let w = 0;
  let l = 0;
  let called = null;
  for (let i = 0; i < N; i++) {
    const k = order[i];
    w += A[k] & ~B[k] & 1;
    l += B[k] & ~A[k] & 1;
    const seen = i + 1;
    const c = called ? null : call(N, w, l, seen - w - l);
    if (c) called = { side: c, at: seen };
    const [lo, hi] = interval(N, w, l, seen - w - l);
    steps.push({ seen, w, l, lead: (w - l) / seen, lo: lo / N, hi: hi / N });
  }
  state.steps = steps;
  state.called = called;
}

function drawRace() {
  const box = $("#race");
  const W = Math.max(320, Math.min(1024, box.clientWidth));
  const H = W < 560 ? 300 : 400;
  const m = { l: 46, r: W < 560 ? 14 : 74, t: 18, b: 40 };
  const Y = 0.3; // clip at +/-30 points; the first few tasks allow almost anything
  const x = (n) => m.l + ((W - m.l - m.r) * n) / N;
  const y = (v) => m.t + ((H - m.t - m.b) * (Y - Math.max(-Y, Math.min(Y, v)))) / (2 * Y);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("Projected final margin as tasks come in", "随着题目完成，最终分差的投影范围") });
  const steps = state.steps.slice(0, state.at);
  const done = state.called && state.called.at <= state.at ? state.called : null;
  const live = done ? steps.slice(0, done.at) : steps;

  for (const v of [-0.3, -0.2, -0.1, 0.1, 0.2, 0.3]) {
    svg.append(el("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), stroke: css("--hair") }));
    svg.append(el("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, `${Math.abs(v * 100)}`));
  }
  svg.append(el("text", { x: m.l - 8, y: y(0) + 4, "text-anchor": "end" }, "0"));
  for (let n = 0; n <= N; n += 100) svg.append(el("text", { x: x(n), y: H - m.b + 20, "text-anchor": n === N && W < 560 ? "end" : "middle" }, n));
  svg.append(el("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, t("tasks finished", "完成题数")));

  const defs = el("defs");
  for (const [id, top, h] of [["up", m.t, y(0) - m.t], ["dn", y(0), H - m.b - y(0)]]) {
    const c = el("clipPath", { id });
    c.append(el("rect", { x: m.l, y: top, width: W - m.l - m.r, height: h }));
    defs.append(c);
  }
  svg.append(defs);
  const band = (xs) => `M${xs.map((s) => `${x(s.seen)} ${y(s.hi)}`).join("L")}L${[...xs].reverse().map((s) => `${x(s.seen)} ${y(s.lo)}`).join("L")}Z`;
  if (live.length > 1) {
    const d = band(live);
    svg.append(el("path", { d, fill: css("--a"), "fill-opacity": 0.24, "clip-path": "url(#up)" }));
    svg.append(el("path", { d, fill: css("--b"), "fill-opacity": 0.24, "clip-path": "url(#dn)" }));
  }
  svg.append(el("line", { x1: m.l, x2: W - m.r, y1: y(0), y2: y(0), stroke: css("--mark"), "stroke-width": 1.5 }));
  const line = (xs) => `M${xs.map((s) => `${x(s.seen)} ${y(s.lead)}`).join("L")}`;
  if (done && steps.length > done.at) svg.append(el("path", { d: line(steps.slice(done.at - 1)), fill: "none", stroke: css("--soft"), "stroke-width": 1.5, "stroke-opacity": 0.6 }));
  if (live.length > 1) svg.append(el("path", { d: line(live), fill: "none", stroke: css("--mark"), "stroke-width": 2, "stroke-linejoin": "round" }));
  if (done) {
    const cx = x(done.at);
    svg.append(el("line", { x1: cx, x2: cx, y1: m.t, y2: H - m.b, stroke: css(done.side === "B" ? "--b" : "--a"), "stroke-width": 3 }));
    const right = cx < W - 170;
    const up = done.side !== "B";
    svg.append(el("text", { class: "strong", x: cx + (right ? 9 : -9), y: up ? H - m.b - 12 : m.t + 16, "text-anchor": right ? "start" : "end" }, t(`called at ${done.at}`, `第 ${done.at} 题宣布`)));
  }
  if (W >= 560) {
    svg.append(el("text", { x: W - m.r + 8, y: y(0.27) }, t("A ahead", "A 领先")));
    svg.append(el("text", { x: W - m.r + 8, y: y(-0.27) + 8 }, t("B ahead", "B 领先")));
  }
  const cross = el("line", { y1: m.t, y2: H - m.b, stroke: css("--soft"), visibility: "hidden" });
  svg.append(cross);
  const hit = el("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent" });
  hit.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect();
    const n = Math.max(1, Math.min(state.at, Math.round((((e.clientX - r.left) * W) / r.width - m.l) / ((W - m.l - m.r) / N))));
    const s = state.steps[n - 1];
    cross.setAttribute("x1", x(n));
    cross.setAttribute("x2", x(n));
    cross.setAttribute("visibility", "visible");
    const f = (v) => `${v >= 0 ? "A +" : "B +"}${Math.abs(v * 100).toFixed(1)}`;
    showTip(e.clientX, e.clientY, f(s.lead), [
      t(`after ${n} tasks: only A ${s.w}, only B ${s.l}`, `${n} 题后：只有 A 对 ${s.w}，只有 B 对 ${s.l}`),
      t(`final between ${f(s.lo)} and ${f(s.hi)}`, `最终会在 ${f(s.lo)} 到 ${f(s.hi)} 之间`),
    ]);
  });
  hit.addEventListener("pointerleave", () => {
    hideTip();
    cross.setAttribute("visibility", "hidden");
  });
  svg.append(hit);
  box.replaceChildren(svg);
}

function tick(side) {
  const s = document.createElement("span");
  s.className = "tick";
  s.style.background = css(side === "B" ? "--b" : "--a");
  s.setAttribute("aria-hidden", "true");
  return s;
}
function say(node, main, sub, side) {
  node.replaceChildren();
  if (side) node.append(tick(side));
  node.append(main);
  if (sub) {
    const s = document.createElement("small");
    s.textContent = sub;
    node.append(s);
  }
}

function caption() {
  const out = $("#call");
  const A = subs[state.a];
  const B = subs[state.b];
  const c = state.called;
  if (state.at < N && !(c && c.at <= state.at)) return say(out, t(`Counting. ${state.at} of ${N} tasks in.`, `计票中，${state.at} / ${N} 题。`), " ");
  const gap = A.solved - B.solved;
  if (state.a === state.b) return say(out, t("That is the same submission twice.", "两边选了同一份提交。"), t("Pick two different ones.", "换一份试试。"));
  const end = gap === 0 ? t(`After all ${N}: exactly level at ${A.solved}.`, `跑满 ${N} 题：打平，都是 ${A.solved}。`) : t(`After all ${N}: ${A.solved} to ${B.solved}.`, `跑满 ${N} 题：${A.solved} 比 ${B.solved}。`);
  if (!c || c.side === "level") return say(out, t("No call. These two finish level.", "没有赢家，两边打平。"), end);
  const who = c.side === "A" ? A : B;
  if (c.at === N) return say(out, t(`${who.name} wins, but it took every task.`, `${who.name} 胜出，不过每一题都得跑。`), end, c.side);
  const wrong = (c.side === "A") !== gap > 0 || gap === 0;
  say(out, t(`${who.name} wins, called after ${c.at} tasks.`, `${who.name} 胜出，跑到第 ${c.at} 题就能宣布。`), `${t(`${N - c.at} tasks skipped on each side.`, `两边各省下 ${N - c.at} 题。`)} ${end}${wrong ? t(" This is one of the rare wrong calls.", "这是少见的叫错。") : ""}`, c.side);
}

function play() {
  cancelAnimationFrame(state.frame);
  compute();
  if (calm.matches) {
    state.at = N;
    drawRace();
    return caption();
  }
  const stop = Math.min(N, state.called ? state.called.at : N);
  const ms = 900 + stop * 3.2;
  const t0 = performance.now();
  const go = (now) => {
    const f = Math.min(1, (now - t0) / ms);
    state.at = f < 1 ? Math.max(1, Math.round(f * stop)) : N;
    drawRace();
    caption();
    if (f < 1) state.frame = requestAnimationFrame(go);
  };
  state.frame = requestAnimationFrame(go);
}

/* ---------- ranks ---------- */
const SHOW = 40;
const reach = subs.slice(0, SHOW).map((s, i) => {
  let lo = i;
  let hi = i;
  subs.forEach((o, j) => {
    if (j !== i && mcnemar(...discord(s, o)) >= 0.05) {
      lo = Math.min(lo, j);
      hi = Math.max(hi, j);
    }
  });
  return [lo + 1, hi + 1];
});
const nextTo = subs.slice(0, SHOW - 1).filter((s, i) => mcnemar(...discord(s, subs[i + 1])) < 0.05).length;

function drawRanks() {
  const box = $("#ranks");
  const W = Math.max(320, Math.min(1024, box.clientWidth));
  const small = W < 640;
  const nameW = small ? 138 : 330;
  const rh = small ? 24 : 21;
  const top = 30;
  const max = Math.max(...reach.map((r) => r[1]));
  const x = (r) => nameW + 16 + ((W - nameW - 30) * (r - 1)) / (max - 1);
  const H = top + SHOW * rh + 6;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": t("Ranks each submission cannot be told apart from", "每份提交分不出高下的名次范围") });
  for (const r of [1, 10, 20, 30, 40, 50, 60].filter((r) => r <= max)) {
    svg.append(el("line", { x1: x(r), x2: x(r), y1: top - 6, y2: H - 4, stroke: css("--hair") }));
    svg.append(el("text", { x: x(r), y: top - 12, "text-anchor": "middle" }, r === 1 ? t("rank 1", "第 1 名") : r));
  }
  reach.forEach(([lo, hi], i) => {
    const s = subs[i];
    const cy = top + i * rh + rh / 2;
    const label = t(`${s.name}, rank ${i + 1}, not separable from ranks ${lo} to ${hi}`, `${s.name}，第 ${i + 1} 名，与第 ${lo} 到 ${hi} 名分不出高下`);
    const g = el("g", { class: "row", tabindex: 0, role: "button", "aria-label": label });
    g.append(el("rect", { class: "hit", x: 0, y: cy - rh / 2, width: W, height: rh, fill: "transparent" }));
    const chars = small ? 18 : 46;
    g.append(el("text", { x: 0, y: cy + 4.5, style: "fill:var(--ink)" }, `${i + 1}  ${s.name.length > chars ? `${s.name.slice(0, chars - 1)}…` : s.name}`));
    g.append(el("line", { x1: x(lo), x2: x(hi), y1: cy, y2: cy, stroke: css("--a"), "stroke-width": 5, "stroke-linecap": "round", "stroke-opacity": 0.45 }));
    g.append(el("circle", { cx: x(i + 1), cy, r: 5, fill: css("--a"), stroke: css("--page"), "stroke-width": 2 }));
    const pick = () => {
      state.a = 0;
      state.b = i || 1;
      sync();
      $(".desk").scrollIntoView({ block: "start" });
      play();
    };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        pick();
      }
    });
    const tell = (px, py) => showTip(px, py, t(`${s.solved} of ${N} solved`, `解出 ${s.solved} / ${N}`), [s.name, t(`cannot be told apart from ranks ${lo} to ${hi}`, `与第 ${lo} 到 ${hi} 名分不出高下`)]);
    g.addEventListener("pointermove", (e) => tell(e.clientX, e.clientY));
    g.addEventListener("focus", () => {
      const r = g.getBoundingClientRect();
      if (g.matches(":focus-visible")) tell(r.left + r.width / 2, r.top);
    });
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("blur", hideTip);
    svg.append(g);
  });
  box.replaceChildren(svg);
}

/* ---------- bars ---------- */
function bars(node, rows, max) {
  node.replaceChildren(
    ...rows.map(([label, value, shown, mute]) => {
      const d = document.createElement("div");
      d.className = `barrow${mute ? " mute" : ""}`;
      const s = document.createElement("span");
      s.textContent = label;
      const b = document.createElement("b");
      b.textContent = shown;
      const i = document.createElement("i");
      i.style.setProperty("--v", `${(100 * value) / max}%`);
      d.append(s, b, i);
      return d;
    })
  );
}
function drawBars() {
  const f = studies.aa.false_winner_rate;
  const pc = (v) => `${(v * 100).toFixed(1)}%`;
  bars($("#peek"), [
    [t("Check p < 0.05 after every task", "每跑一题就看 p < 0.05"), f.peek_every_task, pc(f.peek_every_task), true],
    [t("Check p < 0.05 every 50 tasks", "每 50 题看一次 p < 0.05"), f.peek_every_50, pc(f.peek_every_50), true],
    [t("Look once, at the end", "跑完只看一次"), f.once_at_the_end, pc(f.once_at_the_end), true],
    [t("earlycall, after every task", "earlycall，每跑一题看一次"), f.earlycall_every_task, pc(f.earlycall_every_task)],
  ], 0.25);
  const g = studies.replay.replay_top50;
  bars($("#save"), g.by_gap.map((r) => {
    const [lo, hi] = r.gap;
    return [hi >= 500 ? t(`${lo} tasks apart or more`, `相差 ${lo} 题以上`) : t(`${lo} to ${hi} tasks apart`, `相差 ${lo} 到 ${hi} 题`), r.median_tasks, t(`${Math.round(r.median_tasks)} of ${N}`, `${Math.round(r.median_tasks)} / ${N}`)];
  }), N);
  document.querySelectorAll(".races").forEach((e) => (e.textContent = num(g.overall.races)));
  document.querySelectorAll(".wrong").forEach((e) => (e.textContent = zh() ? g.overall.wrong : g.overall.wrong === 1 ? "One" : num(g.overall.wrong)));
  document.querySelectorAll(".commit").forEach((e) => (e.textContent = data.commit.slice(0, 7)));
  $("#ranks-en").textContent = nextTo ? `Only ${nextTo} of the ${SHOW - 1} neighbouring pairs in the top ${SHOW} can be told apart.` : `In the top ${SHOW} of SWE-bench Verified, no two neighbours can be told apart.`;
  $("#ranks-zh").textContent = nextTo ? `SWE-bench Verified 前 ${SHOW} 名的 ${SHOW - 1} 对邻居里，只有 ${nextTo} 对分得出高下。` : `SWE-bench Verified 前 ${SHOW} 名里，没有一对邻居分得出高下。`;
}

/* ---------- calculator ---------- */
function answer() {
  const f = new FormData($("#calc"));
  const [n, w, l, s] = ["n", "w", "l", "s"].map((k) => Math.floor(Number(f.get(k))));
  const out = $("#answer");
  if (![n, w, l, s].every((v) => Number.isFinite(v) && v >= 0) || n < 1) return say(out, t("Fill in all four numbers.", "四个数都要填。"), " ");
  const seen = w + l + s;
  if (seen > n) return say(out, t(`That adds up to ${num(seen)} tasks, more than the ${num(n)} in the benchmark.`, `加起来是 ${num(seen)} 题，比基准的 ${num(n)} 题还多。`), " ");
  const c = call(n, w, l, s);
  const [lo, hi] = interval(n, w, l, s).map((v) => (100 * v) / n);
  const pt = (v) => `${v >= 0 ? "A +" : "B +"}${Math.abs(v).toFixed(1)}`;
  const range = t(`The final margin will land between ${pt(lo)} and ${pt(hi)} points.`, `最终分差会落在 ${pt(lo)} 到 ${pt(hi)} 分之间。`);
  if (c === "level") return say(out, t("Everything has run and they are level.", "全部跑完，打平。"), " ");
  if (c) return say(out, seen === n ? t(`Everything has run. ${c} wins.`, `全部跑完，${c} 胜出。`) : t(`Yes. ${c} wins; the last ${num(n - seen)} tasks can be skipped.`, `能停。${c} 胜出，剩下 ${num(n - seen)} 题可以不跑。`), range, c);
  say(out, t("Not yet. Keep going.", "还不行，接着跑。"), range);
}

/* ---------- wiring ---------- */
function sync() {
  $("#selA").value = state.a;
  $("#selB").value = state.b;
}
for (const id of ["#selA", "#selB"]) subs.forEach((s, i) => $(id).add(new Option(`${s.solved}  ${s.name}`, i)));
$("#selA").addEventListener("change", (e) => { state.a = +e.target.value; play(); });
$("#selB").addEventListener("change", (e) => { state.b = +e.target.value; play(); });
$("#again").addEventListener("click", () => { state.seed = (Math.random() * 2 ** 31) | 0; play(); });
$("#calc").addEventListener("input", answer);
$("#lang").addEventListener("click", () => {
  const l = zh() ? "en" : "zh";
  document.documentElement.dataset.lang = l;
  document.documentElement.lang = l === "zh" ? "zh-CN" : "en";
  try { localStorage.setItem("earlycall.lang", l); } catch { /* the choice just will not stick */ }
  redraw();
});
function redraw() {
  drawRace();
  caption();
  drawRanks();
  drawBars();
  answer();
}
let width = 0;
new ResizeObserver(() => {
  if (Math.abs($("#race").clientWidth - width) < 2) return;
  width = $("#race").clientWidth;
  if (state.steps) drawRace();
  drawRanks();
}).observe($("#race"));

sync();
compute();
drawBars();
drawRanks();
answer();
play();
