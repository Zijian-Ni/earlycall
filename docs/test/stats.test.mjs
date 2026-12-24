import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { interval, logE, mcnemar, pairedInterval, tasksNeeded } from "../stats.js";

const v = JSON.parse(readFileSync(new URL("./vectors.json", import.meta.url)));
const near = (got, want, what) => assert.ok(Math.abs(got - want) <= 1e-7 * Math.max(1, Math.abs(want)), `${what}: ${got} vs ${want}`);

test("race evidence matches the Python package", () => {
  for (const c of v.race) {
    for (const [got, want, inf] of [[logE(c.n, c.w, c.l, c.s), c.a, c.aInf], [logE(c.n, c.l, c.w, c.s), c.b, c.bInf]]) {
      if (want === null) assert.equal(got, inf ? Infinity : -Infinity, JSON.stringify(c));
      else near(got, want, JSON.stringify(c));
    }
  }
});

test("intervals match exactly", () => {
  for (const c of v.race) {
    if (!c.interval) continue;
    const [lo, hi] = interval(c.n, c.w, c.l, c.s);
    near(lo / c.n, c.interval[0], JSON.stringify(c));
    near(hi / c.n, c.interval[1], JSON.stringify(c));
  }
});

test("one-shot statistics match", () => {
  for (const c of v.fixed) {
    near(mcnemar(c.w, c.l), c.p, "p");
    pairedInterval(c.w, c.l, c.n).forEach((x, i) => near(x, c.ci[i], "ci"));
  }
  for (const c of v.need) assert.equal(tasksNeeded(c.gap, c.dis), c.n);
});
