// Plotly helpers (Plotly.js loaded from CDN in index.html).

export function hasPlotly() {
  return typeof window !== "undefined" && Boolean(window.Plotly);
}

function themeColors() {
  const dark = document.documentElement.dataset.theme === "dark";
  return {
    text: dark ? "#e7edf3" : "#17202a",
    grid: dark ? "#2c3a4a" : "#d5dce4",
    paper: dark ? "#18202b" : "#ffffff",
  };
}

function layoutBase(title, extra = {}) {
  const c = themeColors();
  return {
    title,
    paper_bgcolor: c.paper,
    plot_bgcolor: c.paper,
    font: { color: c.text },
    xaxis: { gridcolor: c.grid },
    yaxis: { gridcolor: c.grid },
    margin: { t: 44, r: 16, b: 44, l: 56 },
    ...extra,
  };
}

export function drawChart(container, traces, layoutExtra = {}) {
  container.replaceChildren();
  const div = document.createElement("div");
  div.className = "chart";
  container.append(div);
  if (!hasPlotly()) {
    div.innerHTML = '<p class="state error">Plotly failed to load (network/CSP). Charts are unavailable; tables still work.</p>';
    return div;
  }
  window.Plotly.react(div, traces, layoutBase(layoutExtra.title || "", layoutExtra), { responsive: true, displaylogo: false });
  return div;
}

export function histogramOverlay(container, dist) {
  const isNumeric = dist.kind === "numeric";
  const width = isNumeric ? 0.8 : 0.6;
  drawChart(
    container,
    [
      { x: dist.bins, y: dist.reference, type: isNumeric ? "bar" : "bar", name: "reference", opacity: 0.75, width },
      { x: dist.bins, y: dist.current, type: "bar", name: "current", opacity: 0.65, width },
    ],
    { title: `Distribution proportions — ${dist.feature}`, barmode: "overlay", xaxis: { title: isNumeric ? "bin" : "category" }, yaxis: { title: "share of rows" } }
  );
}

export function binnedEcdf(container, dist) {
  const cumulative = (arr) => arr.reduce((acc, v, i) => [...acc, (acc[i - 1] || 0) + v], []);
  drawChart(
    container,
    [
      { x: dist.bins, y: cumulative(dist.reference), mode: "lines", name: "reference ECDF (binned)" },
      { x: dist.bins, y: cumulative(dist.current), mode: "lines", name: "current ECDF (binned)" },
    ],
    { title: `Empirical CDF (binned) — ${dist.feature}`, yaxis: { title: "cumulative share" } }
  );
}

export function psiHeatmap(container, runs) {
  // runs: [{id, features:[{feature, psi}]}]
  const features = [...new Set(runs.flatMap((r) => r.features.map((f) => f.feature)))];
  const z = runs.map((r) => features.map((f) => r.features.find((x) => x.feature === f)?.psi ?? null));
  drawChart(container, [
    {
      z, x: features, y: runs.map((r) => `run ${r.id}`), type: "heatmap",
      colorscale: [[0, "#e5f6e8"], [0.1, "#fde68a"], [0.25, "#fb923c"], [1, "#b91c1c"]],
      hovertemplate: "run %{y}<br>%{x}: PSI %{z:.3f}<extra></extra>",
    },
  ], { title: "PSI over time (features × runs)", yaxis: { autorange: "reversed" } });
}

export function lineChart(container, seriesList, title, xTitle = "", yTitle = "") {
  // seriesList: [{name, x, y, color?}]
  drawChart(
    container,
    seriesList.map((s) => ({ x: s.x, y: s.y, mode: "lines", name: s.name })),
    { title, xaxis: { title: xTitle }, yaxis: { title: yTitle } }
  );
}

export function rollingWithMarkers(container, indices, values, events, injections, title) {
  const vlines = [];
  for (const ev of events || []) {
    vlines.push({ type: "line", x0: ev.index, x1: ev.index, yref: "paper", y0: 0, y1: 1, line: { color: "#b91c1c", width: 1.5, dash: "dot" } });
  }
  for (const inj of injections || []) {
    vlines.push({ type: "line", x0: inj.index, x1: inj.index, yref: "paper", y0: 0, y1: 1, line: { color: "#15803d", width: 1.5, dash: "dash" } });
  }
  drawChart(
    container,
    [{ x: indices, y: values, mode: "lines", name: title }],
    { title: `${title} (rolling mean) — red dotted = ADWIN detections, green dashed = injected ground truth`, shapes: vlines, xaxis: { title: "stream index" } }
  );
}
