import { renderChatReply } from "./chat-render/markdown.js";
import { ChatHistory, LIVE_STATES, chars, modelHistory, newSession, trimChat, uuid } from "./chat-history.js";

const form = document.querySelector("#chat-form");
const input = document.querySelector("#chat-input");
const send = document.querySelector("#chat-send");
const reset = document.querySelector("#new-chat");
const scrollArea = document.querySelector("#chat-scroll");
const transcript = document.querySelector("#chat-history");
const empty = document.querySelector("#chat-empty");
const feedback = document.querySelector("#chat-status");
const sessionList = document.querySelector("#session-list");
const sessionEmpty = document.querySelector("#session-empty");
const storageNotice = document.querySelector("#chat-storage");
const views = new Map();
let historyStore;
let sessions;
let active;
let pending;
let limits;

function renderSessions() {
  sessionEmpty.hidden = sessions.length > 0;
  const ordered = [...sessions].sort((left, right) => String(right.updated_at).localeCompare(left.updated_at));
  sessionList.replaceChildren(...ordered.map(session => {
    const button = element("button", "session-item");
    button.type = "button";
    button.title = session.title;
    button.toggleAttribute("aria-current", session === active);
    const turns = countText(session.turns.length, "{count} message", "{count} messages");
    button.append(
      element("span", "session-title", session.title || tr("Untitled chat")),
      element("span", "muted session-meta", `${localDate(session.updated_at)} · ${turns}`),
    );
    button.addEventListener("click", () => openSession(session));
    const item = element("li");
    item.append(button);
    return item;
  }));
}

function evidenceSources(message, evidence, activity) {
  const byId = new Map();
  if (!evidence?.length) return byId;
  const sources = element("details", "chat-sources");
  sources.append(uiContent(element("summary"), () => countText(evidence.length, "{count} source", "{count} sources")));
  const list = element("div", "result-list");
  let highlighted;
  for (const entry of evidence) {
    const details = element("details", "result-item evidence-item");
    details.append(uiContent(element("summary"), () => [entry.evidence_id, formatLocator(entry)].filter(Boolean).join(" · ")));
    if (entry.excerpt) {
      details.append(element("pre", "", entry.excerpt + (entry.excerpt_truncated ? "\n…" : "")));
    }
    if (activity?.trace.spans.has(entry.tool_span_id)) {
      const jump = uiText(element("button", "button subtle"), "View Tool Call");
      jump.type = "button";
      jump.addEventListener("click", () => {
        activity.steps.open = true;
        activity.trace.highlightSpan(entry.tool_span_id, true);
      });
      const actions = element("div", "evidence-actions");
      actions.append(jump);
      details.append(actions);
    }
    list.append(details);
    byId.set(entry.evidence_id, () => {
      sources.open = true;
      details.open = true;
      highlighted?.classList.remove("evidence-target");
      details.classList.add("evidence-target");
      highlighted = details;
      details.scrollIntoView({ block: "center" });
      if (activity) activity.trace.highlightSpan(entry.tool_span_id);
    });
  }
  sources.append(list);
  message.append(sources);
  return byId;
}

function linkCitations(content, openers) {
  if (!openers.size) return;
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.parentElement.closest("pre, a, button") && /\bE\d+\b/.test(node.data)) nodes.push(node);
  }
  for (const node of nodes) {
    const parts = node.data.split(/\b(E\d+)\b/);
    const fragment = document.createDocumentFragment();
    parts.forEach((part, index) => {
      const open = index % 2 ? openers.get(part) : null;
      if (!open) {
        if (part) fragment.append(part);
        return;
      }
      const button = element("button", "citation-link", part);
      button.type = "button";
      button.title = tr("Show evidence {id}", uiLocale, { id: part });
      button.addEventListener("click", open);
      fragment.append(button);
    });
    node.replaceWith(fragment);
  }
}

function appendMessage(host, role, text) {
  const message = element("article", `chat-message chat-message-${role}`);
  message.append(
    uiText(element("p", "chat-speaker"), role === "user" ? "You" : "DHub Agent"),
    typeof text === "string" ? element("p", "chat-text", text) : text,
  );
  host.append(message);
  return message;
}

function appendActivity(host) {
  const container = element("div", "chat-activity");
  const planHost = element("div");
  const steps = element("details", "chat-steps");
  steps.open = true;
  steps.hidden = true;
  const header = element("summary");
  let userControlled = false;
  header.addEventListener("click", () => { userControlled = true; });
  const count = element("span", "muted trace-count");
  header.append(uiText(element("span"), "Investigation Trace"), count);
  const list = element("div", "trace-list chat-trace-list");
  steps.append(header, list);
  container.append(planHost, steps);
  host.append(container);
  const trace = createTraceView(list, count);
  const plan = createPlanView(planHost, id => {
    steps.open = true;
    trace.focusEvidence(id);
  });
  return { plan, steps, trace, collapse: () => {
    if (!userControlled && !steps.matches(":focus-within")) steps.open = false;
  } };
}

function setStatus(message = "", fault) {
  feedback.replaceChildren(uiText(element("span"), message));
  if (fault) feedback.append(dhubUI.details(fault));
  feedback.classList.toggle("error-text", Boolean(fault));
  feedback.hidden = !message;
}

function updateControls() {
  input.readOnly = Boolean(pending);
  send.disabled = Boolean(pending) || !trimChat(input.value);
  reset.disabled = !active.turns.length && !input.value;
  empty.hidden = active.turns.length > 0;
}

function scrollToLatest() {
  scrollArea.scrollTop = scrollArea.scrollHeight;
}

function isNearLatest() {
  return scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 48;
}

function updateReplyLayout(update) {
  const follow = isNearLatest();
  update();
  if (follow) scrollToLatest();
}

const turnLabels = {
  submitting: "Sending the message…",
  queued: "Waiting in the task queue…",
  running: "The agent is working…",
  succeeded: "Completed",
  interrupted: "Chat interrupted. The background outcome is unknown.",
};
const failureLabels = {
  QUEUE_FULL: "The task queue is full.",
  QUEUE_TIMEOUT: "The task expired before it started.",
  SERVICE_STOPPING: "The service is shutting down.",
  HTTP_422: "The server rejected the chat parameters.",
  VALIDATION_ERROR: "The server rejected the chat parameters.",
  ASSET_BUILD_MISMATCH: "Refresh before sending another message.",
};
const interruptionLabels = {
  FETCH_FAILED: "Network request failed. The background outcome is unknown.",
  STREAM_READ_FAILED: "The chat connection was interrupted. The background outcome is unknown.",
  STREAM_EOF: "The chat stream ended before a final result. The background outcome is unknown.",
};
const storageLabels = {
  STORAGE_QUOTA: "Browser storage is full. New changes are only in this tab.",
  STORAGE_DENIED: "Browser storage is blocked. New changes are only in this tab.",
  STORAGE_UNREADABLE: "Saved chat history could not be read. New changes are only in this tab.",
  STORAGE_WRITE_FAILED: "Chat history could not be saved. New changes are only in this tab.",
};

function renderStorage() {
  const key = storageLabels[historyStore.error] || (historyStore.activeError ? "This tab could not remember the selected chat." : "");
  storageNotice.replaceChildren(uiText(element("span"), key));
  if (historyStore.error) storageNotice.append(dhubUI.details({ category: "storage", code: historyStore.error }));
  storageNotice.hidden = !key;
}

function displayFailed(turn, view) {
  if (view.displayFailed) return;
  view.displayFailed = true;
  const retry = uiText(element("button", "button subtle"), "Retry display");
  retry.type = "button";
  retry.addEventListener("click", () => mountTurn(turn, view.group));
  view.displayNotice.append(uiText(element("span"), "Some chat content could not be displayed."), retry,
    dhubUI.details({ category: "render", code: "CHAT_DISPLAY_FAILED" }, turn.request_id));
  view.displayNotice.hidden = false;
}

function renderActivity(view, event) {
  view.activity ??= appendActivity(view.investigation);
  if (event.type === "plan.updated") view.activity.plan.update(event.plan);
  else {
    view.activity.steps.hidden = false;
    view.activity.trace.render(event);
  }
}

function renderOutcome(turn, view) {
  const issue = turn.issue;
  let message = turnLabels[turn.status];
  if (turn.status === "failed") {
    message = failureLabels[issue?.code] || (issue?.category === "agent"
      ? "The agent could not complete the reply." : "The server could not accept the chat message.");
  } else if (turn.status === "interrupted") {
    message = interruptionLabels[issue?.code] || (issue?.category === "protocol"
      ? "The chat stream could not be read. The background outcome is unknown."
      : issue?.category === "http" ? "The server returned an HTTP error. The background outcome is unknown." : message);
  }
  const state = uiText(element("span", issue ? "error-text" : "muted"), message);
  view.outcome.replaceChildren(state);
  if (turn.context_omitted) {
    view.outcome.append(uiText(element("p", "muted"), "Some older exchanges were omitted from the model context."));
  }
  if (turn.summary) {
    view.outcome.append(uiText(element("p", "muted"), "Showing the investigation summary saved in this browser."));
  }
  if (turn.status === "failed" || turn.status === "interrupted") {
    const retry = uiText(element("button", "button subtle"), "Reuse question");
    retry.type = "button";
    retry.disabled = Boolean(pending);
    retry.dataset.reuseQuestion = "";
    retry.addEventListener("click", () => {
      input.value = turn.user;
      setStatus();
      updateControls();
      input.focus();
    });
    view.outcome.append(retry);
  }
  if (turn.request_id || issue) {
    const detail = dhubUI.details(issue || { category: "queue", code: turn.status.toUpperCase() }, turn.request_id);
    const timing = element("p", "muted");
    uiContent(timing, () => [
      turn.sent_at ? localDate(turn.sent_at) : "",
      Number.isFinite(turn.queue_wait_ms) ? tr("Queue wait") + " · " + formatDuration(turn.queue_wait_ms) : "",
      Number.isFinite(turn.elapsed_ms) ? tr("Execution time") + " · " + formatDuration(turn.elapsed_ms) : "",
    ].filter(Boolean).join(" — "));
    detail.append(timing);
    view.outcome.append(detail);
  }
}

function renderReply(turn, view) {
  view.result.replaceChildren();
  if (turn.status === "succeeded") {
    let content;
    try {
      content = renderChatReply(turn.assistant, updateReplyLayout);
    } catch {
      content = element("p", "chat-text", turn.assistant);
      displayFailed(turn, view);
    }
    const message = appendMessage(view.result, "assistant", content);
    linkCitations(content, evidenceSources(message, turn.evidence, view.activity));
  } else if (turn.evidence.length) {
    view.result.append(uiText(element("p", "muted"), "Evidence collected before the reply ended."));
    evidenceSources(view.result, turn.evidence, view.activity);
  }
}

function mountTurn(turn, previous) {
  const group = element("section", "chat-turn");
  group.dataset.turnId = turn.id;
  appendMessage(group, "user", turn.user);
  const investigation = element("div");
  const outcome = element("div", "chat-turn-status");
  outcome.setAttribute("role", "status");
  const displayNotice = element("div", "notice chat-display-notice");
  displayNotice.hidden = true;
  const result = element("div");
  group.append(investigation, outcome, result, displayNotice);
  if (previous) previous.replaceWith(group);
  else transcript.append(group);
  const view = { group, investigation, outcome, result, displayNotice };
  views.set(turn.id, view);
  try {
    for (const plan of turn.plans) renderActivity(view, { type: "plan.updated", plan });
    for (const step of turn.trace) renderActivity(view, step);
  } catch {
    displayFailed(turn, view);
  }
  refreshTurn(turn, view, { reply: true, collapse: turn.status === "succeeded" });
}

function refreshTurn(turn, view, { activity, reply, collapse } = {}) {
  if (!view) return;
  const follow = isNearLatest();
  try {
    if (activity && !view.displayFailed) renderActivity(view, activity);
    if (collapse && view.activity) {
      view.activity.plan.collapse?.();
      view.activity.collapse();
    }
  } catch {
    displayFailed(turn, view);
  }
  try {
    renderOutcome(turn, view);
    if (reply) renderReply(turn, view);
  } catch {
    displayFailed(turn, view);
  }
  if (follow) scrollToLatest();
}

function renderTranscript() {
  views.clear();
  transcript.replaceChildren();
  for (const turn of active.turns) mountTurn(turn);
  updateControls();
  scrollToLatest();
}

function persist(work, immediate = false) {
  if (immediate) {
    clearTimeout(work.timer);
    work.timer = undefined;
    historyStore.save(work.session);
    renderStorage();
  } else {
    work.timer ??= setTimeout(() => persist(work, true), 400);
  }
}

function openSession(session) {
  if (session === active) return;
  if (pending?.timer) persist(pending, true);
  active = session;
  historyStore.select(active.id);
  input.value = "";
  setStatus();
  renderStorage();
  renderTranscript();
  renderSessions();
  input.focus();
}

function saveUpdate(work, immediate) {
  work.turn.revision += 1;
  work.session.updated_at = new Date().toISOString();
  persist(work, immediate);
}

function handleEvent(work, event) {
  const { turn } = work;
  if (event.request_id !== turn.request_id) throw new dhubUI.Fault("protocol", "INVALID_REQUEST_ID");
  if (event.type === "heartbeat") return;
  let activity;
  let reply = false;
  switch (event.type) {
    case "chat.status":
      if (!["queued", "running"].includes(event.status)) throw new dhubUI.Fault("protocol", "INVALID_CHAT_STATUS");
      turn.status = event.status;
      break;
    case "chat.completed":
      if (typeof event.reply !== "string" || !trimChat(event.reply)) throw new dhubUI.Fault("protocol", "INVALID_CHAT_REPLY");
      turn.assistant = event.reply;
      turn.status = "succeeded";
      reply = true;
      break;
    case "chat.error":
      if (!Number.isInteger(event.status)) throw new dhubUI.Fault("protocol", "INVALID_CHAT_ERROR");
      turn.status = "failed";
      turn.issue = {
        category: event.category === "queue" ? "queue" : "agent", status: event.status,
        code: dhubUI.safeCode(event.error_code, "CHAT_FAILED"),
        detail: typeof event.detail === "string" ? event.detail.slice(0, 240) : "",
      };
      reply = true;
      break;
    case "chat.evidence":
      if (!Array.isArray(event.evidence) || event.evidence.some(entry => typeof entry?.evidence_id !== "string"
        || typeof entry.excerpt !== "string")) throw new dhubUI.Fault("protocol", "INVALID_CHAT_EVIDENCE");
      turn.evidence = event.evidence;
      reply = true;
      break;
    case "plan.updated":
      dhubUI.validatePlan(event.plan);
      turn.plans.push(event.plan);
      activity = event;
      break;
    default:
      if (!traceTypes.has(event.type)) return;
      dhubUI.validateTrace(event);
      turn.trace.push(event);
      activity = event;
  }
  for (const key of ["queue_wait_ms", "elapsed_ms"]) {
    if (Number.isFinite(event[key])) turn[key] = event[key];
  }
  const finished = !LIVE_STATES.has(turn.status);
  saveUpdate(work, finished);
  refreshTurn(turn, views.get(turn.id), { activity, reply, collapse: turn.status === "succeeded" });
  return !finished;
}

async function sendMessage(event) {
  event.preventDefault();
  const original = input.value;
  const message = trimChat(original);
  if (pending || !message) return;
  if (!message.isWellFormed() || chars(message) > limits.user) {
    setStatus("Enter a message of at most 8,000 characters with valid Unicode.", { category: "http", code: "MESSAGE_INVALID" });
    return;
  }
  const session = active;
  const { history, omitted } = modelHistory(session.turns, message, limits);
  const id = uuid();
  const turn = { id, request_id: id, user: original, sent_at: new Date().toISOString(), status: "submitting",
    revision: 0, plans: [], trace: [], evidence: [], context_omitted: omitted };
  const work = { session, turn };
  pending = work;
  session.turns.push(turn);
  session.title ||= [...message].slice(0, 80).join("");
  if (!sessions.includes(session)) sessions.unshift(session);
  historyStore.select(session.id);
  saveUpdate(work, true);
  input.value = "";
  setStatus();
  updateControls();
  mountTurn(turn);
  renderSessions();
  scrollToLatest();
  try {
    const response = await dhubUI.request("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, history, request_id: id }),
    });
    if (response.headers.get("X-DHub-Request-ID") !== id) throw new dhubUI.Fault("protocol", "INVALID_REQUEST_ID");
    await dhubUI.stream(response, received => handleEvent(work, received));
    if (LIVE_STATES.has(turn.status)) throw new dhubUI.Fault("protocol", "STREAM_EOF");
  } catch (error) {
    if (LIVE_STATES.has(turn.status)) {
      const fault = error instanceof dhubUI.Fault ? error : { category: "render", code: "CHAT_CLIENT_ERROR" };
      const rejected = Number.isInteger(fault.status) && (fault.status < 500 || fault.category === "queue");
      turn.status = rejected ? "failed" : "interrupted";
      turn.issue = { category: fault.category, code: fault.code, status: fault.status, detail: fault.detail };
      turn.request_id = fault.requestId || turn.request_id;
      saveUpdate(work, true);
      refreshTurn(turn, views.get(turn.id), { reply: true });
    }
  } finally {
    pending = null;
    updateControls();
    for (const button of transcript.querySelectorAll("[data-reuse-question]")) button.disabled = false;
  }
}

function initialize() {
  if (!form || !input || !send || !reset || !scrollArea || !transcript || !empty || !feedback
    || !sessionList || !sessionEmpty || !storageNotice || typeof createPlanView !== "function"
    || typeof createTraceView !== "function" || typeof tr !== "function" || typeof dhubUI === "undefined") return;
  const values = document.querySelector('meta[name="dhub-chat-limits"]')?.content.split(",").map(Number);
  if (values?.length !== 4 || values.some(value => !Number.isSafeInteger(value) || value <= 0)) return;
  const [user, assistant, turns, total] = values;
  limits = { user, assistant, turns, total };
  historyStore = new ChatHistory();
  sessions = historyStore.sessions;
  active = sessions.find(session => session.id === historyStore.activeId) ?? newSession();

  form.addEventListener("submit", sendMessage);
  input.addEventListener("input", updateControls);
  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!send.disabled) form.requestSubmit();
    }
  });
  reset.addEventListener("click", () => openSession(newSession()));
  document.querySelector("#chat-example")?.addEventListener("click", event => {
    if (pending) return;
    input.value = event.currentTarget.textContent;
    updateControls();
    form.requestSubmit();
  });
  window.addEventListener("pagehide", () => { if (pending?.timer) persist(pending, true); });
  document.addEventListener("dhub:language", () => {
    renderSessions();
    for (const button of transcript.querySelectorAll(".citation-link")) {
      button.title = tr("Show evidence {id}", uiLocale, { id: button.textContent });
    }
    for (const turn of active.turns) {
      const view = views.get(turn.id);
      try {
        view?.activity?.trace.localize();
        view?.activity?.plan.localize();
      } catch {
        displayFailed(turn, view);
      }
    }
  });
  renderStorage();
  renderSessions();
  renderTranscript();
  dhubUI.ready();
  void dhubUI.verifyBuild().then(health => {
    const mode = document.querySelector("#chat-mode");
    if (mode && health) mode.hidden = health.chat_mode !== "offline";
  });
}

try {
  initialize();
} catch {
  // The HTML also reports missing scripts, including failed module imports.
}
if (!document.documentElement.dataset.dhubReady) {
  form?.addEventListener("submit", event => event.preventDefault());
  const banner = document.getElementById("app-init") || feedback;
  if (banner) {
    if (!banner.id.includes("app-init")) banner.textContent = "Chat could not initialize. Refresh this page. 聊天未能初始化，请刷新页面。";
    banner.hidden = false;
  }
}
