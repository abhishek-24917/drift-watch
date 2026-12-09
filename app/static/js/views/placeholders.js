// Reports (Phase 8) and Benchmarks (Phase 9) pages — honest empty states until backend lands.

import { el, emptyState, projectNav } from "../utils.js";

export function renderReports(root, pid) {
  root.replaceChildren(el("h1", {}, "Reports"), pid ? projectNav(pid, "reports") : null);
  const box = el("div");
  root.append(box);
  emptyState(box, "Reports arrive in Phase 8.", "On-demand and scheduled HTML/JSON reports (executive summary, four signals, drift tables + plots, performance CIs, Evidently appendix) are built next phase against this same layout.");
}

export function renderBenchmarks(root) {
  root.replaceChildren(el("h1", {}, "Detector benchmarks"));
  const box = el("div");
  root.append(box);
  emptyState(box, "Benchmark results arrive in Phase 9.", "Every detector (KS, PSI, ADWIN, error-stream, Isolation Forest) will be scored over every scenario × several seeds: detection delay, false-positive rate, drifted-feature precision/recall.");
}
