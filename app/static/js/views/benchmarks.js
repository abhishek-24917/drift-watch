// Benchmarks page: detector aggregates + per-run delays from the harness (Phase 9).

import { api } from "../api.js";
import { el, fmt, fmtPct, loadingState, emptyState, errorState } from "../utils.js";
import { drawChart } from "../charts.js";

export async function renderBenchmarks(root) {
  loadingState(root, "Loading benchmark results…");
  try {
    const data = await api.benchmarkResults();
    root.replaceChildren(el("h1", {}, "Detector benchmarks"));
    if (!data.available) {
      const box = el("div");
      root.append(box);
      emptyState(box, "No benchmark results yet.", data.message || "Run `make benchmark` on the server to generate them.");
      return;
    }
    const cfg = data.config || {};
    root.append(el("p", { class: "muted" }, `Generated ${data.generated_at || "—"} · scenarios ${cfg.scenarios?.length || "—"} × seeds ${(cfg.seeds || []).join(", ")} × ${cfg.n_rows || "—"} rows. Full data: benchmarks/results/results.csv.`));

    // Aggregate cards per detector.
    const grid = el("div", { class: "grid grid-4" });
    for (const [detector, agg] of Object.entries(data.detectors || {})) {
      grid.append(el("div", { class: "card" }, [
        el("h3", {}, detector),
        el("p", {}, `Detection (applicable): ${agg.detection_rate_applicable == null ? "—" : fmtPct(agg.detection_rate_applicable)}`),
        el("p", { class: "muted" }, `Mean delay ${agg.mean_delay_rows == null ? "—" : `${Math.round(agg.mean_delay_rows)} rows`} · stationary FPR ${agg.false_alarm_rate_stationary == null ? "—" : fmtPct(agg.false_alarm_rate_stationary)}`),
      ]));
    }
    root.append(grid);

    // Delay chart from per-run records.
    const runs = data.runs || [];
    const detected = runs.filter((r) => r.detected && r.delay != null);
    if (detected.length) {
      const chartBox = el("div", { class: "card" });
      root.append(el("h2", {}, "Detection delay by scenario"), chartBox);
      const byKey = {};
      for (const r of detected) {
        const key = `${r.scenario}|${r.detector}`;
        (byKey[key] ||= []).push(r.delay);
      }
      const entries = Object.entries(byKey).map(([key, delays]) => {
        const [scenario, detector] = key.split("|");
        return { scenario, detector, mean: delays.reduce((a, b) => a + b, 0) / delays.length };
      });
      const scenarios = [...new Set(entries.map((e) => e.scenario))];
      const detectors = [...new Set(entries.map((e) => e.detector))];
      drawChart(chartBox, detectors.map((d) => ({
        x: scenarios,
        y: scenarios.map((s) => entries.find((e) => e.scenario === s && e.detector === d)?.mean ?? null),
        type: "bar", name: d,
      })), { title: "Mean detection delay (rows after injection)", barmode: "group", yaxis: { title: "rows" } });
    }

    root.append(el("h2", {}, "Per-run results"));
    const table = el("table", {}, [
      el("thead", {}, el("tr", {}, ["Scenario", "Seed", "Detector", "Detected", "Delay (rows)", "False alarm"].map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, runs.map((r) =>
        el("tr", {}, [
          el("td", {}, r.scenario),
          el("td", {}, String(r.seed)),
          el("td", {}, r.detector),
          el("td", {}, r.detected ? "■ yes" : "○ no"),
          el("td", {}, r.delay == null ? "—" : String(r.delay)),
          el("td", {}, r.false_alarm ? "▲ yes" : "○ no"),
        ])
      )),
    ]);
    const wrap = el("div", { class: "table-wrap", style: "max-height:480px;overflow-y:auto" }, table);
    root.append(wrap);
    root.append(el("p", { class: "muted" }, "Honest limitations are documented in docs/methodology.md (e.g. value-based detectors miss missing-value spikes — quality checks catch those; Isolation Forest false-alarms occasionally)."));
  } catch (err) {
    errorState(root, err, () => renderBenchmarks(root));
  }
}
