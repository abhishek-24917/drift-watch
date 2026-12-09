// Project setup wizard: create project → register reference (model-less) → test batch.

import { api } from "../api.js";
import { el, loadingState, errorState, projectNav, toast } from "../utils.js";

function fileField(label, accept) {
  const input = el("input", { type: "file", accept, required: "required", "aria-label": label });
  return { input, wrap: el("label", { class: "field" }, [el("span", {}, label), input]) };
}

export async function renderWizard(root, pid) {
  root.replaceChildren(el("h1", {}, pid ? "Project setup & uploads" : "Create a project"));
  if (pid) root.append(projectNav(pid, "setup"));

  const errorBox = el("div");
  const showError = (e) => {
    errorBox.replaceChildren(el("div", { class: "state error", role: "alert" }, e.message || String(e)));
    toast(e.message || String(e), true);
  };

  // Step 1: project (only when creating).
  let projectId = pid ? Number(pid) : null;
  if (!projectId) {
    const nameInput = el("input", { type: "text", required: "required", placeholder: "electricity-demand", "aria-label": "Project name" });
    const taskSelect = el("select", { "aria-label": "Task type" }, [
      el("option", { value: "regression" }, "Regression"),
      el("option", { value: "binary" }, "Binary classification"),
      el("option", { value: "multiclass" }, "Multiclass"),
    ]);
    const descInput = el("input", { type: "text", placeholder: "Hourly electricity consumption", "aria-label": "Description" });
    const createBtn = el("button", {
      type: "button",
      onclick: async () => {
        try {
          createBtn.disabled = true;
          const created = await api.createProject({ name: nameInput.value.trim(), task_type: taskSelect.value, description: descInput.value || null });
          projectId = created.id;
          toast(`Project '${created.name}' created.`);
          location.hash = `#/projects/${created.id}/setup`;
        } catch (e) { showError(e); } finally { createBtn.disabled = false; }
      },
    }, "1 · Create project");
    root.append(
      el("section", { class: "card" }, [
        el("h2", {}, "Step 1 — Project"),
        el("div", { class: "row" }, [
          el("label", { class: "field" }, [el("span", {}, "Name"), nameInput]),
          el("label", { class: "field" }, [el("span", {}, "Task type"), taskSelect]),
          el("label", { class: "field" }, [el("span", {}, "Description (optional)"), descInput]),
          createBtn,
        ]),
      ])
    );
  }
  root.append(errorBox);

  // Step 2: reference upload (model-less mode explained).
  const refFile = fileField("Reference dataset (CSV or Parquet, must include a prediction column)", ".csv,.parquet");
  const schemaInput = el("textarea", { rows: "3", placeholder: '{"temperature": "numerical", "prediction": "prediction", "target": "target"}', "aria-label": "Optional feature schema JSON" });
  const refBtn = el("button", {
    type: "button",
    onclick: async () => {
      try {
        if (!projectId) throw new Error("Create the project first (step 1).");
        if (!refFile.input.files?.[0]) throw new Error("Choose a reference file first.");
        refBtn.disabled = true;
        const extra = {};
        if (schemaInput.value.trim()) extra.feature_schema = schemaInput.value.trim();
        const result = await api.uploadReference(projectId, refFile.input.files[0], extra);
        toast(`Reference registered: ${result.row_count} rows${result.has_isolation_forest ? ", Isolation Forest trained" : ""}.`);
        refResult.replaceChildren(el("pre", {}, JSON.stringify(result, null, 2)));
      } catch (e) { showError(e); } finally { refBtn.disabled = false; }
    },
  }, "2 · Upload reference");
  const refResult = el("div");
  root.append(
    el("section", { class: "card" }, [
      el("h2", {}, "Step 2 — Reference data (model-less mode)"),
      el("p", { class: "muted" }, "No model file needed: your data must carry its own prediction column (and ideally target). Pickle model upload is disabled on purpose — loading pickles executes arbitrary code."),
      el("div", { class: "row" }, [
        refFile.wrap,
        el("label", { class: "field", style: "flex:1;min-width:280px" }, [el("span", {}, "Feature schema JSON (optional — inferred if blank)"), schemaInput]),
        refBtn,
      ]),
      refResult,
    ])
  );

  // Step 3: batch upload.
  const batchFile = fileField("New batch (CSV or Parquet)", ".csv,.parquet");
  const batchBtn = el("button", {
    type: "button",
    onclick: async () => {
      try {
        if (!projectId) throw new Error("Create the project first (step 1).");
        if (!batchFile.input.files?.[0]) throw new Error("Choose a batch file first.");
        batchBtn.disabled = true;
        const result = await api.uploadBatch(projectId, batchFile.input.files[0]);
        toast(`Batch analyzed: dataset_drift=${result.dataset_drift}, drifted share ${(result.drifted_feature_share * 100).toFixed(0)}%.`);
        batchResult.replaceChildren(
          el("p", {}, [
            `Drift run #${result.drift_run_id} — `,
            el("a", { href: `#/projects/${projectId}/drift` }, "open drift explorer"),
            " · ",
            el("a", { href: `#/projects/${projectId}/overview` }, "see recommendation"),
          ])
        );
      } catch (e) { showError(e); } finally { batchBtn.disabled = false; }
    },
  }, "3 · Upload batch & analyze");
  const batchResult = el("div");
  root.append(
    el("section", { class: "card" }, [
      el("h2", {}, "Step 3 — Test with a new batch"),
      el("div", { class: "row" }, [batchFile.wrap, batchBtn]),
      batchResult,
    ])
  );
}
