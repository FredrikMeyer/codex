import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildAsthmaChartSvg, buildRitalinChartSvg } from '../charts.js';

for (const [medicine, buildChart] of [['asthma', buildAsthmaChartSvg], ['Ritalin', buildRitalinChartSvg]]) {
  test(`${medicine} chart leaves a gap for each unlogged day`, () => {
    const today = Temporal.Now.plainDateISO();
    const events = [4, 3, 1].map((days) => ({
      date: today.subtract({ days }).toString(), count: 1, preventive: false
    }));
    const svg = buildChart(events);
    const positions = [...svg.matchAll(/<rect [^>]*\bx="([\d.]+)"/g)].map((match) => Number(match[1]));
    assert.equal(positions.length, 3);
    const [first, second, third] = positions;
    assert.ok(Math.abs((third - second) - 2 * (second - first)) < 0.1);

    const start = today.subtract({ days: 29 });
    assert.ok(svg.includes(start.toLocaleString('en-GB', { month: 'short', day: 'numeric' })));
  });

  test(`${medicine} chart stays empty without doses in the last 30 days`, () => {
    const oldDate = Temporal.Now.plainDateISO().subtract({ days: 30 }).toString();
    assert.equal(buildChart([]), null);
    assert.equal(buildChart([{ date: oldDate, count: 1, preventive: false }]), null);
  });
}
