// Benchmarks page (Phase 9) — honest empty state until the harness lands.
// Reports live in views/reports.js (Phase 8).

import { el, emptyState } from "../utils.js";

export function renderBenchmarks(root) {
  root.replaceChildren(el("h1", {}, "Detector benchmarks"));
  const box = el("div");
  root.append(box);
  emptyState(box, "Benchmark results arrive in Phase 9.", "Every detector (KS, PSI, ADWIN, error-stream, Isolation Forest) will be scored over every scenario × several seeds: detection delay, false-positive rate, drifted-feature precision/recall.");
}
