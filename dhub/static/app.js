"use strict";

const modes = { demo: "Demo · Synthetic data", project: "Project data" };
const form = document.getElementById("requirement-form");
const requirement = document.getElementById("requirement");
const submit = document.getElementById("submit");
const statusTag = document.getElementById("run-status");
const modeTag = document.getElementById("data-mode");
const runLabel = document.getElementById("run-id");
const runTiming = document.getElementById("run-timing");
const notice = document.getElementById("notice");
const reportBody = document.getElementById("report");
const reportTitle = document.getElementById("report-title");
const reportLanguage = document.getElementById("report-language");
const exportControl = document.getElementById("report-download");
const exportButton = document.getElementById("report-export");
const exportMenu = document.getElementById("report-export-menu");
const planHost = document.getElementById("plan");
const traceBody = document.getElementById("trace");
const traceCount = document.getElementById("trace-count");
const historyPanel = document.getElementById("history");
const historyList = document.getElementById("history-list");
const historyCount = document.getElementById("history-count");
const historyEmpty = document.getElementById("history-empty");
const terminal = new Set(["succeeded", "partial", "failed"]);
const runStates = new Set(["queued", "running", ...terminal]);
const retryDelays = [500, 1000, 2000];
let activeRun;
let historyRuns;
let submitting = false;
let currentNotice = {};

function markActiveHistory() {
  for (const button of historyList.querySelectorAll(".history-item")) {
    button.toggleAttribute("aria-current", button.dataset.runId === activeRun?.id);
  }
}

function renderHistory() {
  if (!historyRuns) {
    historyCount.textContent = historyRuns === null ? tr("Unavailable") : "";
    return;
  }
  historyCount.textContent = countText(historyRuns.length, "{count} run", "{count} runs");
  historyEmpty.hidden = historyRuns.length > 0;
  historyList.replaceChildren(...historyRuns.map(run => {
    const button = element("button", "history-item");
    button.type = "button";
    button.dataset.runId = run.run_id;
    button.title = run.requirement;
    const meta = [tr(label(modes, run.data_mode)), localDate(run.created_at), localeNames[run.locale]].filter(Boolean).join(" · ");
    button.append(tag(run.status), element("span", "history-requirement", run.requirement), element("span", "muted history-meta", meta));
    button.addEventListener("click", () => {
      if (activeRun?.id === run.run_id) return;
      requirement.value = "";
      openRun(run.run_id, run.status, run.locale);
    });
    const item = element("li");
    item.append(button);
    return item;
  }));
  markActiveHistory();
}

async function loadHistory() {
  try {
    const data = await dhubUI.json("/api/runs?limit=50");
    historyRuns = Array.isArray(data?.runs) ? data.runs : null;
    renderHistory();
  } catch {
    historyRuns = null;
    historyCount.textContent = tr("Unavailable");
  }
}

function renderNotice() {
  const { message, fault, retry, id } = currentNotice;
  notice.replaceChildren(element("span", "", tr(message || "")));
  if (retry) {
    const button = uiText(element("button", "button subtle"), "Retry loading this run");
    button.type = "button";
    button.addEventListener("click", retry);
    notice.append(button);
  }
  if (fault) notice.append(dhubUI.details(fault, id));
  notice.hidden = !message;
}

function setNotice(message = "", fault, { retry, id } = {}) {
  currentNotice = { message, fault, retry, id };
  renderNotice();
}

function updateSubmit() {
  const open = activeRun && !activeRun.unavailable && !terminal.has(activeRun.status);
  submit.disabled = submitting || Boolean(open && activeRun.submission === requirement.value && activeRun.locale === uiLocale);
}

function exportable(run) {
  return Boolean(run && run === activeRun && !run.unavailable && terminal.has(run.snapshot?.status) && run.snapshot.report);
}

function setExportMenu(open) {
  exportMenu.hidden = !open;
  exportButton.setAttribute("aria-expanded", String(open));
}

function updateExport() {
  exportButton.disabled = !exportable(activeRun);
  if (exportButton.disabled) setExportMenu(false);
}

function downloadReport(format) {
  setExportMenu(false);
  const run = activeRun;
  if (!exportable(run)) return;
  const { report, source_snapshot: sourceSnapshot, requirement: rawRequirement } = run.snapshot;
  try {
    if (format === "json") {
      saveReportFile(reportFileName(run.id, "json"), reportJSON(report), "application/json");
      return;
    }
    // The file uses the heading and report locale currently shown for this run.
    const html = reportHTML({
      title: reportTitle.textContent, titleLang: reportTitle.lang,
      language: reportLanguage.hidden ? "" : reportLanguage.textContent,
      tags: [statusTag, modeTag].filter(node => !node.hidden).map(node => ({ className: node.className, text: node.textContent })),
      runLabel: runLabel.textContent,
      report, sourceSnapshot, requirement: rawRequirement, locale: run.reportLocale,
    });
    saveReportFile(reportFileName(run.id, "html"), html, "text/html");
  } catch {
    setNotice("The report could not be downloaded.");
  }
}

function openRunEvidence(run, id) {
  const entry = run.evidenceEntries?.get(id);
  if (!entry) {
    run.trace.focusEvidence(id);
    return;
  }
  run.highlightedEvidence?.classList.remove("evidence-target");
  const { evidence, details } = entry;
  details.classList.add("evidence-target");
  run.highlightedEvidence = details;
  focusReportItem(details);
  run.trace.highlightSpan(evidence.tool_span_id);
}

function renderRun(run) {
  const { snapshot, status } = run;
  const report = snapshot?.report;
  const englishChecklist = usesEnglishChecklist(report);
  const incomplete = report?.report_status === "evidence_only" || report?.report_status === "failed";
  const explanationLocale = englishChecklist ? report.explanation_locale : run.locale;
  const shownStatus = status === "running" && run.finalizing ? "finalizing" : status;
  setTag(statusTag, shownStatus, tr(run.unavailable ? "Run unavailable" : label(statuses, shownStatus)));
  setTag(modeTag, snapshot?.data_mode, tr(label(modes, snapshot?.data_mode)));
  runLabel.textContent = tr("Run") + " " + run.id;
  if (runTiming) {
    runTiming.textContent = [
      Number.isFinite(run.queueWait) ? tr("Queue wait") + " · " + formatDuration(run.queueWait) : "",
      Number.isFinite(run.elapsed) ? tr("Execution time") + " · " + formatDuration(run.elapsed) : "",
    ].filter(Boolean).join(" — ");
  }
  reportTitle.lang = englishChecklist && !incomplete ? "en" : uiLocale;
  reportTitle.textContent = tr(incomplete ? "Investigation Result" : "Impact Report", reportTitle.lang);
  reportLanguage.hidden = !Object.hasOwn(localeNames, explanationLocale);
  reportLanguage.textContent = reportLanguage.hidden ? "" : tr("Report language") + " · " + localeNames[explanationLocale];

  if (!report) {
    const message = run.unavailable ? "Analysis run not found."
      : status === "queued" ? "Waiting in the task queue…"
        : !snapshot ? "Loading the analysis run."
          : terminal.has(status) ? "This run has no report."
            : run.finalizing ? "Finalizing the report…"
              : "Investigation is underway. The report will appear here when it is ready.";
    reportBody.lang = uiLocale;
    reportBody.replaceChildren(element("p", "muted empty-state", tr(message)));
    return;
  }

  const locale = incomplete ? uiLocale : englishChecklist ? "en" : (run.locale || uiLocale);
  run.reportLocale = locale;
  const noticeLocale = report.report_status || report.localization_status === "failed" ? uiLocale : null;
  const signature = JSON.stringify([locale, noticeLocale, report, snapshot.source_snapshot]);
  if (signature === run.reportSignature) return;
  const { content, entries } = createReportView(report, snapshot.source_snapshot, snapshot.requirement, locale, {
    openEvidence: id => openRunEvidence(run, id),
    viewTool: span => setNotice(run.trace.highlightSpan(span, true) ? "" : "The corresponding tool call is still loading."),
  });
  run.evidenceEntries = entries;
  run.highlightedEvidence = null;
  reportBody.lang = locale;
  reportBody.replaceChildren(content);
  run.reportSignature = signature;
}

function renderSafely(callback) {
  try {
    callback();
  } catch {
    throw new dhubUI.Fault("render", "REPORT_DISPLAY_FAILED");
  }
}

function acceptSnapshot(run, snapshot) {
  if (snapshot?.run_id !== run.id || !runStates.has(snapshot.status)
    || (snapshot.report && (typeof snapshot.report !== "object" || Array.isArray(snapshot.report)))) {
    throw new dhubUI.Fault("protocol", "INVALID_RUN_SNAPSHOT");
  }
  run.snapshot = snapshot;
  run.locale = snapshot.locale ?? run.locale;
  run.status = snapshot.status;
  run.submission ??= snapshot.requirement;
  run.queueWait ??= snapshot.queue_wait_ms;
  run.elapsed ??= snapshot.execution_ms;
  if (!requirement.value && typeof snapshot.requirement === "string") {
    requirement.value = snapshot.requirement;
  }
  updateSubmit();
  updateExport();
  renderSafely(() => renderRun(run));
  if (snapshot.report && !run.reportCollapsed) {
    try {
      run.plan.collapse?.();
      run.reportCollapsed = true;
    } catch {
      run.auxiliaryFault = new dhubUI.Fault("render", "PLAN_DISPLAY_FAILED");
    }
  }
}

function acceptRunEvent(run, event) {
  if (activeRun !== run) return false;
  if (event.run_id !== run.id) throw new dhubUI.Fault("protocol", "INVALID_RUN_ID");
  if (event.type === "heartbeat") return;
  if (event.type === "stream.error" && event.category === "storage" && event.error_code === "STORE_ERROR") {
    throw new dhubUI.Fault("storage", "STORE_ERROR", { status: 503, transient: true });
  }
  if (!Number.isSafeInteger(event.seq) || event.seq < 1) throw new dhubUI.Fault("protocol", "INVALID_EVENT_SEQUENCE");
  if (event.seq <= run.cursor) return;
  if (event.seq !== run.cursor + 1) throw new dhubUI.Fault("protocol", "EVENT_SEQUENCE_GAP");
  if (event.type === "plan.updated") dhubUI.validatePlan(event.plan);
  if (traceTypes.has(event.type)) dhubUI.validateTrace(event);
  if (event.type === "run.finished" && !terminal.has(event.status)) {
    throw new dhubUI.Fault("protocol", "INVALID_RUN_TERMINAL");
  }
  renderSafely(() => {
    if (event.type === "plan.updated") run.plan.update(event.plan);
    if (Number.isFinite(event.queue_wait_ms)) run.queueWait ??= event.queue_wait_ms;
    if (event.type === "run.started" && !terminal.has(run.status)) run.status = "running";
    if (event.type === "run.finalizing") run.finalizing = true;
      if (event.type === "run.finished") {
      run.status = event.status;
      if (run.snapshot?.started_at) run.elapsed = event.elapsed_ms;
    }
    if (["run.started", "run.finalizing", "run.finished"].includes(event.type)) renderRun(run);
    if (traceTypes.has(event.type)) run.trace.render(event);
  });
  run.cursor = event.seq;
  if (event.type !== "run.finished") return;
  run.finished = true;
  run.errorCode = event.error_code;
  updateSubmit();
  return false;
}

function retryRun(run) {
  if (activeRun !== run || run.following) return;
  clearTimeout(run.timer);
  run.retries = 0;
  run.auxiliaryFault = null;
  void followRun(run);
}

async function followRun(run) {
  if (run.following) return;
  run.following = true;
  const options = { signal: run.controller.signal };
  const actions = { id: run.id, retry: () => retryRun(run) };
  try {
    if (!run.viewsReady) renderSafely(() => {
      run.trace = createTraceView(traceBody, traceCount, run.traceEmpty);
      run.plan = createPlanView(planHost, id => openRunEvidence(run, id));
      run.trace.localize();
      run.viewsReady = true;
      renderRun(run);
    });
    let snapshot = await dhubUI.json(run.path, options);
    if (activeRun !== run) return;
    run.unavailable = false;
    acceptSnapshot(run, snapshot);
    setNotice();
    if (!run.finished) {
      const response = await dhubUI.request(run.path + "/stream?after_seq=" + run.cursor, options);
      await dhubUI.stream(response, event => acceptRunEvent(run, event), options.signal);
      if (activeRun !== run) return;
      // Legacy terminal snapshots can have no trace. A stream that started replaying must reach its terminator.
      if (!run.finished && (!terminal.has(snapshot.status) || run.cursor > 0)) {
        throw new dhubUI.Fault("protocol", "STREAM_EOF", { transient: true });
      }
    }
    if (!terminal.has(snapshot.status)) {
      snapshot = await dhubUI.json(run.path, options);
      if (activeRun !== run) return;
      acceptSnapshot(run, snapshot);
    }
    if (snapshot.error) {
      const code = dhubUI.safeCode(run.errorCode, "ANALYSIS_FAILED");
      const category = code === "QUEUE_TIMEOUT" ? "queue" : code === "STORE_ERROR" ? "storage" : "agent";
      const message = {
        QUEUE_TIMEOUT: "The task expired before it started.",
        ANALYSIS_TIMEOUT: "The analysis reached its time limit.",
        STORE_ERROR: "Analysis storage is temporarily unavailable.",
      }[code] || "The analysis did not produce a complete report. See the investigation trace.";
      setNotice(message, { category, code, detail: asText(snapshot.error).slice(0, 440) }, { id: run.id });
    } else if (run.auxiliaryFault) {
      setNotice("Some report content could not be displayed.", run.auxiliaryFault, actions);
    }
    if (!run.trace.spans.size) uiText(run.traceEmpty, "This run has no investigation steps.");
    run.retries = 0;
    void loadHistory();
  } catch (error) {
    if (activeRun !== run || options.signal.aborted) return;
    const fault = error instanceof dhubUI.Fault ? error : new dhubUI.Fault("render", "REPORT_DISPLAY_FAILED");
    if (fault.status === 404) {
      run.unavailable = true;
      updateSubmit();
      updateExport();
      setTag(statusTag, "", tr("Run unavailable"));
      setNotice("Analysis run not found.", fault, actions);
      return;
    }
    if (fault.transient && run.retries < retryDelays.length) {
      setNotice("The run connection was interrupted. Reconnecting…", fault, actions);
      run.timer = setTimeout(() => followRun(run), retryDelays[run.retries++]);
      return;
    }
    const message = fault.category === "render" ? "Some report content could not be displayed."
      : fault.category === "storage" ? "Analysis storage is temporarily unavailable."
        : "Run replay stopped. You can retry loading the same run.";
    setNotice(message, fault, actions);
  } finally {
    run.following = false;
  }
}

function openRun(id, status = "queued", locale, submission) {
  if (activeRun) {
    clearTimeout(activeRun.timer);
    activeRun.controller.abort();
  }
  const url = new URL(window.location.href);
  url.searchParams.set("run", id);
  window.history.replaceState(null, "", url);
  const traceEmpty = uiText(element("p", "muted empty-state"), "Waiting for investigation steps.");
  const run = {
    id, status, locale, submission,
    path: "/api/runs/" + encodeURIComponent(id),
    cursor: 0,
    finished: false, retries: 0,
    controller: new AbortController(),
    traceEmpty,
  };
  activeRun = run;
  setNotice();
  planHost.replaceChildren();
  traceBody.replaceChildren(traceEmpty);
  updateSubmit();
  updateExport();
  markActiveHistory();
  void followRun(run);
}

function fillOnlineExample() {
  requirement.value = uiLocale === "zh-CN"
    ? `需求：跨渠道客户级频控

业务方希望新增一个可配置的客户级频控规则，覆盖多个出站营销渠道。

无论通过 SMS、Email 还是 Push Notification 发送，同一客户在任意滚动七天内最多收到三次出站营销信息。

现有各渠道独立的频控规则继续生效。必要的服务通知和 Inbound 交互不受新增规则限制。

业务人员应能够自行配置和维护该规则，后续调整阈值时无需重新部署应用代码。`
    : `Requirement: Cross-channel Customer Frequency Limit

The business would like to introduce a configurable customer-level frequency limit across outbound communication channels.

A customer should receive no more than three outbound marketing communications in any rolling seven-day period, regardless of whether the communications are delivered through SMS, Email or Push Notification.

Existing channel-specific frequency limits should remain effective.

Mandatory service notifications and inbound interactions should be excluded from the new cross-channel limit.

Business users should be able to configure and maintain this limit without requiring an application code deployment for subsequent threshold changes.`;
  requirement.focus();
  updateSubmit();
}

function fillOfflineExample() {
  requirement.value = uiLocale === "zh-CN"
    ? "即使启用了 Allow mandate campaign override，出站 Mandatory Campaign 也必须遵守频控上限。"
    : "Mandatory outbound campaigns should no longer bypass the frequency cap, even when Allow mandate campaign override is enabled.";
  requirement.focus();
  updateSubmit();
}

async function submitAnalysis(event) {
  event.preventDefault();
  if (submit.disabled || submitting) return;
  const text = requirement.value;
  if (!text.trim()) {
    setNotice("Enter a change request.");
    requirement.focus();
    return;
  }
  const locale = uiLocale;
  submitting = true;
  updateSubmit();
  setNotice("Submitting the analysis request…");
  let created;
  try {
    created = await dhubUI.json("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ requirement: text, locale }),
    });
    if (typeof created?.run_id !== "string" || !created.run_id || !runStates.has(created.status)) {
      throw new dhubUI.Fault("protocol", "INVALID_RUN_CREATED");
    }
  } catch (error) {
    const fault = error instanceof dhubUI.Fault ? error : new dhubUI.Fault("render", "REPORT_CLIENT_ERROR");
    const messages = {
      REPORT_BUDGET_INVALID: "The report time settings reject this request.",
      VALIDATION_ERROR: "The server rejected the analysis parameters.",
      QUEUE_FULL: "The task queue is full.",
      SERVICE_STOPPING: "The service is shutting down.",
      STORE_ERROR: "Analysis storage is temporarily unavailable.",
      ASSET_BUILD_MISMATCH: "Refresh before submitting another analysis.",
    };
    setNotice(messages[fault.code] || "Submission could not be confirmed. Check Report History before trying again.", fault);
    if (fault.transient || fault.category === "protocol") void loadHistory();
    return;
  } finally {
    submitting = false;
    updateSubmit();
  }
  openRun(created.run_id, created.status, locale, text);
  void loadHistory();
}

function initializeReport() {
  if (![form, requirement, submit, statusTag, modeTag, runLabel, notice, reportBody, reportTitle, reportLanguage,
    exportControl, exportButton, exportMenu, planHost, traceBody, traceCount, historyPanel, historyList, historyCount,
    historyEmpty].every(Boolean)
    || typeof tr !== "function" || typeof createPlanView !== "function" || typeof createTraceView !== "function"
    || typeof createReportView !== "function" || typeof reportHTML !== "function" || typeof dhubUI === "undefined") return;

  // Core submission is bound independently of the optional example buttons.
  form.addEventListener("submit", submitAnalysis);
  requirement.addEventListener("input", updateSubmit);
  document.getElementById("fill-example")?.addEventListener("click", fillOnlineExample);
  document.getElementById("fill-offline-example")?.addEventListener("click", fillOfflineExample);
  historyPanel.addEventListener("toggle", () => {
    if (historyPanel.open) void loadHistory();
  });
  exportButton.addEventListener("click", () => setExportMenu(exportMenu.hidden));
  for (const option of exportMenu.querySelectorAll("[data-format]")) {
    option.addEventListener("click", () => downloadReport(option.dataset.format));
  }
  document.addEventListener("click", event => {
    if (!exportControl.contains(event.target)) setExportMenu(false);
  });
  exportControl.addEventListener("keydown", event => {
    if (event.key !== "Escape" || exportMenu.hidden) return;
    setExportMenu(false);
    exportButton.focus();
  });
  document.addEventListener("dhub:language", () => {
    renderHistory();
    renderNotice();
    updateSubmit();
    const run = activeRun;
    try {
      if (run) {
        renderSafely(() => {
          renderRun(run);
          run.trace?.localize();
          run.plan?.localize();
        });
      } else {
        traceCount.textContent = countText(0, "{count} tool call", "{count} tool calls");
      }
    } catch (fault) {
      setNotice("Some report content could not be displayed.", fault, { id: run.id, retry: () => retryRun(run) });
    }
  });
  dhubUI.ready();
  updateSubmit();
  traceCount.textContent = countText(0, "{count} tool call", "{count} tool calls");
  const requestedRun = new URLSearchParams(window.location.search).get("run");
  if (requestedRun) openRun(requestedRun);
  void dhubUI.verifyBuild();
  void loadHistory();
}

try {
  initializeReport();
} catch {
  // The HTML provides a visible fallback if a required resource is missing.
}
if (!document.documentElement.dataset.dhubReady) {
  if (submit) submit.disabled = true;
  form?.addEventListener("submit", event => event.preventDefault());
  const banner = document.getElementById("app-init") || notice;
  if (banner) {
    if (banner.id !== "app-init") banner.textContent = "Analysis could not initialize. Refresh this page. 分析页未能初始化，请刷新页面。";
    banner.hidden = false;
  }
}
