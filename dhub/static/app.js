"use strict";

const modes = { demo: "Demo · Synthetic data", project: "Project data" };
const form = document.getElementById("requirement-form");
const requirement = document.getElementById("requirement");
const submit = document.getElementById("submit");
const statusTag = document.getElementById("run-status");
const modeTag = document.getElementById("data-mode");
const runLabel = document.getElementById("run-id");
const notice = document.getElementById("notice");
const reportBody = document.getElementById("report");
const reportTitle = document.getElementById("report-title");
const reportLanguage = document.getElementById("report-language");
const planHost = document.getElementById("plan");
const traceBody = document.getElementById("trace");
const traceCount = document.getElementById("trace-count");
const historyPanel = document.getElementById("history");
const historyList = document.getElementById("history-list");
const historyCount = document.getElementById("history-count");
const historyEmpty = document.getElementById("history-empty");
const terminal = new Set(["succeeded", "partial", "failed"]);
let activeRun;
let historyRuns;
let noticeKey = "";
let noticeDetail = "";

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
    const { runs } = await fetchJson("/api/runs?limit=50");
    historyRuns = runs;
  } catch {
    historyRuns = null;
  }
  renderHistory();
}

function renderNotice() {
  notice.replaceChildren(element("span", "", tr(noticeKey)));
  if (noticeDetail) notice.append(technicalDetails(noticeDetail));
  notice.hidden = !noticeKey;
}

function setNotice(message = "", detail = "") {
  noticeKey = message;
  noticeDetail = detail;
  renderNotice();
}

function errorMessage(error) {
  if (error && typeof error === "object") {
    return asText(error.message || error.error_summary || error.summary || error.detail || error);
  }
  return asText(error);
}

async function fetchJson(path, options) {
  const response = await fetch(path, { cache: "no-store", ...options });
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload) {
    const detail = errorMessage(payload?.detail ?? payload?.error);
    const error = new Error(detail || `Request failed (HTTP ${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return payload;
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
  setTag(statusTag, status, tr(run.unavailable ? "Run unavailable" : label(statuses, status)));
  setTag(modeTag, snapshot?.data_mode, tr(label(modes, snapshot?.data_mode)));
  runLabel.textContent = tr("Run") + " " + run.id;
  reportTitle.lang = englishChecklist && !incomplete ? "en" : uiLocale;
  reportTitle.textContent = tr(incomplete ? "Investigation Result" : "Impact Report", reportTitle.lang);
  reportLanguage.hidden = !Object.hasOwn(localeNames, explanationLocale);
  reportLanguage.textContent = reportLanguage.hidden ? "" : tr("Report language") + " · " + localeNames[explanationLocale];

  if (!report) {
    const message = run.unavailable ? "Analysis run not found."
      : !snapshot ? "Loading the analysis run."
        : terminal.has(status) ? "This run has no report."
          : "Investigation is underway. The report will appear here when it is ready.";
    reportBody.lang = uiLocale;
    reportBody.replaceChildren(element("p", "muted empty-state", tr(message)));
    return;
  }

  const locale = englishChecklist ? "en" : (run.locale || uiLocale);
  const noticeLocale = report.report_status || report.localization_status === "failed" ? uiLocale : null;
  const signature = JSON.stringify([locale, noticeLocale, report, snapshot.source_snapshot]);
  if (signature === run.reportSignature) return;
  run.reportSignature = signature;
  const { content, entries } = createReportView(report, snapshot.source_snapshot, snapshot.requirement, locale, {
    openEvidence: id => openRunEvidence(run, id),
    viewTool: span => setNotice(run.trace.highlightSpan(span, true) ? "" : "The corresponding tool call is still loading."),
  });
  run.evidenceEntries = entries;
  run.highlightedEvidence = null;
  reportBody.lang = locale;
  reportBody.replaceChildren(content);
}

function renderSnapshot(run, snapshot) {
  if (snapshot.report && !run.snapshot?.report) run.plan.collapse();
  run.snapshot = snapshot;
  run.locale = snapshot.locale;
  run.status = snapshot.status || "running";
  if (!requirement.value && typeof snapshot.requirement === "string") {
    requirement.value = snapshot.requirement;
  }
  renderRun(run);
}

async function followRun(run) {
  const options = { signal: run.controller.signal, cache: "no-store" };
  try {
    let snapshot = await fetchJson(run.path, options);
    if (activeRun !== run) return;
    renderSnapshot(run, snapshot);
    setNotice();
    if (!run.finished) {
      const response = await fetch(run.path + "/stream?after_seq=" + run.cursor, options);
      if (!response.ok) throw new Error("Unable to open the investigation stream.");
      await readEventStream(response, event => {
        if (activeRun !== run) return false;
        if (event.seq <= run.cursor) return;
        if (event.type === "plan.updated") run.plan.update(event.plan);
        if (event.type === "run.started" && !terminal.has(snapshot.status)) {
          run.status = "running";
          renderRun(run);
        }
        run.trace.render(event);
        run.cursor = event.seq;
        if (event.type === "run.finished") {
          run.finished = true;
          run.errorCode = event.error_code;
          return false;
        }
      });
    }
    if (activeRun !== run) return;
    if (!run.finished && !terminal.has(snapshot.status)) throw new Error("The investigation stream disconnected.");
    if (!terminal.has(snapshot.status)) snapshot = await fetchJson(run.path, options);
    if (activeRun !== run) return;
    renderSnapshot(run, snapshot);
    if (snapshot.error) {
      setNotice(
        run.errorCode === "ANALYSIS_TIMEOUT"
          ? "The analysis reached its time limit."
          : "The analysis did not produce a complete report. See the investigation trace.",
        errorMessage(snapshot.error),
      );
    }
    if (!run.trace.spans.size) uiText(run.traceEmpty, "This run has no investigation steps.");
    void loadHistory();
  } catch (error) {
    if (activeRun !== run || error.name === "AbortError") return;
    if (error.status === 404) {
      run.unavailable = true;
      run.status = "failed";
      renderRun(run);
      setNotice("Analysis run not found.");
      return;
    }
    setNotice("Unable to load the run. Retrying.", error.message);
    run.timer = setTimeout(() => followRun(run), 2000);
  }
}

function openRun(id, status = "queued", locale) {
  if (activeRun) {
    clearTimeout(activeRun.timer);
    activeRun.controller.abort();
  }
  const url = new URL(window.location.href);
  url.searchParams.set("run", id);
  window.history.replaceState(null, "", url);
  const traceEmpty = uiText(element("p", "muted empty-state"), "Waiting for investigation steps.");
  const run = {
    id, status, locale,
    path: "/api/runs/" + encodeURIComponent(id),
    cursor: 0,
    finished: false,
    controller: new AbortController(),
    traceEmpty,
    trace: createTraceView(traceBody, traceCount, traceEmpty),
  };
  run.plan = createPlanView(planHost, id => openRunEvidence(run, id));
  activeRun = run;
  setNotice();
  planHost.replaceChildren();
  traceBody.replaceChildren(traceEmpty);
  run.trace.localize();
  renderRun(run);
  markActiveHistory();
  void followRun(run);
}

document.getElementById("fill-example").addEventListener("click", () => {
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
});

document.getElementById("fill-offline-example").addEventListener("click", () => {
  requirement.value = uiLocale === "zh-CN"
    ? "即使启用了 Allow mandate campaign override，出站 Mandatory Campaign 也必须遵守频控上限。"
    : "Mandatory outbound campaigns should no longer bypass the frequency cap, even when Allow mandate campaign override is enabled.";
  requirement.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = requirement.value;
  if (!text.trim()) {
    setNotice("Enter a change request.");
    requirement.focus();
    return;
  }
  const locale = uiLocale;
  submit.disabled = true;
  setNotice();
  try {
    const created = await fetchJson("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ requirement: text, locale }),
    });
    if (!created.run_id) throw new Error("The server did not return a run ID.");
    openRun(created.run_id, created.status, locale);
    void loadHistory();
  } catch (error) {
    setNotice("Unable to start analysis.", error.message);
  } finally {
    submit.disabled = false;
  }
});

historyPanel.addEventListener("toggle", () => {
  if (historyPanel.open) void loadHistory();
});

document.addEventListener("dhub:language", () => {
  renderHistory();
  renderNotice();
  if (activeRun) {
    renderRun(activeRun);
    activeRun.trace.localize();
    activeRun.plan.localize();
  } else {
    traceCount.textContent = countText(0, "{count} tool call", "{count} tool calls");
  }
});

traceCount.textContent = countText(0, "{count} tool call", "{count} tool calls");
const requestedRun = new URLSearchParams(window.location.search).get("run");
if (requestedRun) openRun(requestedRun);
void loadHistory();
