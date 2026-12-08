import assert from "node:assert/strict";
import test from "node:test";
import { ACTIVE_KEY, SESSION_KEY, ChatHistory, modelHistory, trimChat, uuid } from "../../dhub/static/chat-history.js";

const legacyKey = "dhub.chat.history.v1";
const limits = { user: 8000, assistant: 12000, turns: 12, total: 32000 };
const turn = (user, assistant, status = "succeeded") => ({ user, assistant, status });

class Storage {
  constructor(values = {}) {
    this.values = new Map(Object.entries(values));
  }
  getItem(key) { return this.values.get(key) ?? null; }
  removeItem(key) { this.values.delete(key); }
  setItem(key, value) {
    if (this.block) throw new DOMException("Fixture denial", this.block);
    this.values.set(key, value);
  }
}

test("history uses Unicode code points and does not mutate saved raw text", () => {
  const good = turn("中".repeat(8000), "😀".repeat(12000));
  const short = turn("中".repeat(2000), "😀".repeat(2000));
  const tooLong = turn("中".repeat(8001), "😀".repeat(12001));
  const source = [turn("older", "reply"), good, tooLong, turn("broken", "stale", "failed"), short];
  const original = JSON.stringify(source);
  const context = modelHistory(source, "😀".repeat(8000), limits);
  assert.deepEqual(context, { history: [
    { user: good.user, assistant: good.assistant }, { user: short.user, assistant: short.assistant },
  ], omitted: true });
  assert.equal(JSON.stringify(source), original);
  assert.equal(trimChat("\u0085 \u3000😀\u202f"), "😀");
  assert.equal(trimChat("\ufeff😀\u001c"), "\ufeff😀\u001c");
  assert.equal(modelHistory([good, short], "😀".repeat(8000), limits).omitted, false);
  const more = modelHistory(Array.from({ length: 15 }, (_, i) => turn(String(i), "reply")), "Question", limits);
  assert.equal(more.history.length, 12);
  assert.equal(more.history[0].user, "3");
  assert.equal(more.omitted, true);
  assert.match(uuid(), /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
});

for (const [name, code] of [["QuotaExceededError", "STORAGE_QUOTA"], ["SecurityError", "STORAGE_DENIED"]]) {
  test(name + " keeps durable history and leaves a failed legacy migration available", () => {
    const saved = JSON.stringify([{ id: "old", title: "Old", turns: [{ user: "Prior question", assistant: "Prior answer" }] }]);
    const local = new Storage({ [SESSION_KEY]: saved });
    const legacy = JSON.stringify([{ user: "Legacy question", assistant: "Legacy answer" }]);
    const tab = new Storage({ [legacyKey]: legacy, [ACTIVE_KEY]: "old" });
    local.block = name;
    const history = new ChatHistory(() => local, () => tab);
    assert.equal(history.error, code);
    assert.equal(history.sessions.length, 2);
    assert.equal(history.activeId, "old");
    assert.equal(local.getItem(SESSION_KEY), saved);
    assert.equal(tab.getItem(legacyKey), legacy);
    local.block = null;
    assert.equal(history.save(history.sessions[0]), true);
    assert.equal(tab.getItem(legacyKey), null);
    assert.equal(new ChatHistory(() => local, () => tab).sessions.length, 2);
  });
}

test("refresh marks an unobserved live turn interrupted and retains bounded evidence and trace", () => {
  const local = new Storage();
  const tab = new Storage();
  const history = new ChatHistory(() => local, () => tab);
  const active = { id: "current", title: "Question", turns: [{
    id: "turn-1", sent_at: "2026-12-08T00:00:00Z", user: " Question ", status: "running", revision: 1,
    trace: Array.from({ length: 150 }, (_, i) => ({ type: "tool.finished", span_id: "tool-" + i,
      input_summary: { text: "internal tool output" }, output_summary: { evidence_ids: ["E1"] } })),
    plans: Array.from({ length: 12 }, (_, i) => ({ version: i + 1, goal: "Plan", tasks: [], scope: { secret: "raw scope" } })),
    evidence: [{ evidence_id: "E1", excerpt: "😀".repeat(601), source_url: "not for the browser cache", page_id: "DEMO-FD2" }],
  }] };
  history.select(active.id);
  assert.equal(history.save(active), true);
  const raw = local.getItem(SESSION_KEY);
  assert.ok(!raw.includes("internal tool output") && !raw.includes("raw scope") && !raw.includes("not for the browser cache"));
  const refreshed = new ChatHistory(() => local, () => tab);
  assert.equal(refreshed.activeId, active.id);
  const saved = refreshed.sessions[0].turns[0];
  assert.equal(saved.status, "interrupted");
  assert.equal(saved.issue.code, "OUTCOME_UNKNOWN");
  assert.equal(saved.user, " Question ");
  assert.equal(saved.trace.length, 120);
  assert.equal(saved.plans.length, 6);
  assert.deepEqual([saved.evidence[0].page_id, [...saved.evidence[0].excerpt].length, saved.evidence[0].excerpt_truncated],
    ["DEMO-FD2", 500, true]);
  assert.deepEqual(modelHistory([saved], "Follow-up", limits).history, []);
  assert.equal(local.getItem(SESSION_KEY), raw);
});

test("current revisions merge with sessions saved by another tab and unreadable bytes are protected", () => {
  const local = new Storage({ [SESSION_KEY]: "not-json" });
  const tab = new Storage();
  const history = new ChatHistory(() => local, () => tab);
  assert.equal(history.error, "STORAGE_UNREADABLE");
  assert.equal(history.save({ id: "A", turns: [] }), false);
  assert.equal(local.getItem(SESSION_KEY), "not-json");
  local.setItem(SESSION_KEY, JSON.stringify([{ id: "B", turns: [{ user: "B", assistant: "Durable" }] }]));
  assert.equal(history.save({ id: "A", turns: [] }), true);
  assert.deepEqual(history.read().map(item => item.id), ["B", "A"]);
});

test("bounded trace replay keeps the original evidence branch and safe model diagnostics", () => {
  const local = new Storage();
  const history = new ChatHistory(() => local, () => new Storage());
  history.save({ id: "fixture", turns: [{ id: "turn", sent_at: "2026-12-08T00:00:00Z", user: "Question", status: "succeeded",
    assistant: "Reply", plans: [],
    evidence: [{ evidence_id: "E1", tool_span_id: "origin", excerpt: "Source" }], trace: [
      {type: "agent.finished", span_id: "root", parent_span_id: "chat"},
      {type: "agent.finished", span_id: "task", parent_span_id: "root"},
      {type: "tool.finished", span_id: "origin", parent_span_id: "task", output_summary: {evidence_ids: ["E1"]}},
      ...Array.from({length: 140}, (_, i) => ({type: "tool.finished", span_id: `tool-${i}`, parent_span_id: "task"})),
      {type: "llm.finished", span_id: "model", parent_span_id: "task", input_summary: {
        provider: "openai_chat", output_token_limit: 32768, raw: "private model prompt",
      }, output_summary: { usage: {output: 6000, reasoning: 42}, finish_reason: "length", response: "private output" }},
    ] }] });
  const raw = local.getItem(SESSION_KEY);
  assert.ok(!raw.includes("private model prompt") && !raw.includes("private output"));
  const trace = JSON.parse(raw)[0].turns[0].trace;
  assert.equal(trace.length, 120);
  const spans = new Map(trace.map(event => [event.span_id, event]));
  assert.equal(spans.get("origin").parent_span_id, "task");
  assert.equal(spans.get("task").parent_span_id, "root");
  assert.equal(spans.get("model").input_summary.output_token_limit, 32768);
  assert.deepEqual(spans.get("model").output_summary.usage, {output: 6000, reasoning: 42});
});
