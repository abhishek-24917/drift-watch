// Live stream view: simulation controls, SSE event feed, rolling series with markers.

import { api } from "../api.js";
import { el, fmt, loadingState, emptyState, errorState, projectNav, toast } from "../utils.js";
import { rollingWithMarkers } from "../charts.js";

const SCENARIOS = [
  "stationary", "sudden_covariate", "gradual_covariate", "covariate_no_perf_loss",
  "concept_no_input_drift", "outlier_burst", "quality_unit_change", "missing_spike",
];

export async function renderStream(root, pid) {
  root.replaceChildren(el("h1", {}, "Live stream (simulator)"), projectNav(pid, "stream"));
  root.append(
    el(
      "p",
      { class: "muted" },
      "Simulator: rows are generated scenarios (temperature/consumption schema), not ingestion of your real event stream. Real-row streaming ingestion is not implemented."
    )
  );

  const scenarioSel = el("select", { "aria-label": "Scenario" }, SCENARIOS.map((s) => el("option", { value: s }, s)));
  const seedInput = el("input", { type: "number", value: "42", "aria-label": "Seed" });
  const nInput = el("input", { type: "number", value: "2000", min: "100", "aria-label": "Rows" });
  const speedInput = el("input", { type: "number", value: "200", min: "1", "aria-label": "Rows per second" });
  const statusBox = el("p", { class: "muted", "aria-live": "polite" }, "No stream session yet.");
  const injectionsBox = el("div");
  const eventsList = el("ol");
  const chartBox = el("div", { class: "card" });

  let eventSource = null;
  let pollTimer = null;
  const seenEvents = new Set();
  function cleanup() {
    if (eventSource) { eventSource.close(); eventSource = null; }
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }
  // SPA navigation replaces #app content; close streams when leaving is handled by re-render.
  const origReplace = root.replaceChildren.bind(root);
  root.replaceChildren = (...args) => { cleanup(); return origReplace(...args); };

  function renderEvent(ev) {
    const key = `${ev.detector}-${ev.feature}-${ev.index}-${ev.value}`;
    if (seenEvents.has(key)) return;
    seenEvents.add(key);
    const li = el("li", {}, [
      el("strong", {}, `${ev.detector}`),
      ` on ${ev.feature} at index ${ev.index} (value ${fmt(ev.value, 3)})`,
      ev.params?.width != null ? el("span", { class: "muted" }, ` · window ${fmt(ev.params.width, 0)}, mean ${fmt(ev.params.estimation, 2)}`) : null,
    ]);
    eventsList.prepend(li);
    while (eventsList.children.length > 100) eventsList.lastChild.remove();
  }

  async function refreshSeries() {
    try {
      const series = await api.streamSeries(pid);
      const col = Object.keys(series.series)[0];
      if (col) rollingWithMarkers(chartBox, series.indices, series.series[col], series.events, series.injections, col);
      if (series.injections?.length) {
        injectionsBox.replaceChildren(
          el("h3", {}, "Ground-truth injections (simulation)"),
          el("ul", {}, series.injections.map((i) => el("li", {}, `index ${i.index} — ${i.type}: ${i.detail}`)))
        );
      }
    } catch { /* no session yet */ }
  }

  async function refreshStatus() {
    try {
      const st = await api.streamStatus(pid);
      statusBox.textContent = st.status === "none"
        ? "No stream session yet."
        : `Status: ${st.status} · row ${st.index}/${st.n_rows} · ${st.n_events} events${st.dropped_events ? ` · ${st.dropped_events} dropped (slow consumer)` : ""}`;
      if (st.injections?.length && !injectionsBox.children.length) {
        injectionsBox.replaceChildren(
          el("h3", {}, "Ground-truth injections (simulation)"),
          el("ul", {}, st.injections.map((i) => el("li", {}, `index ${i.index} — ${i.type}: ${i.detail}`)))
        );
      }
    } catch { /* ignore */ }
  }

  function startSse() {
    cleanup();
    eventSource = new EventSource(`/api/v1/projects/${pid}/stream/events`);
    eventSource.addEventListener("stream_event", (e) => { try { renderEvent(JSON.parse(e.data)); } catch {} });
    eventSource.addEventListener("done", () => { refreshStatus(); refreshSeries(); });
    eventSource.onerror = () => { /* browser retries; status poll still updates */ };
    pollTimer = setInterval(() => { refreshStatus(); refreshSeries(); }, 2500);
  }

  const mkBtn = (label, cls, fn) => el("button", {
    type: "button", class: cls || "", onclick: async (ev) => {
      ev.target.disabled = true;
      try { await fn(); } catch (e) { toast(e.message, true); } finally { ev.target.disabled = false; refreshStatus(); }
    },
  }, label);

  const controls = el("div", { class: "card" }, [
    el("h2", {}, "Simulation stream (clearly labelled synthetic data)"),
    el("div", { class: "row" }, [
      el("label", { class: "field" }, [el("span", {}, "Scenario"), scenarioSel]),
      el("label", { class: "field" }, [el("span", {}, "Seed"), seedInput]),
      el("label", { class: "field" }, [el("span", {}, "Rows"), nInput]),
      el("label", { class: "field" }, [el("span", {}, "Rows/sec"), speedInput]),
    ]),
    el("div", { class: "row", style: "margin-top:12px" }, [
      mkBtn("▶ Start stream", "", async () => {
        await api.startStream(pid, {
          scenario: scenarioSel.value,
          seed: Number(seedInput.value || 42),
          n_rows: Number(nInput.value || 2000),
          rows_per_second: Number(speedInput.value || 200),
        });
        toast("Stream started.");
        startSse();
      }),
      mkBtn("⏸ Pause", "secondary", () => api.pauseStream(pid)),
      mkBtn("▶ Resume", "secondary", () => api.resumeStream(pid)),
      mkBtn("⏹ Stop", "danger", () => api.stopStream(pid)),
      mkBtn("Run synchronous simulation", "secondary", async () => {
        const result = await api.simulate(pid, { scenario: scenarioSel.value, seed: Number(seedInput.value || 42), n_rows: Number(nInput.value || 2000) });
        (result.events || []).forEach(renderEvent);
        injectionsBox.replaceChildren(
          el("h3", {}, "Ground-truth injections (simulation)"),
          el("ul", {}, (result.injections || []).map((i) => el("li", {}, `index ${i.index} — ${i.type}: ${i.detail}`)))
        );
        toast(`Simulation done: ${result.n_events} detection event(s).`);
      }),
    ]),
    statusBox,
    injectionsBox,
  ]);
  root.append(controls, el("h2", {}, "Rolling series with detection markers"), chartBox, el("h2", {}, "Detection events (live via SSE)"), el("div", { class: "card" }, eventsList));

  await refreshStatus();
  await refreshSeries();
  const st = await api.streamStatus(pid).catch(() => ({ status: "none" }));
  if (st.status && st.status !== "none") startSse();
  return cleanup;
}
