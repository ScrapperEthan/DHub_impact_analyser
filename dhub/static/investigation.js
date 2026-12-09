"use strict";

const roles = { main: "Main Agent", domain: "Domain Investigator", code: "Code Investigator" };
const statuses = {
  queued: "Queued",
  running: "Running",
  finalizing: "Finalizing",
  succeeded: "Completed",
  partial: "Partial",
  failed: "Failed",
  timeout: "Timed out",
  supported: "Supported",
  partially_supported: "Partially supported",
  change_required: "Change required",
  confirmed: "Evidence-backed",
  potential: "Potential",
  unknown: "Unverified",
};
const taskStatuses = {
  pending: "Pending",
  in_progress: "In progress",
  completed: "Completed",
  blocked: "Blocked",
  skipped: "Skipped",
};
const traceTypes = new Set(["agent.started", "agent.finished", "tool.started", "tool.finished", "llm.finished", "phase.issue"]);
const tracePhases = {
  preparation: "Prepare sources", normalization: "Normalize requirement", investigation: "Investigation",
  report: "Finalize English report", localization: "Write Chinese report",
};

function element(tag, className = "", text = "") {
  const item = document.createElement(tag);
  item.className = className;
  item.textContent = text;
  return item;
}

function label(labels, value) {
  return Object.hasOwn(labels, value) ? labels[value] : (value ?? "");
}

function setTag(item, value, text) {
  item.className = "tag";
  if (typeof value === "string" && /^[a-z_]+$/.test(value)) {
    item.classList.add("tag-" + value);
  }
  item.textContent = text;
  item.hidden = !text;
}

function tag(value, labels = statuses, locale = uiLocale) {
  const item = element("span");
  setTag(item, value, tr(label(labels, value), locale));
  return item;
}

function asText(value) {
  if (value === null || value === undefined) return "";
  return typeof value === "object" ? JSON.stringify(value, null, 2) : String(value);
}

function formatLocator(evidence, locale = uiLocale) {
  if (evidence.source_type === "code") {
    const lines = evidence.start_line
      ? " L" + evidence.start_line + (evidence.end_line > evidence.start_line ? "–" + evidence.end_line : "")
      : "";
    return [
      evidence.repo_id,
      (evidence.path || "") + lines,
      evidence.commit_sha ? tr("Commit", locale) + " " + evidence.commit_sha : "",
      evidence.symbol,
    ].filter(Boolean).join(" · ");
  }
  return [
    evidence.title || evidence.page_id,
    evidence.section,
    evidence.version ? tr("Version", locale) + " " + evidence.version : "",
    evidence.feature_drop,
    evidence.title && evidence.page_id ? tr("Page", locale) + " " + evidence.page_id : "",
  ].filter(Boolean).join(" · ");
}

function evidenceLinks(parent, ids, openEvidence, locale = uiLocale) {
  if (!ids?.length) return;
  const group = element("div", "evidence-links");
  for (const id of ids) {
    const button = element("button", "button subtle evidence-link", tr("Evidence", locale) + " " + id);
    button.type = "button";
    button.dataset.evidenceId = id;
    button.addEventListener("click", () => openEvidence(id));
    group.append(button);
  }
  parent.append(group);
}

function technicalDetails(detail) {
  const panel = element("details", "technical-details");
  panel.append(uiText(element("summary"), "Technical details"), element("pre", "", detail));
  return panel;
}

function createPlanView(host, openEvidence) {
  const panel = element("details", "investigation-plan");
  panel.open = true;
  const summary = element("summary");
  const progress = element("span", "muted plan-progress");
  progress.setAttribute("aria-live", "polite");
  summary.append(uiText(element("span", "plan-title"), "Investigation Plan"), progress);
  const body = element("div", "plan-body");
  const navigation = element("div", "plan-navigation");
  const previous = uiText(element("button", "button subtle"), "Previous Version");
  const next = uiText(element("button", "button subtle"), "Next Version");
  previous.type = next.type = "button";
  navigation.append(previous, next);
  panel.append(summary, body, navigation);

  const versions = [];
  let selected = 0;

  function render() {
    const plan = versions[selected];
    if (!plan) return;
    const completed = plan.tasks.filter(task => task.status === "completed").length;
    const latest = versions.at(-1).version;
    const version = plan.version === latest ? "v" + latest : `v${plan.version} / v${latest}`;
    progress.textContent = version + " · " + tr("{done}/{total} complete", uiLocale, {
      done: completed, total: plan.tasks.length,
    });
    const children = [element("p", "plan-goal", plan.goal), element("p", "muted plan-reason", plan.reason)];
    const scope = Object.entries(plan.scope || {}).map(([key, value]) => `${key} · ${value}`);
    if (scope.length) children.push(element("p", "muted plan-context", scope.join(" / ")));
    if (plan.candidate_steps?.length) {
      children.push(element("p", "muted plan-context", tr("Candidate steps") + " · " + plan.candidate_steps.join(" / ")));
    }
    const tasks = element("ul", "plan-tasks");
    for (const task of plan.tasks) {
      const row = element("li", "plan-task");
      const description = element("div");
      description.append(
        element("p", "plan-question", task.question),
        element("p", "muted plan-context", `${task.id} · ${tr(label(roles, task.agent))}`),
      );
      if (task.note) description.append(element("p", "plan-note", task.note));
      evidenceLinks(description, task.evidence_ids, openEvidence);
      row.append(description, tag(task.status, taskStatuses));
      tasks.append(row);
    }
    body.replaceChildren(...children, tasks);
    navigation.hidden = versions.length < 2;
    previous.disabled = selected === 0;
    next.disabled = selected === versions.length - 1;
  }

  previous.addEventListener("click", () => { selected -= 1; render(); });
  next.addEventListener("click", () => { selected += 1; render(); });

  return {
    localize: render,
    collapse() {
      if (!panel.matches(":focus-within")) panel.open = false;
    },
    update(plan) {
      if (!plan || plan.version <= (versions.at(-1)?.version || 0)) return;
      const following = !versions.length || selected === versions.length - 1;
      const previousSelection = selected;
      versions.push(plan);
      if (following) selected = versions.length - 1;
      try {
        render();
        if (!panel.parentElement) host.append(panel);
      } catch (error) {
        versions.pop();
        selected = previousSelection;
        throw error;
      }
    },
  };
}

function formatTime(value) {
  if (!value) return "";
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? "" : time.toLocaleTimeString(uiLocale === "en" ? [] : uiLocale, { hour12: false });
}

function formatDuration(value) {
  if (!Number.isFinite(value)) return "";
  return value < 1000 ? value + " ms" : (value / 1000).toFixed(2) + " s";
}

function addTraceDetail(parent, title, value) {
  if (value === null || value === undefined || value === "") return;
  if (typeof value === "object" && !Object.keys(value).length) return;
  const block = element("div");
  block.append(element("strong", "", title), element("pre", "", asText(value)));
  parent.append(block);
}

function showModelDetails(parent, event) {
  const input = event.input_summary ?? {};
  const output = event.output_summary ?? {};
  const usage = output.usage ?? {};
  const fields = [
    ["Phase", tr(tracePhases[event.phase] ?? event.phase ?? "")], ["Provider", input.provider], ["Model", input.model],
    ["Output token limit", input.output_token_limit], ["Input tokens", usage.input], ["Output tokens", usage.output],
    ["Total tokens", usage.total], ["Reasoning tokens", usage.reasoning],
    ["Gateway end reason", output.incomplete_reason || output.finish_reason],
    ["Time remaining in phase", formatDuration(output.remaining_phase_ms)],
    ["Time remaining in run", formatDuration(output.remaining_total_ms)],
  ];
  if (output.http_status) fields.push(["HTTP status", output.http_status]);
  if (output.gateway_code) fields.push(["Gateway error code", output.gateway_code]);
  if (output.gateway_parameter) fields.push(["Gateway parameter", output.gateway_parameter]);
  const details = element("dl", "trace-model-details");
  for (const [name, value] of fields) {
    details.append(element("dt", "muted", tr(name)), element("dd", "", value === 0 || value ? String(value) : tr("Unavailable")));
  }
  parent.append(details);
}

function createTraceView(list, count, placeholder) {
  const spans = new Map();
  const spanByRow = new WeakMap();
  const childrenByParent = new Map();
  const evidenceSpans = new Map();
  const root = { list };
  let highlightedSpan;
  let toolCount = 0;

  function createRow(event) {
    const row = element("details", "trace-row");
    const summary = element("summary");
    const body = element("div", "trace-detail");
    const children = element("div", "trace-children");
    row.append(summary, body, children);
    const span = { row, summary, body, branch: { list: children }, kind: event.type.split(".")[0] };
    row.dataset.spanId = event.span_id;
    row.dataset.kind = span.kind;
    summary.addEventListener("click", () => { span.userControlled = true; });
    spanByRow.set(row, span);
    return span;
  }

  function updateModelGroup(branch) {
    const group = branch?.models;
    if (!group) return;
    const total = group.list.childElementCount;
    group.panel.hidden = !total;
    group.title.textContent = countText(total, "{count} model call", "{count} model calls");
    const failed = [...group.list.children].filter(row => ["failed", "timeout"].includes(row.dataset.status)).length;
    setTag(group.status, "failed", failed ? tr("{count} failed", uiLocale, { count: failed }) : "");
  }

  function modelList(branch) {
    if (!branch.models) {
      const panel = element("details", "trace-model-group");
      const summary = element("summary");
      const title = element("span");
      const status = element("span");
      const items = element("div", "trace-children");
      summary.append(title, status);
      panel.append(summary, items);
      branch.list.append(panel);
      branch.models = { panel, title, status, list: items };
    }
    return branch.models.list;
  }

  function place(span) {
    const parent = spans.get(span.parentId);
    const branch = parent && !span.row.contains(parent.row) ? parent.branch : root;
    const holder = span.kind === "llm" ? modelList(branch) : branch.list;
    if (span.row.parentElement !== holder) {
      const focus = span.row.contains(document.activeElement) ? document.activeElement : null;
      holder.insertBefore(span.row, span.kind === "llm" ? null : branch.models?.panel ?? null);
      updateModelGroup(span.container);
      span.container = branch;
      focus?.focus({ preventScroll: true });
    }
    updateModelGroup(branch);
  }

  function draw(span) {
    const current = span.finished || span.started;
    const agentId = current.agent_id || span.started?.agent_id;
    const agentName = tr(label(roles, agentId));
    if (Object.hasOwn(roles, agentId)) span.row.classList.add("role-" + agentId);
    const operation = current.input_summary?.operation || current.output_summary?.operation;
    const names = {
      tool: current.tool_name || span.started?.tool_name || "Tool call",
      llm: operation || "Model call",
      phase: operation || "Stage diagnostic",
      agent: current.stage || span.started?.stage || tracePhases[current.phase] || "Agent task",
    };
    const status = current.status || "running";
    span.row.dataset.status = status;
    const detail = element("span", "trace-line");
    if (agentName) detail.append(element("span", "trace-role", agentName));
    detail.append(element("span", "trace-name", tr(names[span.kind])), tag(status));
    if (current.output_summary?.cache_hit) detail.append(element("span", "muted", tr("Reused read")));
    if (current.error_code) detail.append(element("span", "trace-error", current.error_code));
    const timing = [
      formatTime(span.started?.at || current.at),
      formatDuration(current.elapsed_ms),
    ].filter(Boolean).join(" · ");
    if (timing) detail.append(element("span", "trace-duration", timing));
    span.summary.replaceChildren(detail);

    span.body.replaceChildren();
    if (span.kind === "llm") showModelDetails(span.body, current);
    else {
      addTraceDetail(span.body, tr("Input summary"), span.started?.input_summary ?? current.input_summary);
      addTraceDetail(span.body, tr("Result summary"), current.output_summary);
    }
    if (current.error_summary) span.body.append(element("p", "error-text text-block", current.error_summary));
    if (!span.body.childElementCount && span.kind === "tool") {
      span.body.append(element("p", "muted", tr(status === "running"
        ? "Waiting for the tool result." : "No details available.")));
    }
  }

  function setDefaultBranchState(row) {
    const span = spanByRow.get(row);
    if (!span || span.userControlled || (row.open && row.matches(":focus-within"))) return;
    const status = row.dataset.status;
    const active = ["running", "partial", "failed", "timeout"].includes(status);
    const stage = (span.finished || span.started).stage || span.started?.stage;
    const structural = span.parentId === "run" || span.parentId === "chat" || stage === "Investigate change request";
    const branchHasActivity = span.branch.list.querySelector(
      '.trace-row:is([data-status="running"], [data-status="failed"], [data-status="timeout"], [data-status="partial"])',
    );
    const activeToolBranch = span.kind === "tool" && active && span.branch.list.childElementCount > 0;
    row.open = Boolean((span.kind === "agent" && (active || structural)) || activeToolBranch || branchHasActivity);
  }

  function render(event) {
    if (!traceTypes.has(event.type) || !event.span_id) return;
    const isNew = !spans.has(event.span_id);
    const span = isNew ? createRow(event) : spans.get(event.span_id);
    if (event.type.endsWith(".started")) span.started = event;
    else {
      span.finished = event;
      for (const id of event.output_summary?.evidence_ids ?? []) {
        const origin = event.output_summary.original_tool_span_id || event.span_id;
        if (!evidenceSpans.has(id) || origin === event.span_id) evidenceSpans.set(id, origin);
      }
    }
    const previousParent = span.parentId;
    span.parentId = span.finished?.parent_span_id || span.started?.parent_span_id;
    if (span.parentId && (isNew || previousParent !== span.parentId)) {
      if (!childrenByParent.has(span.parentId)) childrenByParent.set(span.parentId, new Set());
      childrenByParent.get(span.parentId).add(span);
      childrenByParent.get(previousParent)?.delete(span);
    }
    spans.set(event.span_id, span);
    draw(span);
    place(span);
    if (isNew) {
      for (const child of childrenByParent.get(event.span_id) ?? []) place(child);
      if (placeholder) placeholder.hidden = true;
      if (span.kind === "tool") {
        toolCount += 1;
        count.textContent = countText(toolCount, "{count} tool call", "{count} tool calls");
      }
    }
    for (let row = span.row; row && list.contains(row); row = row.parentElement?.closest("details")) setDefaultBranchState(row);
    if (previousParent !== span.parentId) {
      const prior = spans.get(previousParent);
      if (prior) setDefaultBranchState(prior.row);
    }
  }

  function highlightSpan(spanId, moveFocus = false) {
    const row = spans.get(spanId)?.row;
    if (!row) return false;
    highlightedSpan?.classList.remove("trace-highlight");
    row.classList.add("trace-highlight");
    for (let ancestor = row; ancestor; ancestor = ancestor.parentElement?.closest("details")) {
      ancestor.open = true;
      const span = spanByRow.get(ancestor);
      if (span) span.userControlled = true;
    }
    highlightedSpan = row;
    if (moveFocus) {
      row.scrollIntoView({ block: "center" });
      row.querySelector("summary").focus({ preventScroll: true });
    }
    return true;
  }

  return {
    spans, render, highlightSpan,
    localize() {
      count.textContent = countText(toolCount, "{count} tool call", "{count} tool calls");
      updateModelGroup(root);
      for (const span of spans.values()) {
        draw(span);
        updateModelGroup(span.branch);
      }
    },
    focusEvidence: id => highlightSpan(evidenceSpans.get(id), true),
  };
}
