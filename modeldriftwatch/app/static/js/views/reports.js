// Reports: generate (HTML+JSON), list, view inline, download.

import { api } from "../api.js";
import { el, loadingState, emptyState, errorState, projectNav, toast } from "../utils.js";

export async function renderReports(root, pid) {
  loadingState(root, "Loading reports…");
  try {
    const reports = await api.listReports(pid);
    root.replaceChildren(el("h1", {}, "Reports"), projectNav(pid, "reports"));

    const genBtn = el("button", {
      type: "button",
      onclick: async () => {
        try {
          genBtn.disabled = true;
          await api.createReport(pid);
          toast("Report generated (HTML + JSON).");
          renderReports(root, pid);
        } catch (e) { toast(e.message, true); } finally { genBtn.disabled = false; }
      },
    }, "Generate report for latest drift run");
    root.append(
      el("div", { class: "card" }, [
        el("p", {}, "HTML report is print-friendly (browser “Save as PDF” works) and embeds Plotly figures; JSON carries the same payload for machines. Includes an Evidently cross-check appendix."),
        genBtn,
      ])
    );

    if (!reports.length) {
      const box = el("div");
      root.append(box);
      emptyState(box, "No reports yet.", "Generate one once at least one batch has been analyzed.");
      return;
    }
    const table = el("table", {}, [
      el("thead", {}, el("tr", {}, ["Format", "Kind", "Drift run", "Generated", "Actions"].map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, reports.map((r) =>
        el("tr", {}, [
          el("td", {}, r.format.toUpperCase()),
          el("td", {}, r.kind),
          el("td", {}, r.drift_run_id ?? "—"),
          el("td", {}, new Date(r.created_at).toLocaleString()),
          el("td", {}, [
            el("button", {
              type: "button", class: "btn secondary",
              onclick: async () => { try { await api.downloadReport(r.id, { inline: true }); } catch (e) { toast(e.message, true); } },
            }, "View"),
            " · ",
            el("button", {
              type: "button", class: "btn secondary",
              onclick: async () => { try { await api.downloadReport(r.id); } catch (e) { toast(e.message, true); } },
            }, "Download"),
          ]),
        ])
      )),
    ]);
    root.append(el("div", { class: "table-wrap" }, table));
  } catch (err) {
    errorState(root, err, () => renderReports(root, pid));
  }
}
