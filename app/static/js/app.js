// ModelDriftWatch SPA router (hash-based, no framework, no build step).

import { renderOverview } from "./views/overview.js";
import { renderWizard } from "./views/wizard.js";
import { renderDrift } from "./views/drift.js";
import { renderPerformance } from "./views/performance.js";
import { renderStream } from "./views/stream.js";
import { renderReports } from "./views/reports.js";
import { renderBenchmarks } from "./views/benchmarks.js";
import { parseHash, errorState } from "./utils.js";
import { getApiKey, setApiKey } from "./api.js";

let activeCleanup = null;

async function route() {
  if (activeCleanup) { try { activeCleanup(); } catch {} activeCleanup = null; }
  const root = document.getElementById("app");
  const parts = parseHash();
  try {
    if (parts.length === 0) await renderOverview(root, null);
    else if (parts[0] === "benchmarks") renderBenchmarks(root);
    else if (parts[0] === "setup") await renderWizard(root, null);
    else if (parts[0] === "projects" && parts[1]) {
      const pid = parts[1];
      const section = parts[2] || "overview";
      if (section === "overview") await renderOverview(root, pid);
      else if (section === "setup") await renderWizard(root, pid);
      else if (section === "drift") await renderDrift(root, pid);
      else if (section === "performance") await renderPerformance(root, pid);
      else if (section === "stream") activeCleanup = (await renderStream(root, pid)) || null;
      else if (section === "reports") renderReports(root, pid);
      else await renderOverview(root, pid);
    } else {
      await renderOverview(root, null);
    }
  } catch (err) {
    errorState(root, err, route);
  }
  window.scrollTo({ top: 0 });
}

// Theme toggle (persisted), API key input.
const themeBtn = document.getElementById("theme-toggle");
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeBtn.textContent = theme === "dark" ? "☀️ Light" : "🌙 Dark";
  localStorage.setItem("driftwatch_theme", theme);
}
applyTheme(localStorage.getItem("driftwatch_theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
themeBtn.addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

const apiKeyInput = document.getElementById("api-key-input");
apiKeyInput.value = getApiKey();
apiKeyInput.addEventListener("change", () => setApiKey(apiKeyInput.value.trim()));

window.addEventListener("hashchange", route);
route();
