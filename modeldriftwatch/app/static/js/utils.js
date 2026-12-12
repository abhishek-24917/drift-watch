// DOM helpers, formatting, severity badges, loading/empty/error states, toasts.

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "dataset") Object.assign(node.dataset, v);
    else node.setAttribute(k, v);
  }
  for (const child of [].concat(children)) {
    if (child === null || child === undefined) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function fmt(value, digits = 3) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  if (typeof value !== "number") return String(value);
  if (Math.abs(value) !== 0 && Math.abs(value) < 0.001) return value.toExponential(2);
  return Number(value.toFixed(digits)).toString();
}

export function fmtPct(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export const SEVERITY_META = {
  OK: { cls: "ok", icon: "✓", label: "OK" },
  none: { cls: "none", icon: "○", label: "none" },
  low: { cls: "low", icon: "▽", label: "low" },
  moderate: { cls: "moderate", icon: "▲", label: "moderate" },
  high: { cls: "high", icon: "▲▲", label: "high" },
  WATCH: { cls: "watch", icon: "◐", label: "WATCH" },
  WARNING: { cls: "warning", icon: "▲", label: "WARNING" },
  CRITICAL: { cls: "critical", icon: "■", label: "CRITICAL" },
};

export function severityBadge(severity) {
  const meta = SEVERITY_META[severity] || SEVERITY_META.none;
  return el("span", { class: `badge ${meta.cls}`, "aria-label": `severity ${severity}` }, [
    el("span", { "aria-hidden": "true" }, meta.icon),
    document.createTextNode(meta.label),
  ]);
}

export function loadingState(root, message = "Loading…") {
  root.replaceChildren(el("div", { class: "state" }, [el("span", { class: "spinner", "aria-hidden": "true" }), ` ${message}`]));
}

export function emptyState(root, title, hint = "") {
  root.replaceChildren(
    el("div", { class: "state" }, [
      el("p", {}, el("strong", {}, title)),
      hint ? el("p", { class: "muted" }, hint) : null,
    ])
  );
}

export function errorState(root, error, retryFn) {
  const children = [
    el("p", {}, el("strong", {}, "Something went wrong.")),
    el("p", {}, error?.message || String(error)),
  ];
  if (retryFn) {
    children.push(el("button", { type: "button", class: "secondary", onclick: retryFn }, "Retry"));
  }
  root.replaceChildren(el("div", { class: "state error", role: "alert" }, children));
}

export function toast(message, isError = false) {
  const box = document.getElementById("toast");
  const item = el("div", { class: `toast-item${isError ? " error" : ""}` }, message);
  box.append(item);
  setTimeout(() => item.remove(), 6000);
}

export function tip(text) {
  return { "data-tip": text, tabindex: "0" };
}

export function projectNav(pid, active) {
  const links = [
    ["overview", "Overview"],
    ["setup", "Setup / upload"],
    ["drift", "Drift explorer"],
    ["performance", "Performance"],
    ["stream", "Live stream"],
    ["reports", "Reports"],
  ];
  return el(
    "nav",
    { class: "project-nav", "aria-label": "Project sections" },
    links.map(([key, label]) =>
      el("a", { href: `#/projects/${pid}/${key}`, class: key === active ? "active" : "" }, label)
    )
  );
}

export function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const parts = raw.split("/").filter(Boolean);
  return parts;
}

export function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
