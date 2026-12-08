// Keep the existing storage keys so a deployment can open the browser's saved conversations.
export const SESSION_KEY = "dhub.chat.sessions.v1";
export const ACTIVE_KEY = "dhub.chat.active.v1";
const LEGACY_KEY = "dhub.chat.history.v1";
export const LIVE_STATES = new Set(["submitting", "queued", "running"]);
const STATES = new Set([...LIVE_STATES, "succeeded", "failed", "interrupted"]);

export const trimChat = value => value.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, "");
export const chars = value => [...value].length;

export function uuid() {
  // getRandomValues also works on intranet HTTP origins where randomUUID is unavailable.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function modelHistory(turns, message, limits) {
  let length = chars(message);
  let omitted = false;
  const history = [];
  for (const turn of [...turns].reverse()) {
    if (turn.status !== "succeeded") continue;
    const user = trimChat(turn.user);
    const assistant = trimChat(turn.assistant || "");
    if (!user || !assistant || !user.isWellFormed() || !assistant.isWellFormed()
      || chars(user) > limits.user || chars(assistant) > limits.assistant) {
      omitted = true;
      continue;
    }
    length += chars(user) + chars(assistant);
    if (history.length === limits.turns || length > limits.total) {
      omitted = true;
      break;
    }
    history.unshift({ user, assistant });
  }
  return { history, omitted };
}

export function newSession(turns = []) {
  return { id: uuid(), title: turns[0]?.user.slice(0, 80) ?? "", updated_at: new Date().toISOString(), turns };
}

function turnsIn(value, sessionId) {
  if (!Array.isArray(value)) return [];
  return value.flatMap((turn, index) => {
    if (typeof turn?.user !== "string") return [];
    const state = turn.status ?? (typeof turn.assistant === "string" ? "succeeded" : null);
    if (!STATES.has(state) || (state === "succeeded" && typeof turn.assistant !== "string")) return [];
    return [{
      ...turn, id: typeof turn.id === "string" ? turn.id : `${sessionId}:legacy:${index}`, status: state,
      evidence: Array.isArray(turn.evidence) ? turn.evidence.filter(entry => typeof entry?.evidence_id === "string") : [],
      plans: Array.isArray(turn.plans) ? turn.plans : [], trace: Array.isArray(turn.trace) ? turn.trace : [],
      revision: Number.isSafeInteger(turn.revision) ? turn.revision : 0,
    }];
  });
}

function storageCode(error) {
  if (error.name === "QuotaExceededError") return "STORAGE_QUOTA";
  if (error.name === "SecurityError") return "STORAGE_DENIED";
  if (error instanceof SyntaxError) return "STORAGE_UNREADABLE";
  return "STORAGE_WRITE_FAILED";
}

const capText = (value, limit) => typeof value === "string" ? [...value].slice(0, limit).join("") : "";

function traceSummary(event) {
  const output = event.output_summary ?? {};
  const summary = {
    type: event.type, span_id: event.span_id, parent_span_id: event.parent_span_id, agent_id: event.agent_id,
    stage: capText(event.stage, 80), tool_name: capText(event.tool_name, 80), status: event.status,
    phase: event.phase, at: event.at, elapsed_ms: event.elapsed_ms, error_code: event.error_code,
    error_summary: capText(event.error_summary, 240),
    output_summary: {
      evidence_ids: output.evidence_ids?.slice(0, 50), cache_hit: output.cache_hit,
      original_tool_span_id: output.original_tool_span_id, operation: capText(output.operation, 80) || undefined,
    },
  };
  if (event.type === "llm.finished") {
    const input = event.input_summary ?? {};
    summary.input_summary = {
      operation: capText(input.operation, 80), provider: capText(input.provider, 80), model: capText(input.model, 180),
      output_token_limit: Number.isSafeInteger(input.output_token_limit) ? input.output_token_limit : null,
    };
    const counts = Object.fromEntries(["input", "output", "total", "reasoning"]
      .filter(key => Number.isSafeInteger(output.usage?.[key])).map(key => [key, output.usage[key]]));
    Object.assign(summary.output_summary, {
      usage: counts, finish_reason: capText(output.finish_reason, 64), incomplete_reason: capText(output.incomplete_reason, 64),
      gateway_code: capText(output.gateway_code, 64), gateway_parameter: capText(output.gateway_parameter, 64),
      http_status: Number.isInteger(output.http_status) ? output.http_status : null,
      remaining_total_ms: Number.isFinite(output.remaining_total_ms) ? output.remaining_total_ms : null,
      remaining_phase_ms: Number.isFinite(output.remaining_phase_ms) ? output.remaining_phase_ms : null,
    });
  }
  return summary;
}

function compactTrace(events, evidence) {
  const bySpan = new Map();
  for (const event of events) {
    const previous = bySpan.get(event.span_id);
    const started = event.type.endsWith(".started");
    if (previous && started && !previous.type.endsWith(".started")) {
      bySpan.set(event.span_id, { ...event, ...previous, at: event.at ?? previous.at });
    } else {
      bySpan.set(event.span_id, { ...previous, ...event, at: previous?.at ?? event.at });
    }
  }
  const keep = new Set();
  function keepBranch(id) {
    while (keep.size < 120 && bySpan.has(id) && !keep.has(id)) {
      keep.add(id);
      id = bySpan.get(id).parent_span_id;
    }
  }
  for (const entry of evidence.slice(0, 50)) keepBranch(entry.tool_span_id);
  for (const id of [...bySpan.keys()].reverse()) keepBranch(id);
  return [...bySpan.values()].filter(event => keep.has(event.span_id)).map(traceSummary);
}

function compactTurn(turn) {
  const trace = compactTrace(turn.trace, turn.evidence);
  const plans = turn.plans.slice(-6).map(plan => ({
    version: plan.version, goal: capText(plan.goal, 200), reason: capText(plan.reason, 160),
    tasks: plan.tasks.slice(0, 20).map(task => ({
      id: task.id, agent: task.agent, status: task.status, question: capText(task.question, 200),
      note: capText(task.note, 160), evidence_ids: task.evidence_ids?.slice(0, 50),
    })),
  }));
  const evidence = turn.evidence.slice(0, 50).map(entry => {
    const location = {};
    for (const key of ["repo_id", "path", "commit_sha", "page_id", "version", "title", "section", "section_id", "feature_drop"]) {
      if (entry[key] !== undefined) location[key] = capText(String(entry[key]), 480);
    }
    return {
      ...location, evidence_id: entry.evidence_id, source_type: entry.source_type,
      tool_span_id: entry.tool_span_id, task_id: entry.task_id, start_line: entry.start_line, end_line: entry.end_line,
      column_offset: entry.column_offset, end_column_offset: entry.end_column_offset,
      redacted: entry.redacted, excerpt: capText(entry.excerpt, 500),
      excerpt_truncated: Boolean(entry.excerpt_truncated || chars(entry.excerpt ?? "") > 500),
    };
  });
  return { ...turn, plans, trace, evidence, summary: Boolean(trace.length || plans.length || evidence.length) };
}

export class ChatHistory {
  constructor(local = () => localStorage, tab = () => sessionStorage) {
    this.local = local;
    this.tab = tab;
    this.error = "";
    this.activeError = false;
    this.unsaved = new Set();
    try {
      this.sessions = this.read();
    } catch (error) {
      this.sessions = [];
      this.error = storageCode(error);
    }
    for (const session of this.sessions) {
      for (const turn of session.turns) {
        // A new page has no subscription to this turn. A different tab may still be receiving it.
        if (LIVE_STATES.has(turn.status)) {
          turn.status = "interrupted";
          turn.issue = { category: "transport", code: "OUTCOME_UNKNOWN" };
        }
      }
    }
    try {
      this.activeId = this.tab().getItem(ACTIVE_KEY);
      const raw = this.tab().getItem(LEGACY_KEY);
      const turns = raw === null ? [] : turnsIn(JSON.parse(raw), "legacy");
      if (turns.length) {
        let session = this.sessions.find(item => item.legacy && turns.every((turn, index) =>
          item.turns[index]?.user === turn.user && item.turns[index]?.assistant === turn.assistant));
        if (!session) {
          session = { ...newSession(turns), legacy: true };
          this.sessions.unshift(session);
        }
        this.migration = { session, raw };
        if (!this.sessions.some(item => item.id === this.activeId)) this.select(session.id);
        this.save(session);
      }
    } catch {
      this.activeError = true;
    }
  }

  read() {
    const raw = this.local().getItem(SESSION_KEY);
    const sessions = raw === null ? [] : JSON.parse(raw);
    if (!Array.isArray(sessions)) throw new SyntaxError("Invalid saved sessions");
    return sessions.filter(session => typeof session?.id === "string").map(session => ({
      ...session, turns: turnsIn(session.turns, session.id),
    }));
  }

  select(id) {
    this.activeId = id;
    try {
      this.tab().setItem(ACTIVE_KEY, id);
      this.activeError = false;
    } catch {
      this.activeError = true;
    }
  }

  save(session) {
    this.unsaved.add(session);
    try {
      // Read again before writing, so sessions added by another tab are included.
      const sessions = new Map(this.read().map(saved => [saved.id, saved]));
      for (const current of this.unsaved) {
        const saved = sessions.get(current.id);
        const turns = new Map((saved?.turns ?? []).map(turn => [turn.id, turn]));
        for (const turn of current.turns) {
          if (turns.has(turn.id) && turns.get(turn.id).revision >= turn.revision) continue;
          turns.set(turn.id, turn.sent_at ? compactTurn(turn) : turn);
        }
        sessions.set(current.id, { ...saved, ...current, turns: [...turns.values()] });
      }
      this.local().setItem(SESSION_KEY, JSON.stringify([...sessions.values()]));
      this.error = "";
      this.unsaved.clear();
    } catch (error) {
      this.error = storageCode(error);
      return false;
    }
    if (this.migration) {
      try {
        const tab = this.tab();
        if (tab.getItem(LEGACY_KEY) === this.migration.raw) tab.removeItem(LEGACY_KEY);
        this.migration = null;
      } catch {
        this.activeError = true;
      }
    }
    return true;
  }
}
