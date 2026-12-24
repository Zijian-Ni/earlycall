// Port of src/earlycall/_math.py, race.py (_Discrete) and fixed.py. Checked against the Python
// package by docs/test/stats.test.mjs; change both or neither.

const LOG2 = Math.log(2);
const AW = 1;
const AS = 8;

const G = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
const cache = [];
/** log gamma. Integer arguments up to a few thousand come from an exact running sum. */
export function lgamma(x) {
  if (Number.isInteger(x) && x > 0 && x < 20000) {
    if (!cache.length) cache.push(0, 0, 0);
    for (let i = cache.length; i <= x; i++) cache.push(cache[i - 1] + Math.log(i - 1));
    return cache[x];
  }
  if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x);
  x -= 1;
  let a = G[0];
  const t = x + 7.5;
  for (let i = 1; i < 9; i++) a += G[i] / (x + i);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}

const logBeta = (a, b) => lgamma(a) + lgamma(b) - lgamma(a + b);

function betacf(a, b, x) {
  const tiny = 1e-300;
  const fix = (v) => (Math.abs(v) > tiny ? v : tiny);
  let c = 1;
  let d = 1 / fix(1 - ((a + b) * x) / (a + 1));
  let h = d;
  for (let m = 1; m < 1000; m++) {
    const m2 = 2 * m;
    let num = (m * (b - m) * x) / ((a - 1 + m2) * (a + m2));
    d = 1 / fix(1 + num * d);
    c = fix(1 + num / c);
    h *= d * c;
    num = (-(a + m) * (a + b + m) * x) / ((a + m2) * (a + 1 + m2));
    d = 1 / fix(1 + num * d);
    c = fix(1 + num / c);
    const step = d * c;
    h *= step;
    if (Math.abs(step - 1) < 1e-14) break;
  }
  return h;
}

/** log P(X > x) for X ~ Beta(a, b) */
export function logBetaTail(a, b, x) {
  const front = a * Math.log(x) + b * Math.log(1 - x) - logBeta(a, b);
  if (x > (a + 1) / (a + b + 2)) return front + Math.log(betacf(b, a, 1 - x) / b);
  return Math.log(Math.max(1 - (Math.exp(front) * betacf(a, b, x)) / a, 1e-300));
}

const logFalling = (n, k) => (k === 0 ? 0 : n < k ? -Infinity : lgamma(n + 1) - lgamma(n - k + 1));

const logMixture = (w, l, s) => lgamma(2 * AW + AS) - lgamma(2 * AW + AS + w + l + s) + lgamma(AW + w) + lgamma(AW + l) - 2 * lgamma(AW) + lgamma(AS + s) - lgamma(AS);

export function maxLogLik(n, w, l, s, d) {
  let lo = Math.max(l, w - d, 0, -d);
  let hi = Math.floor((n - d - s) / 2);
  if (lo > hi) return -Infinity;
  const f = (b) => logFalling(b + d, w) + logFalling(b, l) + logFalling(n - 2 * b - d, s);
  while (hi - lo > 2) {
    const m = (lo + hi) >> 1;
    if (f(m) < f(m + 1)) lo = m + 1;
    else hi = m;
  }
  let best = -Infinity;
  for (let b = lo; b <= hi; b++) best = Math.max(best, f(b));
  return best - logFalling(n, w + l + s);
}

/** Evidence that the first side wins. n = null asks about tasks like these instead of these n. */
export function logE(n, w, l, s) {
  if (w <= l) return -Infinity;
  const tilt = LOG2 + logBetaTail(AW + w, AW + l, 0.5);
  if (n == null) return tilt + logBeta(AW + w, AW + l) - logBeta(AW, AW) + (w + l) * LOG2;
  const nul = Math.max(maxLogLik(n, w, l, s, 0), maxLogLik(n, w, l, s, -1));
  return nul === -Infinity ? Infinity : tilt + logMixture(w, l, s) - nul;
}

/** "A", "B" or null after w A-only, l B-only and s tied tasks */
export function call(n, w, l, s, alpha = 0.05) {
  const bar = Math.log(2 / alpha);
  if (logE(n, w, l, s) >= bar) return "A";
  if (logE(n, l, w, s) >= bar) return "B";
  if (n != null && w + l + s === n) return w > l ? "A" : w < l ? "B" : "level";
  return null;
}

/** Range of final margins (in tasks) still possible at level alpha, valid at every look */
export function interval(n, w, l, s, alpha = 0.05) {
  const t = w + l + s;
  if (!t) return [-n, n];
  const rest = n - t;
  const first = w - l - rest;
  const last = w - l + rest;
  if (!rest) return [first, last];
  const bar = logMixture(w, l, s) - Math.log(1 / alpha);
  const fits = (d) => maxLogLik(n, w, l, s, d) > bar;
  const alive = (d) => fits(d) || fits(d + 1);
  const mid = Math.min(Math.max(Math.round(((w - l) * n) / t), first), last);
  let lo = first;
  let hi = mid;
  while (lo < hi) {
    const m = Math.floor((lo + hi) / 2);
    if (alive(m)) hi = m;
    else lo = m + 1;
  }
  const low = fits(lo) || lo === last ? lo : lo + 1;
  lo = mid;
  hi = last;
  while (lo < hi) {
    const m = Math.floor((lo + hi + 1) / 2);
    if (alive(m - 1)) lo = m;
    else hi = m - 1;
  }
  return [low, fits(lo) || lo === first ? lo : lo - 1];
}

/** Two-sided exact McNemar p-value */
export function mcnemar(w, l) {
  const n = w + l;
  if (!n) return 1;
  const k = Math.min(w, l);
  let sum = 0;
  for (let i = 0; i <= k; i++) sum += Math.exp(lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1) - n * LOG2);
  return Math.min(1, 2 * sum);
}

export function pairedInterval(wins, losses, n) {
  const z = 1.959963984540054;
  const w = wins + 0.5;
  const l = losses + 0.5;
  const m = n + 2;
  const d = (w - l) / m;
  const half = (z * Math.sqrt(Math.max(w + l - (w - l) ** 2 / m, 0))) / m;
  return [Math.max(-1, d - half), Math.min(1, d + half)];
}

/** Tasks for a one-shot test at 5% and 80% power */
export function tasksNeeded(gap, dis) {
  const za = 1.959963984540054;
  const zb = 0.8416212335729143;
  return Math.floor((za * Math.sqrt(dis) + zb * Math.sqrt(Math.max(dis - gap * gap, 0))) ** 2 / gap ** 2) + 1;
}

export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function shuffled(n, seed) {
  const r = rng(seed);
  const xs = Array.from({ length: n }, (_, i) => i);
  for (let i = n - 1; i > 0; i--) {
    const j = Math.floor(r() * (i + 1));
    [xs[i], xs[j]] = [xs[j], xs[i]];
  }
  return xs;
}
