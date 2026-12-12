// Overview dashboard + per-project view (four separate signal indicators).

import { api } from "../api.js";
import { el, fmt, fmtPct, loadingState, emptyState, errorState, severityBadge, projectNav, tip, toast } from "../utils.js";

async function latestRun(pid) {
  const runs = await api.driftRuns(pid);
  return runs[0] || null;
}

function signalCard(title, tipText, valueNode, badgeSeverity) {
  return el("div", { class: "card signal" }, [
    el("span", { ...tip(title), class: "muted", ...tip(tipText) }, title),
    el("span", { class: "value" }, valueNode),
    severityBadge(badgeSeverity),
  ]);
}

async function projectSignals(pid) {
  const [run, snapshotList, history] = await Promise.all([
    latestRun(pid).catch(() => null),
    api.performanceSnapshots(pid).catch(() => []),
    api.streamHistory(pid).catch(() => []),
  ]);
  const predDrifted = run?.prediction_drift?.features?.some((f) => f.drifted);
  const errorEvents = history.filter((e) => e.feature === "__error__").length;
  const latestSnap = snapshotList[0];
  return { run, predDrifted: Boolean(predDrifted), errorEvents, latestSnap };
}

export async function renderOverview(root, pid) {
  loadingState(root, "Loading projects…");
  try {
    const projects = await api.listProjects();
    root.replaceChildren();
    root.append(el("h1", {}, pid ? "Project overview" : "ModelDriftWatch overview"));
    root.append(
      el("p", { class: "muted" }, [
        "Four separate signals — ",
        el("span", tip("Did the input data change vs the reference? Test: KS/chi-square + PSI + effect-size gate."), "data drift"),
        ", ",
        el("span", tip("Did model outputs change? Same tests on the prediction column, run separately."), "prediction drift"),
        ", ",
        el("span", tip("Hint from error-stream detectors (ADWIN/DDM). Provable only with labels."), "concept signal"),
        ", ",
        el("span", tip("Did accuracy actually drop? Only measurable once ground-truth labels arrive."), "measured performance"),
        ". Drift is not degradation.",
      ])
    );

    if (!pid) {
      const headerRow = el("div", { class: "row" }, [
        el("h2", {}, "Projects"),
        el("a", { class: "btn", href: "#/setup" }, "+ New project"),
      ]);
      root.append(headerRow);
      if (!projects.length) {
        const empty = el("div");
        root.append(empty);
        emptyState(empty, "No projects yet.", "Create one, register reference data (model-less is fine), then upload a batch.");
        return;
      }
      const grid = el("div", { class: "grid grid-cards" });
      root.append(grid);
      for (const project of projects) {
        const card = el("a", { class: "card", href: `#/projects/${project.id}/overview` }, [
          el("h3", {}, project.name),
          el("p", { class: "muted" }, `${project.task_type} · created ${new Date(project.created_at).toLocaleDateString()}`),
          el("p", {}, "View four signals, drift explorer, performance and stream →"),
        ]);
        grid.append(card);
      }
      return;
    }

    const project = projects.find((p) => p.id === Number(pid));
    if (!project) throw new Error("Project not found (it may have been deleted).");
    root.append(projectNav(pid, "overview"));

    const recBox = el("div");
    root.append(recBox);
    loadingState(recBox, "Loading latest recommendation…");
    api.latestRecommendation(pid)
      .then((rec) => {
        if (!rec) {
          emptyState(recBox, "No recommendation yet.", "Upload a batch to trigger drift analysis and a recommendation.");
          return;
        }
        recBox.replaceChildren(
          el("div", { class: `card banner ${rec.severity === "CRITICAL" ? "critical" : rec.severity === "WARNING" ? "warning" : ""}` }, [
            el("strong", {}, `Recommendation: ${rec.action} `),
            severityBadge(rec.severity),
            el("span", { class: "muted" }, ` · confidence ${fmt(rec.confidence, 2)}${rec.secondary_actions?.length ? ` · also ${rec.secondary_actions.join(", ")}` : ""}`),
            el("p", {}, rec.summary),
            rec.evidence?.length ? el("ul", {}, rec.evidence.slice(0, 4).map((e) => el("li", {}, e))) : null,
            el("a", { href: `#/projects/${pid}/drift` }, "Inspect evidence in the drift explorer →"),
          ])
        );
      })
      .catch((e) => errorState(recBox, e, () => renderOverview(root, pid)));

    const signalsBox = el("div", { class: "grid grid-4" });
    root.append(el("h2", {}, "Four signals (latest run)"));
    root.append(signalsBox);
    fillSignals(signalsBox, await projectSignals(pid).catch((e) => ({ error: e })));

    const actions = el("div", { class: "row" }, [
      el("a", { class: "btn secondary", href: `#/projects/${pid}/setup` }, "Upload data"),
      el("a", { class: "btn secondary", href: `#/projects/${pid}/drift` }, "Drift explorer"),
      el("a", { class: "btn secondary", href: `#/projects/${pid}/performance` }, "Performance"),
      el("a", { class: "btn secondary", href: `#/projects/${pid}/stream` }, "Live stream"),
    ]);
    root.append(el("h2", {}, "Continue"), actions);

    const alertsBox = el("div");
    root.append(el("h2", {}, "Alerts"), alertsBox);
    fillAlerts(alertsBox, pid);
  } catch (err) {
    errorState(root, err, () => renderOverview(root, pid));
  }
}

function fillAlerts(box, pid) {
  api.alerts(pid)
    .then((alerts) => {
      if (!alerts.length) {
        emptyState(box, "No alerts yet.", "WARNING/CRITICAL recommendations and webhook deliveries appear here.");
        return;
      }
      const list = el("ul", { class: "alerts-list" });
      for (const a of alerts.slice(0, 20)) {
        const status = a.channel === "webhook" ? `${a.status} · ${a.attempts} attempt(s)` : a.status;
        list.append(
          el("li", {}, [
            severityBadge(a.level),
            el("span", {}, ` ${a.channel} · ${status} — ${a.message}`),
            a.last_error ? el("span", { class: "muted" }, ` (${a.last_error})`) : null,
          ])
        );
      }
      box.replaceChildren(list);
    })
    .catch((e) => errorState(box, e, () => fillAlerts(box, pid)));
}

function fillSignals(box, data) {
  if (data.error || !data.run) {
    const msg = data.error ? data.error.message : "No drift runs yet — upload a batch to populate the four signals.";
    box.replaceChildren(
      el("div", { class: "state" }, msg)
    );
    return;
  }
  const { run, predDrifted, errorEvents, latestSnap } = data;
  const driftSev = run.dataset_drift ? "high" : run.drifted_feature_share > 0 ? "low" : "none";
  box.replaceChildren(
    signalCard(
      "Data drift",
      "Inputs changed vs reference? KS/chi-square + PSI with BH correction and effect gate.",
      run.dataset_drift ? "Drifted" : "Stable",
      driftSev
    ),
    signalCard(
      "Prediction drift",
      "Outputs changed? Same tests on the prediction column as a separate run.",
      predDrifted ? "Drifted" : "Stable",
      predDrifted ? "moderate" : "none"
    ),
    signalCard(
      "Concept signal",
      "Error-stream detectors (ADWIN/DDM) hint the input→target relationship changed. Needs labels to prove.",
      errorEvents ? `${errorEvents} events` : "None",
      errorEvents ? "warning" : "none"
    ),
    signalCard(
      "Measured performance",
      "Actual accuracy change vs labels. Without labels this stays unknown — drift never substitutes for it.",
      latestSnap ? `${latestSnap.n_labeled} labeled` : "No labels",
      latestSnap ? "low" : "none"
    )
  );
  const note = el("p", { class: "muted" }, [
    `Latest run #${run.id}: drifted share ${fmtPct(run.drifted_feature_share)}` +
      (run.low_confidence ? " · LOW CONFIDENCE (small batch)" : "") +
      (latestSnap ? ` · latest snapshot coverage ${fmtPct(latestSnap.label_coverage)}` : " · no performance snapshot yet"),
  ]);
  box.after(note);
}
