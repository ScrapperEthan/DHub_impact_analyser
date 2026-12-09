"use strict";

const localeKey = "dhub.ui.locale";
const localeNames = { en: "English", "zh-CN": "简体中文" };
const localizedContent = new WeakMap();
const chinese = Object.freeze({
  "DHub Process Impact Analyser": "DHub 需求影响分析",
  "Impact Analysis": "影响分析",
  "Agent Chat": "Agent 聊天",
  "Main navigation": "主导航",
  "Language": "语言",
  "Report language": "报告语言",
  "Change Request": "变更需求",
  "Use Example (Online)": "使用示例（在线）",
  "Offline Demo Example": "离线演示示例",
  "Describe the proposed change, affected channels, and expected behavior": "描述拟议变更、受影响渠道和预期行为",
  "Run Analysis": "开始分析",
  "Report History": "报告历史",
  "No analysis runs yet.": "暂无分析记录。",
  "Previous analysis runs": "历史分析记录",
  "Impact Report": "影响报告",
  "Download Report": "下载报告",
  "The report could not be downloaded.": "无法下载报告。",
  "Submit a change request to see impacts, evidence, and regression scenarios.": "提交变更需求后，可查看影响、证据和回归场景。",
  "Investigation Trace": "调查记录",
  "Investigation roles": "调查角色",
  "Main Agent": "主 Agent",
  "Domain Investigator": "业务调查员",
  "Code Investigator": "代码调查员",
  "Tool call timeline": "工具调用时间线",
  "Investigation steps will appear here as they run.": "这里会实时显示调查步骤。",
  "Sessions": "会话",
  "New Chat": "新建会话",
  "Sent messages appear here.": "发送后，会话会出现在这里。",
  "Saved chat sessions": "已保存的会话",
  "Offline demo. Connect a model gateway to ask questions beyond the example.": "离线演示。连接模型网关后可提问其他主题。",
  "Conversation history": "对话历史",
  "Ask about DHub processes, business rules, or code.": "询问 DHub 流程、业务规则或代码。",
  "What is Frequency Cap?": "什么是频控？",
  "Message": "消息",
  "Type a message…": "输入消息…",
  "Enter to send · Shift+Enter for a new line": "Enter 发送 · Shift+Enter 换行",
  "Send": "发送",
  "Queued": "排队中",
  "Running": "运行中",
  "Finalizing": "收尾中",
  "Finalizing the report…": "正在生成或校验报告…",
  "The page version could not be loaded consistently.": "页面资源无法完整加载或版本不一致。",
  "Refresh this page": "刷新此页",
  "Queue wait": "排队耗时",
  "Execution time": "执行耗时",
  "Network": "网络",
  "HTTP request": "HTTP 请求",
  "Stream protocol": "流协议",
  "Agent or model": "Agent 或模型",
  "Display": "页面显示",
  "Storage": "存储",
  "Queue": "任务队列",
  "Page version": "页面版本",
  "Sending the message…": "正在发送消息…",
  "Waiting in the task queue…": "正在队列中等待执行…",
  "The agent is working…": "Agent 正在处理…",
  "Chat interrupted. The background outcome is unknown.": "聊天已中断，后台结果未知。",
  "Network request failed. The background outcome is unknown.": "网络请求失败，后台结果未知。",
  "The chat connection was interrupted. The background outcome is unknown.": "聊天连接已中断，后台结果未知。",
  "The chat stream ended before a final result. The background outcome is unknown.": "聊天流在返回终态前结束，后台结果未知。",
  "The chat stream could not be read. The background outcome is unknown.": "无法读取聊天流，后台结果未知。",
  "The server returned an HTTP error. The background outcome is unknown.": "服务器返回 HTTP 错误，后台结果未知。",
  "The task queue is full.": "任务队列已满。",
  "The task expired before it started.": "任务排队超时，尚未开始执行。",
  "The service is shutting down.": "服务正在关闭。",
  "The server rejected the chat parameters.": "服务器拒绝了聊天参数。",
  "The server could not accept the chat message.": "服务器未接收聊天消息。",
  "Refresh before sending another message.": "请刷新页面后再发送消息。",
  "The agent could not complete the reply.": "Agent 未能完成答复。",
  "Evidence collected before the reply ended.": "本轮回复结束前取得的证据。",
  "Some older exchanges were omitted from the model context.": "部分较早的问答未发送给模型。",
  "Showing the investigation summary saved in this browser.": "这里显示保存在浏览器中的调查摘要。",
  "Reuse question": "重新使用这个问题",
  "Retry display": "重试显示",
  "Some chat content could not be displayed.": "部分聊天内容无法显示。",
  "Browser storage is full. New changes are only in this tab.": "浏览器存储空间不足。新内容仅保留在当前标签页。",
  "Browser storage is blocked. New changes are only in this tab.": "浏览器禁止访问存储。新内容仅保留在当前标签页。",
  "Saved chat history could not be read. New changes are only in this tab.": "无法读取已存聊天历史。新内容仅保留在当前标签页。",
  "Chat history could not be saved. New changes are only in this tab.": "无法保存聊天历史。新内容仅保留在当前标签页。",
  "This tab could not remember the selected chat.": "当前标签页无法记住所选会话。",
  "Enter a message of at most 8,000 characters with valid Unicode.": "请输入最多 8,000 个字符的有效 Unicode 消息。",
  "Submitting the analysis request…": "正在提交分析请求…",
  "The report time settings reject this request.": "报告时间设置不允许提交此请求。",
  "The report needs {reserved}s of reserved time. The total limit of {timeout}s must be higher.": "报告需要预留 {reserved} 秒。总时限 {timeout} 秒必须大于预留时间。",
  "The server rejected the analysis parameters.": "服务器拒绝了分析参数。",
  "Analysis storage is temporarily unavailable.": "分析存储暂不可用。",
  "Refresh before submitting another analysis.": "请刷新页面后再提交分析。",
  "Submission could not be confirmed. Check Report History before trying again.": "无法确认提交结果。请先查看报告历史，再决定是否重试。",
  "Some report content could not be displayed.": "部分报告内容无法显示。",
  "The run connection was interrupted. Reconnecting…": "分析连接中断，正在重新连接…",
  "Run replay stopped. You can retry loading the same run.": "分析回放已停止。可以重试加载同一任务。",
  "Retry loading this run": "重试加载此任务",
  "Could not render this diagram. Source shown below.": "无法绘制此图，原始定义见下方。",
  "Completed": "已完成",
  "Partial": "部分完成",
  "Failed": "失败",
  "Timed out": "已超时",
  "Supported": "已支持",
  "Partially supported": "部分支持",
  "Change required": "需要改动",
  "Evidence-backed": "有证据支持",
  "Potential": "可能",
  "Unverified": "待核实",
  "Pending": "待执行",
  "In progress": "进行中",
  "Blocked": "受阻",
  "Skipped": "已跳过",
  "Affected": "受影响",
  "Potential impact": "可能受影响",
  "Not affected": "未受影响",
  "Not applicable": "不适用",
  "Not checked": "未核查",
  "Pending review": "待人工确认",
  "Open": "待处理",
  "Closed": "已关闭",
  "Demo · Synthetic data": "演示 · 合成资料",
  "Project data": "项目资料",
  "Process step": "流程步骤",
  "Business rule": "业务规则",
  "Code": "代码",
  "Configuration": "配置",
  "Test": "测试",
  "Downstream": "下游",
  "Conflict": "冲突",
  "Direct change": "直接改动",
  "Indirect impact": "间接影响",
  "Verify": "待验证",
  "Knowledge snapshot": "知识快照",
  "Snapshot": "快照",
  "Knowledge sources": "知识来源",
  "Documents": "文档",
  "Repositories": "仓库",
  "Repository": "仓库",
  "Branch": "分支",
  "Commit": "提交",
  "Version": "版本",
  "Page": "页面",
  "Available": "可用",
  "Unavailable": "不可用",
  "CodeGraph available": "CodeGraph 可用",
  "CodeGraph status": "CodeGraph 状态",
  "Stale": "索引已过期",
  "Skipped pages": "跳过的页面",
  "Document count": "文档数量",
  "Limitations": "限制",
  "Missing sources": "缺失来源",
  "Notes": "备注",
  "Status": "状态",
  "Yes": "是",
  "No": "否",
  "Unknown": "未知",
  "Evidence": "证据",
  "Open Source": "打开原文",
  "View Tool Call": "查看工具调用",
  "The corresponding tool call is still loading.": "对应的工具调用仍在加载。",
  "Request and Current Support": "需求与当前支持情况",
  "Requirement Information": "需求信息",
  "Functional Coupling Overview": "功能模块耦合雷达",
  "Checklist by Domain": "分模块核查清单",
  "Assessment Summary & Sign-off": "评估汇总与签字",
  "Original request": "需求原文",
  "Jira ID": "Jira 编号",
  "Requirement title": "需求名称",
  "Change type": "变更类型",
  "Assessment date": "评审日期",
  "Participants": "参与人",
  "Scope": "适用范围",
  "Scope summary": "波及面",
  "Subsystems": "子系统",
  "Environments": "环境",
  "Storage": "存储",
  "Cross-team Dependencies": "跨团队依赖",
  "BA / Dev / QA Sign-off": "BA / Dev / QA 签字",
  "Impacts": "影响项",
  "Related impacts": "相关影响",
  "Regressions": "相关回归",
  "Regression Scenarios": "回归场景",
  "Regression scenario": "回归场景",
  "Conditions": "前置条件",
  "Action": "触发动作",
  "Current behavior": "当前行为",
  "Proposed behavior": "拟议行为",
  "Existing tests": "已核对的现有测试",
  "Open Questions": "待澄清问题",
  "Contract": "关联契约",
  "Follow-up": "跟进",
  "Resolution": "已知结论",
  "Investigation Coverage": "资料调查覆盖",
  "Source Snapshot": "资料快照",
  "Investigation Plan": "调查计划",
  "Previous Version": "上一版本",
  "Next Version": "下一版本",
  "Candidate steps": "候选步骤",
  "{done}/{total} complete": "已完成 {done}/{total}",
  "{done}/{total} checked": "已核查 {done}/{total}",
  "{count} tool call": "{count} 次工具调用",
  "{count} tool calls": "{count} 次工具调用",
  "{count} run": "{count} 条记录",
  "{count} runs": "{count} 条记录",
  "{count} message": "{count} 条消息",
  "{count} messages": "{count} 条消息",
  "{count} source": "{count} 项来源",
  "{count} sources": "{count} 项来源",
  "Tool call": "工具调用",
  "Agent task": "Agent 任务",
  "Analyze change request": "分析变更需求",
  "Investigate change request": "调查变更需求",
  "Normalize requirement": "标准化需求",
  "Write Chinese report": "生成中文报告",
  "Chinese report localization failed. The verified English assessment is available.": "中文报告生成失败。此处显示已校验的英文评估结果。",
  "Chinese report localization failed. The saved English content is shown.": "中文报告生成失败。此处显示已保存的英文内容。",
  "The assessment is available. Some investigation gaps remain.": "评估报告已生成，仍有部分范围需要核查。",
  "The impact assessment did not complete. Available evidence is shown below.": "正式影响评估未完成。下方保留已有证据。",
  "The impact assessment did not complete.": "正式影响评估未完成。",
  "Investigation Result": "调查结果",
  "Prepare sources": "准备资料快照",
  "Finalize English report": "生成英文评估报告",
  "Investigation Findings": "调查发现",
  "Model call": "模型调用",
  "{count} model call": "{count} 次模型调用",
  "{count} model calls": "{count} 次模型调用",
  "{count} failed": "{count} 次失败",
  "Stage diagnostic": "阶段诊断",
  "Phase": "阶段",
  "Investigation": "调查",
  "Provider": "模型服务",
  "Model": "模型",
  "Output token limit": "输出 Token 上限",
  "Input tokens": "输入 Token",
  "Output tokens": "输出 Token",
  "Total tokens": "总 Token",
  "Reasoning tokens": "推理 Token",
  "Gateway end reason": "网关结束原因",
  "Gateway error code": "网关错误码",
  "Gateway parameter": "网关参数",
  "HTTP status": "HTTP 状态码",
  "Time remaining in phase": "阶段剩余时间",
  "Time remaining in run": "运行剩余时间",
  "model turn": "模型调用",
  "plan review": "复核计划",
  "response repair": "修复回复",
  "findings language repair": "修复调查发现语言",
  "finalize assessment": "生成英文评估",
  "schema repair": "修复报告格式",
  "compact assessment": "生成精简评估",
  "finish investigation": "结束调查",
  "complete the plan": "完成调查计划",
  "investigator findings": "生成调查发现",
  "first English draft": "首次英文评估",
  "retry with a compact assessment": "重试精简评估",
  "assessment unavailable": "评估未完成",
  "evidence validation": "校验证据",
  "Chinese explanations": "生成中文说明",
  "finish chat reply": "生成聊天回复",
  "Reused read": "复用已读证据",
  "Check business rules": "核对业务规则",
  "Business rule follow-up": "补查业务规则",
  "Inspect implementation": "核对实现",
  "Code follow-up": "补查代码",
  "Chat": "聊天",
  "Input summary": "输入摘要",
  "Result summary": "结果摘要",
  "Waiting for the tool result.": "正在等待工具返回结果。",
  "No details available.": "暂无详情。",
  "Technical details": "诊断详情",
  "This run has no report.": "本次运行没有报告。",
  "Investigation is underway. The report will appear here when it is ready.": "正在调查，完成后将在此显示报告。",
  "This run has no investigation steps.": "本次运行没有调查步骤。",
  "Waiting for investigation steps.": "等待调查步骤。",
  "Loading the analysis run.": "正在加载分析记录。",
  "Run": "运行",
  "Run unavailable": "运行不可用",
  "Analysis run not found.": "未找到该分析记录。",
  "Unable to load the run. Retrying.": "无法加载分析记录，正在重试。",
  "The analysis reached its time limit.": "本次分析已达到时限。",
  "The analysis did not produce a complete report. See the investigation trace.": "本次分析未生成完整报告，请查看调查记录。",
  "Enter a change request.": "请输入变更需求。",
  "Unable to start analysis.": "无法开始分析。",
  "Untitled chat": "未命名会话",
  "Show evidence {id}": "查看证据 {id}",
  "You": "你",
  "DHub Agent": "DHub Agent",
  "Waiting for the agent…": "正在等待 Agent 回复…",
  "The agent is investigating…": "Agent 正在调查…",
  "The reply was interrupted. Please try again.": "回复已中断，请重试。",
  "Connection failed. Please try again.": "连接失败，请重试。",
  "Unable to send the message. Please try again.": "无法发送消息，请重试。",
  "The agent could not reply.": "Agent 未能回复。",
});

function normalizeLocale(value) {
  return value === "zh-CN" ? "zh-CN" : "en";
}

let uiLocale = "en";
try {
  uiLocale = normalizeLocale(localStorage.getItem(localeKey));
} catch {
  // The language can still be selected when storage is unavailable.
}

function tr(key, locale = uiLocale, values = {}) {
  const text = locale === "zh-CN" && Object.hasOwn(chinese, key) ? chinese[key] : key;
  return text.replace(/\{(\w+)\}/g, (token, name) => Object.hasOwn(values, name) ? values[name] : token);
}

function countText(count, singular, plural, locale = uiLocale) {
  return tr(count === 1 ? singular : plural, locale, { count });
}

function uiText(node, key) {
  node.dataset.i18n = key;
  node.textContent = tr(key);
  return node;
}

function uiContent(node, format) {
  localizedContent.set(node, format);
  node.dataset.i18nContent = "";
  node.textContent = format();
  return node;
}

function localDate(value, locale = uiLocale) {
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? "" : time.toLocaleString(locale === "en" ? [] : locale, {
    dateStyle: "short", timeStyle: "short", hour12: false,
  });
}

function applyPageLanguage() {
  document.documentElement.lang = uiLocale;
  for (const node of document.querySelectorAll("[data-i18n]")) uiText(node, node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-i18n-content]")) node.textContent = localizedContent.get(node)();
  for (const node of document.querySelectorAll("[data-i18n-label]")) {
    node.setAttribute("aria-label", tr(node.dataset.i18nLabel));
  }
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = tr(node.dataset.i18nPlaceholder);
  }
  const title = tr("DHub Process Impact Analyser");
  document.title = document.body.classList.contains("chat-page") ? tr("Agent Chat") + " · " + title : title;
  document.querySelector("#ui-locale").value = uiLocale;
}

function setPageLanguage(value) {
  const next = normalizeLocale(value);
  if (uiLocale === next) return;
  uiLocale = next;
  applyPageLanguage();
  document.dispatchEvent(new Event("dhub:language"));
}

document.querySelector("#ui-locale").addEventListener("change", event => {
  setPageLanguage(event.target.value);
  try {
    localStorage.setItem(localeKey, uiLocale);
  } catch {
    // The selection stays active on this page.
  }
});
window.addEventListener("storage", event => {
  if (event.key === localeKey) setPageLanguage(event.newValue);
});
applyPageLanguage();
