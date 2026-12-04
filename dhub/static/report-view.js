"use strict";

const impactKinds = {
  process: "Process step", business_rule: "Business rule", code: "Code", configuration: "Configuration",
  test: "Test", downstream: "Downstream", conflict: "Conflict",
};
const impactEffects = { direct_change: "Direct change", indirect_effect: "Indirect impact", verify: "Verify" };
const checklistStatuses = {
  impacted: "Affected", potential: "Potential impact", not_impacted: "Not affected",
  not_applicable: "Not applicable", unknown: "Unverified", not_checked: "Not checked",
};
const coverageLabels = {
  knowledge_snapshot_id: "Knowledge snapshot", snapshot_id: "Snapshot", knowledge: "Knowledge sources",
  documents: "Documents", repositories: "Repositories", repo_id: "Repository", branch: "Branch",
  commit_sha: "Commit", available: "Available", codegraph_available: "CodeGraph available",
  limitations: "Limitations", missing: "Missing sources", notes: "Notes", status: "Status",
  codegraph_status: "CodeGraph status", skipped_pages: "Skipped pages", document_count: "Document count",
};
const coverageStatuses = { ...statuses, available: "Available", unavailable: "Unavailable", stale: "Stale" };

function evidenceUrl(value) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function reportList(value, locale) {
  const list = element("ul", "bullet-list");
  const entries = Array.isArray(value) ? value.map(item => ["", item]) : Object.entries(value ?? {});
  for (const [key, item] of entries) {
    const name = key ? tr(label(coverageLabels, key), locale) : "";
    const row = element("li");
    if (item && typeof item === "object") {
      if (name) row.append(element("span", "", name));
      row.append(reportList(item, locale));
    } else {
      const display = item === true ? tr("Yes", locale) : item === false ? tr("No", locale) : (item ?? tr("Unknown", locale));
      const text = key === "status" || key === "codegraph_status" ? tr(label(coverageStatuses, display), locale) : display;
      row.textContent = name ? name + " · " + text : text;
    }
    list.append(row);
  }
  return list;
}

function reportButton(text, action, className = "button subtle") {
  const button = element("button", className, text);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function focusReportItem(node) {
  for (let panel = node.closest("details"); panel; panel = panel.parentElement.closest("details")) {
    panel.open = true;
  }
  node.scrollIntoView({ block: "center" });
  (node.matches("details") ? node.querySelector("summary") : node).focus({ preventScroll: true });
}

function createReportView(report, sourceSnapshot, rawRequirement, locale, { openEvidence, viewTool }) {
  const content = document.createDocumentFragment();
  const entries = new Map();
  const assessment = report.checklist_assessment?.schema_version === 1 ? report.checklist_assessment : null;
  const text = key => tr(key, locale);
  const linkEvidence = (parent, ids) => evidenceLinks(
    parent, ids?.filter(id => entries.has(id)), openEvidence, locale,
  );
  const section = (parent, title, depth = "h3") => {
    const group = element("section", "report-section");
    group.append(element(depth, "", text(title)));
    parent.append(group);
    return group;
  };
  const field = (parent, title, value) => {
    if (value) parent.append(element("p", "text-block", text(title) + " · " + value));
  };
  const checklistTag = (status, reviewed) => tag(
    status === "unknown" && !reviewed ? "not_checked" : status, checklistStatuses, locale,
  );

  for (const evidence of report.evidence ?? []) {
    const details = element("details", "result-item evidence-item");
    details.append(element("summary", "", [evidence.evidence_id, formatLocator(evidence, locale)].filter(Boolean).join(" · ")));
    if (evidence.excerpt) details.append(element("pre", "", asText(evidence.excerpt)));
    const actions = element("div", "evidence-actions");
    const url = evidenceUrl(evidence.source_url || evidence.commit_url);
    if (url) {
      const link = element("a", "button subtle", text("Open Source"));
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      actions.append(link);
    }
    if (evidence.tool_span_id) {
      actions.append(reportButton(text("View Tool Call"), () => viewTool(evidence.tool_span_id)));
    }
    if (actions.childElementCount) details.append(actions);
    entries.set(evidence.evidence_id, { evidence, details });
  }

  const impacts = new Map();
  for (const impact of report.impact_items ?? []) {
    const card = element("article", "result-item");
    card.tabIndex = -1;
    const title = impact.target || impact.id;
    card.append(element("p", "result-title", title));
    const tags = element("div", "inline-tags");
    if (impact.kind) tags.append(tag(impact.kind, impactKinds, locale));
    if (impact.effect) tags.append(tag(impact.effect, impactEffects, locale));
    if (impact.status) tags.append(tag(impact.status, statuses, locale));
    if (tags.childElementCount) card.append(tags);
    if (impact.reason) card.append(element("p", "text-block", impact.reason));
    linkEvidence(card, impact.evidence_ids);
    impacts.set(impact.id, { title, card });
  }

  function related(parent, title, ids, items) {
    const links = ids?.map(id => items.get(id)).filter(Boolean) ?? [];
    if (!links.length) return;
    const line = element("div", "report-related");
    line.append(element("span", "muted", text(title)));
    for (const item of links) {
      line.append(reportButton(item.title, () => focusReportItem(item.card), "report-link"));
    }
    parent.append(line);
  }

  for (const impact of report.impact_items ?? []) {
    related(impacts.get(impact.id).card, "Related impacts", impact.related_item_ids, impacts);
  }

  const scenarios = new Map();
  for (const [index, scenario] of (report.regression_scenarios ?? []).entries()) {
    const card = element("article", "result-item");
    card.tabIndex = -1;
    const title = scenario.name || text("Regression scenario");
    card.append(element("p", "result-title", title));
    field(card, "Conditions", scenario.given);
    field(card, "Action", scenario.when);
    field(card, "Current behavior", scenario.before);
    field(card, "Proposed behavior", scenario.proposed);
    related(card, "Existing tests", scenario.existing_test_ids, impacts);
    linkEvidence(card, scenario.evidence_ids);
    scenarios.set(scenario.id || index, { title, card });
  }

  if (report.summary) content.append(element("p", "lead", report.summary));
  const request = section(content, assessment ? "Requirement Information" : "Request and Current Support");
  if (report.requirement_summary) request.append(element("p", "text-block", report.requirement_summary));
  if (assessment) {
    const info = assessment.requirement_info || {};
    field(request, "Jira ID", info.jira_id);
    field(request, "Requirement title", info.title);
    field(request, "Change type", info.change_type);
    field(request, "Assessment date", info.assessment_date);
    field(request, "Scope", info.scope);
    field(request, "Participants", Object.entries(info.participants ?? {}).map(([role, name]) => role + " · " + name).join(" / "));
    if (rawRequirement) {
      const original = element("details", "result-item");
      original.append(element("summary", "", text("Original request")), element("p", "text-block", rawRequirement));
      request.append(original);
    }
  }
  if (report.current_support) {
    const support = report.current_support;
    const line = element("div", "inline-tags");
    if (support.status) line.append(tag(support.status, statuses, locale));
    if (support.reason) line.append(element("span", "text-block", support.reason));
    if (line.childElementCount) request.append(line);
    linkEvidence(request, support.evidence_ids);
  }
  if (report.assumptions?.length) request.append(reportList(report.assumptions, locale));

  let summary = content;
  if (assessment) {
    const modules = new Map();
    const checkedCount = (done, total) => tr("{done}/{total} checked", locale, { done, total });
    for (const module of assessment.modules ?? []) {
      const details = element("details", "result-item checklist-module");
      const heading = element("summary", "checklist-heading");
      heading.append(
        element("span", "result-title", module.title),
        checklistTag(module.status, module.reviewed_count),
        element("span", "muted", checkedCount(module.reviewed_count, module.checks.length)),
      );
      details.append(heading);
      for (const check of module.checks) {
        const row = element("article", "checklist-row");
        const labels = element("div", "inline-tags");
        labels.append(element("span", "checklist-role", check.role), checklistTag(check.status, check.assessment_stage === "reviewed"));
        row.append(labels, element("p", "result-title", check.question), element("p", "text-block", check.conclusion));
        field(row, "Scope", check.scope);
        if (check.requirement_quote) row.append(element("blockquote", "text-block", check.requirement_quote));
        related(row, "Related impacts", check.impact_item_ids, impacts);
        related(row, "Regressions", check.regression_scenario_ids, scenarios);
        linkEvidence(row, check.evidence_ids);
        if (!check.evidence_ids?.length && check.investigation_span_ids?.length) {
          const actions = element("div", "evidence-actions");
          for (const spanId of check.investigation_span_ids) {
            actions.append(reportButton(text("View Tool Call"), () => viewTool(spanId)));
          }
          row.append(actions);
        }
        details.append(row);
      }
      modules.set(module.module_id, details);
    }
    const radar = element("div", "report-radar");
    for (const area of assessment.radar ?? []) {
      const card = element("article", "result-item radar-item");
      const module = modules.get(area.module_ids[0]);
      const title = module
        ? reportButton(area.title, () => focusReportItem(module), "report-link")
        : element("p", "result-title", area.title);
      card.append(title, checklistTag(area.status, area.reviewed_count));
      card.append(element("p", "text-block", area.reason));
      card.append(element("p", "muted", checkedCount(area.reviewed_count, area.check_count)));
      radar.append(card);
    }
    section(content, "Functional Coupling Overview").append(radar);
    const list = element("div", "result-list");
    list.append(...modules.values());
    section(content, "Checklist by Domain").append(list);
    summary = section(content, "Assessment Summary & Sign-off");

    const scope = element("div", "result-list");
    for (const [key, heading] of [
      ["subsystems", "Subsystems"], ["environments", "Environments"], ["storage", "Storage"], ["configuration", "Configuration"],
    ]) {
      for (const impact of assessment.scope_summary?.[key] ?? []) {
        const row = element("article", "result-item");
        row.append(element("p", "result-title", text(heading) + " · " + impact.target), tag(impact.effect, impactEffects, locale));
        if (impact.reason) row.append(element("p", "text-block", impact.reason));
        related(row, "Related impacts", impact.impact_item_ids, impacts);
        linkEvidence(row, impact.evidence_ids);
        scope.append(row);
      }
    }
    if (scope.childElementCount) section(summary, "Scope summary", "h4").append(scope);
    for (const [heading, rows] of [["Open Questions", assessment.open_questions], ["Cross-team Dependencies", assessment.dependencies]]) {
      if (!rows?.length) continue;
      const group = section(summary, heading, "h4");
      for (const issue of rows) {
        const card = element("article", "result-item");
        card.append(element("p", "result-title", issue.question));
        card.append(tag(issue.status, { open: "Open", closed: "Closed" }, locale));
        field(card, "Contract", issue.contract);
        field(card, "Follow-up", [issue.follow_up_role, issue.owner].filter(Boolean).join(" · "));
        field(card, "Resolution", issue.resolution);
        const areas = (assessment.modules ?? []).filter(module => issue.module_ids?.includes(module.module_id));
        for (const area of areas) {
          card.append(reportButton(area.title, () => focusReportItem(modules.get(area.module_id)), "report-link"));
        }
        linkEvidence(card, issue.evidence_ids);
        group.append(card);
      }
    }
    const reviewers = element("div", "inline-tags");
    for (const [role, status] of Object.entries(assessment.sign_off ?? {})) {
      const badge = element("span", "tag", role + " · " + text(label({ pending_review: "Pending review" }, status)));
      reviewers.append(badge);
    }
    section(summary, "BA / Dev / QA Sign-off", "h4").append(reviewers);
  }

  const detailHeading = assessment ? "h4" : "h3";
  for (const [heading, items] of [["Impacts", impacts], ["Regression Scenarios", scenarios]]) {
    if (!items.size) continue;
    const list = element("div", "result-list");
    for (const { card } of items.values()) list.append(card);
    section(summary, heading, detailHeading).append(list);
  }
  if (!assessment && report.open_questions?.length) {
    section(summary, "Open Questions").append(reportList(report.open_questions, locale));
  }
  if (entries.size) {
    const list = element("div", "result-list");
    for (const { details } of entries.values()) list.append(details);
    section(summary, "Evidence", detailHeading).append(list);
  }
  if (report.coverage || sourceSnapshot) {
    const group = section(summary, "Investigation Coverage", detailHeading);
    if (typeof report.coverage === "string") group.append(element("p", "text-block", report.coverage));
    else if (report.coverage?.length) group.append(reportList(report.coverage, locale));
    if (sourceSnapshot) {
      const snapshot = element("details", "result-item evidence-item");
      snapshot.append(element("summary", "", text("Source Snapshot")), reportList(sourceSnapshot, locale));
      group.append(snapshot);
    }
  }
  return { content, entries };
}
