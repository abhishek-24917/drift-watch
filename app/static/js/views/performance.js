// Performance view: snapshots, before/after comparison with CIs, coverage, challengers.

import { api } from "../api.js";
import { el, fmt, fmtPct, loadingState, emptyState, errorState, severityBadge, projectNav, tip, toast } from "../utils.js";
import { drawChart, lineChart } from "../charts.js";

export async function renderPerformance(root, pid) {
  loadingState(root, "Loading performance…");
  try {
    const [snapshots, comparison, challengers, batches] = await Promise.all([
      api.performanceSnapshots(pid).catch(() => []),
      api.performanceComparison(pid).catch((e) => ({ error: e.message })),
      api.challengers(pid).catch(() => []),
      api.listBatches(pid).catch(() => []),
    ]);
    root.replaceChildren(el("h1", {}, "Performance"), projectNav(pid, "performance"));

    // --- Before/after comparison -------------------------------------------
    const compBox = el("div", { class: "card" });
    root.append(el("h2", {}, "Before vs after drift (bootstrap CIs)"), compBox);
    if (comparison.error) {
      compBox.replaceChildren(el("p", { class: "state error" }, comparison.error));
    } else if (comparison.status === "insufficient_labels") {
      compBox.replaceChildren(
        el("p", {}, el("span", { class: "badge watch" }, "◐ insufficient labels")),
        el("p", {}, comparison.reason || "Not enough labeled rows to judge performance change."),
        el("p", { class: "muted" }, `Baseline: ${comparison.baseline.n_labeled} labeled · Current: ${comparison.current.n_labeled} labeled. Drift alone never proves degradation.`)
      );
    } else {
      const sev = comparison.status === "degraded" ? "CRITICAL" : comparison.status === "improved" ? "OK" : "WATCH";
      const rows = Object.entries(comparison.deltas || {}).map(([name, d]) =>
        el("tr", {}, [
          el("td", {}, name),
          el("td", {}, fmt(d.baseline, 4)),
          el("td", {}, fmt(d.current, 4)),
          el("td", {}, fmt(d.delta, 4)),
          el("td", {}, d.ci_low == null ? "—" : `[${fmt(d.ci_low, 4)}, ${fmt(d.ci_high, 4)}]`),
        ])
      );
      compBox.replaceChildren(
        el("p", {}, [severityBadge(sev), el("strong", {}, ` ${comparison.status.replaceAll("_", " ")}`), el("span", { class: "muted" }, ` — primary metric: ${comparison.primary_metric}`)]),
        el("p", {}, comparison.reason || ""),
        el("div", { class: "table-wrap" }, el("table", {}, [
          el("thead", {}, el("tr", {}, ["Metric", "Baseline", "Current", "Delta", "95% CI"].map((h) => el("th", { scope: "col" }, h)))),
          el("tbody", {}, rows),
        ]))
      );
    }

    // --- Snapshot timeline + coverage --------------------------------------
    root.append(el("h2", {}, "Metric timeline & label coverage"));
    const snap = [...snapshots].reverse();
    if (!snap.length) {
      const box = el("div");
      root.append(box);
      emptyState(box, "No performance snapshots yet.", "Submit delayed labels for a batch below (or in the API) to measure real performance.");
    } else {
      const chartBox = el("div", { class: "card" });
      root.append(chartBox);
      const primary = Object.keys(snap[snap.length - 1].metrics || {})[0] || "rmse";
      const metricName = ["rmse", "mae", "f1", "macro_f1", "accuracy"].find((m) => snap.some((s) => s.metrics?.[m] != null)) || primary;
      lineChart(chartBox, [{
        name: metricName,
        x: snap.map((s) => s.id),
        y: snap.map((s) => s.metrics?.[metricName] ?? null),
      }], `Snapshot ${metricName} over time`, "snapshot id", metricName);

      const latest = snap[snap.length - 1];
      const covBox = el("div", { class: "card" }, [
        el("h3", { ...tip("Share of the latest batch's rows that have ground-truth labels. Low coverage = weak evidence.") }, "Label coverage (latest)"),
        el("div", { class: "progress", role: "progressbar", "aria-valuenow": String(Math.round((latest.label_coverage || 0) * 100)), "aria-valuemin": "0", "aria-valuemax": "100" },
          el("div", { style: `width:${(latest.label_coverage || 0) * 100}%` })),
        el("p", {}, `${fmtPct(latest.label_coverage)} · ${latest.n_labeled} labeled rows (batch ${latest.batch_id ?? "—"})`),
      ]);
      root.append(covBox);
    }

    // --- Delayed labels upload ----------------------------------------------
    root.append(el("h2", {}, "Submit delayed labels"));
    const batchSelect = el("select", { "aria-label": "Batch" },
      batches.map((b) => el("option", { value: String(b.id) }, `Batch ${b.id} (${b.row_count} rows)`)));
    const labelFile = el("input", { type: "file", accept: ".csv,.parquet", "aria-label": "Labels CSV or Parquet" });
    const submitBtn = el("button", {
      type: "button",
      onclick: async () => {
        try {
          if (!labelFile.files?.[0]) throw new Error("Choose a labels file (columns: row_key, label).");
          submitBtn.disabled = true;
          const result = await api.submitLabels(pid, batchSelect.value, labelFile.files[0]);
          toast(`Labels applied: matched ${result.matched}, unmatched ${result.unmatched}.`);
          renderPerformance(root, pid);
        } catch (e) {
          toast(e.message, true);
        } finally { submitBtn.disabled = false; }
      },
    }, "Submit labels");
    root.append(el("div", { class: "card row" }, [
      el("label", { class: "field" }, [el("span", {}, "Batch"), batchSelect]),
      el("label", { class: "field" }, [el("span", {}, "Labels file (row_key,label)"), labelFile]),
      submitBtn,
    ]));

    // --- Challengers ----------------------------------------------------------
    root.append(el("h2", {}, "Champion vs challengers"));
    const challBox = el("div", { class: "card" });
    root.append(challBox);
    if (!challengers.length) {
      challBox.replaceChildren(el("p", { class: "muted" }, "No challenger runs yet. Run challengers from the API (POST /challengers/run) once labeled data exists."));
    } else {
      const byType = {};
      for (const s of [...challengers].reverse()) {
        (byType[s.challenger_type] ||= []).push(s);
      }
      const chartEl = el("div");
      challBox.append(chartEl);
      drawChart(chartEl, Object.entries(byType).map(([type, list]) => ({
        x: list.map((s) => s.id), y: list.map((s) => s.rolling_metric), mode: "lines+markers", name: type,
      })), { title: "Challenger rolling primary metric (lower is better for RMSE)", xaxis: { title: "snapshot id" } });
      const runBtn = el("button", {
        type: "button", class: "secondary",
        onclick: async () => {
          try {
            runBtn.disabled = true;
            const result = await api.runChallengers(pid, 2000);
            const winner = result.challengers.find((c) => c.beats_champion);
            toast(winner ? `${winner.type} challenger beats champion — see recommendations.` : "Challengine run complete; no challenger beat the champion by the margin.");
            renderPerformance(root, pid);
          } catch (e) { toast(e.message, true); } finally { runBtn.disabled = false; }
        },
      }, "Run challengers now");
      challBox.append(el("p", { class: "muted" }, "River prequential (test-then-train) and LightGBM window (temporal holdout) challengers. Promotion is explicit, never automatic."), runBtn);
    }
  } catch (err) {
    errorState(root, err, () => renderPerformance(root, pid));
  }
}
