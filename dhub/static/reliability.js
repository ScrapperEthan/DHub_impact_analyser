"use strict";

const dhubUI = (() => {
  const build = document.querySelector('meta[name="dhub-asset-build"]')?.content;
  const transientStatuses = new Set([408, 429, 500, 502, 503, 504]);
  const categoryLabels = {
    transport: "Network", http: "HTTP request", protocol: "Stream protocol", agent: "Agent or model",
    render: "Display", storage: "Storage", queue: "Queue", assets: "Page version",
  };

  class Fault extends Error {
    constructor(category, code, fields = {}) {
      super(code);
      Object.assign(this, { category, code, ...fields });
    }
  }

  function showVersionWarning() {
    const banner = document.getElementById("app-init");
    if (banner) banner.hidden = false;
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers);
    if (build) headers.set("X-DHub-Asset-Build", build);
    let response;
    try {
      response = await fetch(path, { cache: "no-store", ...options, headers });
    } catch (error) {
      if (options.signal?.aborted) throw error;
      throw new Fault("transport", "FETCH_FAILED", { transient: true });
    }
    if (response.ok) return response;

    const suppliedCategory = response.headers.get("X-DHub-Error-Category");
    const category = Object.hasOwn(categoryLabels, suppliedCategory) ? suppliedCategory : "http";
    const code = safeCode(response.headers.get("X-DHub-Error-Code"), `HTTP_${response.status}`);
    const body = await response.json().catch(() => null);
    if (category === "assets") showVersionWarning();
    throw new Fault(category, code, {
      status: response.status,
      requestId: response.headers.get("X-DHub-Request-ID"),
      transient: transientStatuses.has(response.status) && (category === "http" || category === "storage"),
      // Only the application validation contract includes explanatory response fields.
      detail: response.status === 422 && Array.isArray(body?.detail)
        ? body.detail.slice(0, 8).map(issue => {
          const path = Array.isArray(issue?.loc) ? issue.loc.map(part => safeCode(String(part), "_")).join(".") : "request";
          return `${path} (${safeCode(issue?.type, "invalid")})`;
        }).join("\n") : "",
      reserved: body?.reserved_seconds,
      timeout: body?.run_timeout_seconds,
    });
  }

  async function json(path, options = {}) {
    const response = await request(path, options);
    let text;
    try {
      text = await response.text();
    } catch (error) {
      if (options.signal?.aborted) throw error;
      throw new Fault("transport", "RESPONSE_READ_FAILED", { transient: true });
    }
    try {
      return JSON.parse(text);
    } catch {
      throw new Fault("protocol", "INVALID_JSON_RESPONSE");
    }
  }

  async function stream(response, onEvent, signal) {
    if (!response.body || !/^application\/x-ndjson(?:\s*;|$)/i.test(response.headers.get("Content-Type") || "")) {
      throw new Fault("protocol", "EXPECTED_NDJSON");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8", { fatal: true });
    const maxLineChars = 1024 * 1024;
    let buffer = "";
    try {
      for (;;) {
        let chunk;
        try {
          chunk = await reader.read();
        } catch (error) {
          if (signal?.aborted) throw error;
          throw new Fault("transport", "STREAM_READ_FAILED", { transient: true });
        }
        try {
          buffer += decoder.decode(chunk.value, { stream: !chunk.done });
        } catch {
          throw new Fault("protocol", "INVALID_UTF8");
        }
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const line of lines) {
          if (line.length > maxLineChars) throw new Fault("protocol", "EVENT_TOO_LARGE");
          if (!line.trim()) continue;
          let event;
          try {
            event = JSON.parse(line);
          } catch {
            throw new Fault("protocol", "INVALID_EVENT_JSON");
          }
          if (!event || typeof event.type !== "string") throw new Fault("protocol", "INVALID_EVENT");
          // Consumer errors are outside the transport and decoding catches.
          if (onEvent(event) === false) return;
        }
        if (buffer.length > maxLineChars) throw new Fault("protocol", "EVENT_TOO_LARGE");
        if (chunk.done) {
          if (buffer.trim()) throw new Fault("protocol", "TRUNCATED_EVENT");
          return;
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  }

  function safeCode(value, fallback) {
    return typeof value === "string" && /^[a-zA-Z0-9_]{1,64}$/.test(value) ? value : fallback;
  }

  function validatePlan(plan) {
    if (!Number.isSafeInteger(plan?.version) || plan.version < 1 || !Array.isArray(plan.tasks)
      || plan.tasks.some(task => typeof task?.id !== "string" || typeof task.question !== "string"
        || (task.evidence_ids !== undefined && !Array.isArray(task.evidence_ids)))
      || (plan.candidate_steps !== undefined && !Array.isArray(plan.candidate_steps))) {
      throw new Fault("protocol", "INVALID_PLAN_EVENT");
    }
  }

  function validateTrace(event) {
    if (typeof event.span_id !== "string" || !event.span_id
      || (event.output_summary?.evidence_ids !== undefined && !Array.isArray(event.output_summary.evidence_ids))) {
      throw new Fault("protocol", "INVALID_TRACE_EVENT");
    }
  }

  function details(fault, id) {
    const panel = technicalDetails("");
    const line = panel.lastElementChild;
    uiContent(line, () => [
      id,
      `${tr(categoryLabels[fault.category] || "Display")} · ${fault.code}${fault.status ? ` · HTTP ${fault.status}` : ""}`,
      fault.detail,
      fault.code === "REPORT_BUDGET_INVALID" && Number.isFinite(fault.reserved) && Number.isFinite(fault.timeout)
        ? tr("The report needs {reserved}s of reserved time. The total limit of {timeout}s must be higher.", uiLocale, fault) : "",
    ].filter(Boolean).join("\n"));
    return panel;
  }

  async function verifyBuild() {
    try {
      const health = await json("/api/health");
      if (build !== health?.asset_build) showVersionWarning();
      return health;
    } catch {
      return null;
    }
  }

  function ready() {
    if (!build || !/^[a-f0-9]{24}$/.test(build)) throw new Fault("assets", "MISSING_ASSET_BUILD");
    document.documentElement.dataset.dhubReady = "true";
    window.addEventListener("pageshow", event => { if (event.persisted) void verifyBuild(); });
    window.addEventListener("focus", () => { void verifyBuild(); });
  }

  return { Fault, request, json, stream, safeCode, validatePlan, validateTrace, details, verifyBuild, ready };
})();
