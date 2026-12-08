# DHub Process Impact Analyser

在开发前检查一项变更会影响哪些 DHub 规则、代码、配置和测试。桌面页面实时显示调查计划和 Trace。报告用动态 BA、Dev、QA Checklist 列出具体核查、原文证据和七个领域的覆盖缺口。调查使用英文，报告的说明可选英文或简体中文。

[当前 V1 架构与模块入口](dhub/README.md) · [项目状态](docs/current-status.md) · [内网交接](docs/deployment/intranet-poc-handoff.md)

## 快速启动

在项目根目录打开 PowerShell。需要 Python 3.11 或更新版本。项目模式还需要 Git 在 `PATH` 上。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn dhub.app:app --host 127.0.0.1 --port 8000
```

在 Linux 上，使用 `python3 -m venv .venv` 和 `.venv/bin/python` 执行后续命令。离线安装时，在相同 OS、CPU 架构和 Python 版本的环境准备 wheelhouse。

```powershell
python -m pip download --only-binary=:all: -r requirements.txt -d wheelhouse
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements.txt
```

打开本地分析页，选好语言，点击 **Use Example / 使用示例** 和 **Run Analysis / 开始分析**。默认 `demo + offline` 用合成资料调查 Outbound Mandatory Campaign 的 Frequency Cap 豁免。报告定位 **P5 Step 18 Frequency Cap**，并展示配置、回归测试和下游补查的四版计划。 [本地分析页](http://127.0.0.1:8000/)

在计划里用 **Previous Version** 和 **Next Version** 查看修订。点击 **Evidence E1** 等引用核对原文和工具调用。刷新当前地址可重放同一运行，也可从 **Report History** 打开历史报告。离线模式支持固定的中英文样例，其他英文输入得到基础搜索和覆盖说明。处理其他中文需求需要在线网关。

### Agent Chat

打开[聊天页](http://127.0.0.1:8000/chat)，先问 **What is Frequency Cap?**，再问 **What about Inbound?**。聊天和报告共用 Main、Domain 与 Code。Main 按需调查，Chat 按对话语言回复。点击回复中的 `[E1]` 等引用，可查看 **Sources**。

**Sessions** 保存问题、答复、状态和受限的调查摘要。App 最多发送 12 轮有效问答作为模型上下文，超出预算的部分仍可在浏览器历史查看。刷新可回看已保存内容，进行中的旧轮次会标出后台结果未知。 [聊天历史与诊断](docs/contracts/api-ui-trace.md#聊天长度与浏览器历史)

## 内网配置

在启动前设置 `DHUB_DATA_MODE=project`。站点配置可用 `DHUB_CONFIG_FILE` 指定，例如 `data/dhub.yaml`。环境变量、模型地址和路径解析见 [配置模块](dhub/config/README.md) 与 [.env.example](.env.example)。

### 模型网关

`openai_chat` 用于 Chat Completions，`local_responses` 用于 Responses。保留内网已有可用的地址、模型和凭证注入方式。模型需支持原生工具调用。连接限制、超时、推理参数和错误诊断见 [模型适配器](dhub/llm/README.md)。

调查、Chat、英文评估和中文本地化的单次输出上限均默认 `32768`，继续接受 `DHUB_LLM_MAX_TOKENS` 和 `LLM_MAX_TOKENS` 的显式覆盖。从 Trace 的模型调用详情核对实际发送值。 [配置优先级](dhub/config/README.md#模型设置)

默认从资料准备起计时 600 秒。在线分析为英文评估预留 60 秒，中文报告另预留 40 秒。阶段提前完成即继续，调查到期仍可用已有证据生成评估。 [预算配置](dhub/config/README.md)

### 导入 Confluence

有现成导出时，将 `DHUB_CONFLUENCE_MANIFEST` 指向清单。清单用页 ID、版本和 Markdown 文件关联原文，通过目录、FD 和章节信息定位规则。需要重新导出时，可以调用内网 provider。

```powershell
.\.venv\Scripts\python.exe -m dhub.sources.confluence --provider intranet_confluence:pull_pages --space SPACE_KEY --root-page-id ROOT_PAGE_ID --output data/confluence
```

导出时保留标题、表格和条件分支。附件元数据可以用于定位，调查正文来自已导入的 Markdown。 [已有导出如何接入](docs/deployment/intranet-poc-handoff.md#确认现有-confluence-导出可检索) · [演示清单](demo/manifest.json)

### 接入项目仓库

Decision Process 的项目仓库基线是 `decision-engine-instant-decision-svc` 的 `dev` 分支。在 `data/repositories.json` 填写实际 checkout 路径，再设置 `DHUB_REPOS_FILE`。

```json
[
  {"repo_id": "decision-engine-instant-decision-svc", "path": "D:/dhub/decision-engine-instant-decision-svc", "ref": "dev"}
]
```

也可用 `origin/dev`、tag 或 commit。省略 ref 时用 `HEAD`。每次调查都从固定提交搜索和读取，源码范围包括 UTF-8 的 `.sh` 和 `.ps1`。报告列出本次实际可用的来源。 [代码工具契约](docs/contracts/expected-tools.md#固定仓库版本与选择调查路径)

### 复用 CodeGraph 实现

设置 `DHUB_CODEGRAPH_ADAPTER=module:factory`，让适配器调用内网已有的 MDC Assistant CodeGraph 查询和索引读取模块。DHub 用索引 ID 和 Git SHA 核对绑定，并为图结果提供续读窗口。缺少匹配索引时，调查可继续用 Git 搜索和原文读取，并记录图覆盖缺口。 [内网接入步骤](docs/deployment/intranet-poc-handoff.md#固定仓库并复用-codegraph) · [数据源模块](dhub/sources/README.md)

## 内网验证与排查

用一个 Uvicorn 进程运行受控 PoC，访问控制由部署环境承担。分析和聊天共用有界队列和一条工作线程。`/api/health` 显示数据模式、网关模式和进程加载的资源版本。 [部署核对](docs/deployment/intranet-poc-handoff.md#部署版本与流式复测)

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

用 `pip check` 核对目标环境的依赖。调查或中文生成受限时，`partial` 运行保留可用结果。`failed` 时查看运行的 `error`、Trace 和服务端日志。来源异常可从 `skipped_pages`、仓库 `error` 和 `codegraph_reason` 定位。 [失败与部分完成](docs/deployment/intranet-poc-handoff.md#区分失败与部分完成)

分析数据库默认保存在 `.local/runs.sqlite3`，可用 `DHUB_DB_PATH` 分开保存演示和项目记录。用 `Ctrl+C` 停止服务。 [内网交接](docs/deployment/intranet-poc-handoff.md) · [测试入口](tests/README.md) · [文档索引](docs/README.md)
