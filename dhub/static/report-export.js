"use strict";

// Exports the report shown on the analysis page. HTML reuses createReportView and the loaded styles.css.
const reportExportStyles = `
.report-export-page { width: min(980px, calc(100% - 48px)); }
.report-export-page h1 { font-size: 1.3rem; }
.report-export-page .panel-header > p { margin-bottom: 4px; font-size: .85rem; }
.report-export-page .run-meta { margin-top: 8px; }
.report-export-page a.button { text-decoration: none; }
.report-ref { font-weight: 650; }
.evidence-item:target { border-color: var(--focus); box-shadow: 0 0 0 2px #d4e5ff; }
@media print {
  :root { background: #fff; }
  .report-export-page { width: auto; padding: 0; }
  .report-export-page .panel { border: 0; box-shadow: none; }
  .result-item, .checklist-row { break-inside: avoid; }
}`;

function reportFileName(runId, extension) {
  const id = String(runId ?? "").replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 80) || "report";
  return `dhub-impact-${id}.${extension}`;
}

function saveReportFile(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.hidden = true;
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }
}

function reportJSON(report) {
  return JSON.stringify(report, null, 2) + "\n";
}

function loadedReportStyles() {
  const sheet = [...document.styleSheets].find(item => item.href && new URL(item.href).pathname.endsWith("/styles.css"));
  try {
    // Rules that could fetch another resource stay out of the offline file.
    return [...sheet?.cssRules ?? []].map(rule => rule.cssText).filter(text => !/url\(|@import/i.test(text)).join("\n");
  } catch {
    return "";
  }
}

function makeReportStatic(root, entries) {
  const anchors = new Map();
  for (const [id, { details }] of entries) {
    details.id = "evidence-" + (anchors.size + 1);
    anchors.set(id, details.id);
  }
  for (const panel of root.querySelectorAll("details")) panel.open = true;
  for (const button of root.querySelectorAll("button")) {
    const target = anchors.get(button.dataset.evidenceId);
    if (target) {
      const link = element("a", button.className, button.textContent);
      link.href = "#" + target;
      button.replaceWith(link);
    } else if (button.classList.contains("report-link")) {
      button.replaceWith(element("span", "report-ref", button.textContent));
    } else {
      // View Tool Call and other controls need the running application.
      button.remove();
    }
  }
  for (const actions of root.querySelectorAll(".evidence-actions:empty")) actions.remove();
  for (const node of root.querySelectorAll("*")) {
    for (const { name } of [...node.attributes]) {
      if (name.startsWith("on") || name.startsWith("data-")) node.removeAttribute(name);
    }
    if (node.matches("a") && !node.getAttribute("href")?.startsWith("#") && !evidenceUrl(node.href)) {
      node.removeAttribute("href");
    }
  }
}

function reportHTML({ title, titleLang, language, tags, runLabel, report, sourceSnapshot, requirement, locale }) {
  const { content, entries } = createReportView(report, sourceSnapshot, requirement, locale, {
    openEvidence() {}, viewTool() {},
  });
  const body = element("div", "panel-body");
  body.lang = locale;
  body.append(content);
  makeReportStatic(body, entries);

  const header = element("header", "panel-header");
  const heading = element("div", "heading-row");
  const name = element("h1", "", title);
  name.lang = titleLang;
  heading.append(name);
  if (language) heading.append(element("span", "muted report-language", language));
  const meta = element("div", "run-meta");
  for (const item of tags) meta.append(element("span", item.className, item.text));
  meta.append(element("span", "run-id", runLabel));
  header.append(element("p", "muted", tr("DHub Process Impact Analyser")), heading, meta);

  const page = document.implementation.createHTMLDocument(title);
  page.documentElement.lang = uiLocale;
  const charset = page.createElement("meta");
  charset.setAttribute("charset", "utf-8");
  const viewport = page.createElement("meta");
  viewport.name = "viewport";
  viewport.content = "width=device-width, initial-scale=1";
  const policy = page.createElement("meta");
  policy.httpEquiv = "Content-Security-Policy";
  policy.content = "default-src 'none'; style-src 'unsafe-inline'";
  const style = page.createElement("style");
  style.textContent = loadedReportStyles() + "\n" + reportExportStyles;
  page.head.prepend(charset, viewport, policy);
  page.head.append(style);
  const main = page.createElement("main");
  main.className = "shell workspace report-export-page";
  const panel = page.createElement("article");
  panel.className = "panel report-panel";
  panel.append(header, body);
  main.append(panel);
  page.body.append(main);
  return "<!doctype html>\n" + page.documentElement.outerHTML + "\n";
}
