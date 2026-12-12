// Drift explorer: run selector, sortable feature table, PSI heatmap, feature detail.

import { api } from "../api.js";
import { el, fmt, fmtPct, loadingState, emptyState, errorState, severityBadge, projectNav, tip } from "../utils.js";
import { drawChart, histogramOverlay, binnedEcdf, psiHeatmap, rollingWithMarkers } from "../charts.js";

let sortState = { key: "psi", dir: -1 };

function compare(a, b, key) {
  const av = a[key] ?? -Infinity, bv = b[key] ?? -Infinity;
  return (av < bv ? -1 : av > bv ? 1 : 0) * sortState.dir;
}

export async function renderDrift(root, pid) {
  loadingState(root, "Loading drift runs…");
  try {
    const runs = await api.driftRuns(pid);
    root.replaceChildren(el("h1", {}, "Drift explorer"), projectNav(pid, "drift"));
    if (!runs.length) {
      const box = el("div");
      root.append(box);
      emptyState(box, "No drift runs yet.", "Upload a batch in Setup to run the first comparison against the reference.");
      return;
    }

    const runSelect = el("select", { "aria-label": "Drift run" },
      runs.map((r) => el("option", { value: String(r.id) }, `Run ${r.id} — ${r.dataset_drift ? "DRIFT" : "stable"} (share ${fmtPct(r.drifted_feature_share)})${r.low_confidence ? " · low confidence" : ""}`)));
    root.append(
      el("div", { class: "row" }, [
        el("label", { class: "field" }, [el("span", {}, "Drift run"), runSelect]),
        el("span", { class: "muted" }, "Feature is drifted only if BH-adjusted p < α AND (PSI or effect size clears its gate)."),
      ])
    );

    const summary = el("div", { class: "card" });
    const tableBox = el("div");
    const detailBox = el("div", { class: "card" });
    const heatBox = el("div", { class: "card" });
    const rollingBox = el("div", { class: "card" });
    root.append(summary, el("h2", {}, "Features"), tableBox, detailBox, el("h2", {}, "PSI over time"), heatBox, el("h2", {}, "Rolling mean with stream-detection markers"), rollingBox);

    // Heatmap from all runs (most recent 20).
    try { psiHeatmap(heatBox, runs.slice(0, 20)); }
    catch { heatBox.textContent = "Heatmap unavailable."; }

    // Rolling mean from the live-stream recorder when a session exists.
    try {
      const series = await api.streamSeries(pid);
      const col = Object.keys(series.series)[0];
      if (col) rollingWithMarkers(rollingBox, series.indices, series.series[col], series.events, series.injections, col);
      else rollingBox.textContent = "No numeric stream series recorded.";
    } catch {
      rollingBox.replaceChildren(el("p", { class: "muted" }, "No live-stream session recorded for this project yet — run a simulation in the Live stream view to see rolling means with ADWIN markers."));
    }

    async function selectFeature(feature, detail) {
      detail.replaceChildren(el("p", {}, [el("span", { class: "spinner" }), " Loading distribution…"]));
      try {
        const dist = await api.featureDistribution(Number(runSelect.value), feature);
        const wrap = el("div");
        const hist = el("div");
        const ecdf = el("div");
        wrap.append(el("h3", {}, `Feature: ${feature}`), hist, el("h3", {}, "Cumulative view"), ecdf);
        detail.replaceChildren(wrap);
        histogramOverlay(hist, dist);
        binnedEcdf(ecdf, dist);
      } catch (e) {
        detail.replaceChildren(el("p", { class: "state error" }, e.message));
      }
    }

    async function loadRun() {
      const runId = Number(runSelect.value);
      const run = runs.find((r) => r.id === runId);
      summary.replaceChildren(
        el("strong", {}, run.dataset_drift ? "Dataset drift detected" : "No dataset-level drift"),
        el("span", { class: "muted" }, ` · drifted share ${fmtPct(run.drifted_feature_share)} · ${run.low_confidence ? "LOW CONFIDENCE (small batch)" : "normal confidence"}` +
          (run.multivariate_anomaly_rate != null ? ` · anomaly rate ${fmtPct(run.multivariate_anomaly_rate, 1)}` : "")),
        run.prediction_drift ? el("p", { class: "muted" }, `Prediction drift run: ${run.prediction_drift.features?.filter((f) => f.drifted).length || 0} drifted feature(s) (separate signal).`) : null,
        ...(run.quality_findings || []).map((q) =>
          el("p", {}, [el("span", { class: "badge warning" }, "QUALITY"), ` ${q.message}`])
        ),
      );

      const features = [...(run.features || [])].sort((a, b) => compare(a, b, sortState.key));
      const head = (label, key, tipText) =>
        el("th", { ...tip(tipText), scope: "col" }, [
          el("button", { type: "button", onclick: () => { sortState = { key, dir: sortState.key === key ? -sortState.dir : -1 }; loadRun(); } }, `${label} ${sortState.key === key ? (sortState.dir < 0 ? "↓" : "↑") : ""}`),
        ]);
      const table = el("table", {}, [
        el("thead", {}, el("tr", {}, [
          head("Feature", "feature", "Feature name."),
          head("Test", "test", "KS (numerical) or chi-square (categorical)."),
          head("PSI", "psi", "Population Stability Index on reference quantile bins. <0.1 none, 0.1–0.25 moderate, >0.25 high."),
          head("Effect", "effect_size", "Normalized Wasserstein (numerical) or Cramér's V (categorical). Conditional gate with PSI."),
          head("p (adj)", "p_value_adjusted", "p-value after Benjamini–Hochberg correction across features."),
          head("Severity", "severity", "none/low/moderate/high from the dual-gate decision."),
          head("Importance", "importance_weight", "Feature importance weight used for the weighted drift share."),
          el("th", { scope: "col" }, "Drifted?"),
        ])),
        el("tbody", {}, features.map((f) =>
          el("tr", { class: "clickable", tabindex: "0", onclick: () => selectFeature(f.feature, detailBox), onkeydown: (e) => { if (e.key === "Enter") selectFeature(f.feature, detailBox); } }, [
            el("td", {}, f.feature),
            el("td", {}, f.test),
            el("td", {}, fmt(f.psi, 3)),
            el("td", {}, fmt(f.effect_size, 3)),
            el("td", {}, fmt(f.p_value_adjusted, 4)),
            el("td", {}, severityBadge(f.severity)),
            el("td", {}, fmt(f.importance_weight, 3)),
            el("td", {}, f.drifted ? "■ yes" : "○ no"),
          ])
        )),
      ]);
      tableBox.replaceChildren(el("div", { class: "table-wrap" }, table));
      if (features.length) selectFeature(features[0].feature, detailBox);
    }

    runSelect.addEventListener("change", loadRun);
    await loadRun();
  } catch (err) {
    errorState(root, err, () => renderDrift(root, pid));
  }
}
