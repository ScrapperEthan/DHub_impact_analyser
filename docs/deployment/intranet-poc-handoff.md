# DHub PoC 内网交接

**给内网 OpenCode。** 先阅读 [Current Status](../current-status.md#2-内网联调状态)，确认已完成项和待验证项。保留现有 Confluence 导出、可用 LLM provider、网关配置与凭证注入；不要重复实现已完成的接入。V0 完整验收需绑定真实仓库和同一提交的 CodeGraph 索引，并用真实需求核对文档、图调查、源码证据和影响报告。若已接入，仅核实和补齐缺口。

## 合并本轮目录调整

交接文件包括 `dhub/`、`demo/`、`docs/`、`tests/`、`requirements.txt`、`README.md`、`AGENTS.md`、`.env.example` 和 `.gitignore`。在目标环境安装依赖、接入实际资料并注入凭证。

| 要找的实现 | 入口 |
| --- | --- |
| 模型可调用工具 | `dhub/tools/<工具名>.py`，如 [search_code.py](../../dhub/tools/search_code.py)、[codegraph_explore.py](../../dhub/tools/codegraph_explore.py) |
| 工具绑定与共用逻辑 | [Code 注册](../../dhub/tools/code.py) · [Domain 注册](../../dhub/tools/domain.py) · [工具辅助函数](../../dhub/tools/utils/) |
| Confluence 导出与快照加载 | [confluence.py](../../dhub/sources/confluence.py) · [documents.py](../../dhub/sources/documents.py) |
| 单次运行的数据和工具组装 | [sources/manager.py](../../dhub/sources/manager.py) |
| 模型实现与注册 | [llm/](../../dhub/llm/) · [PROVIDERS 与 create_client](../../dhub/llm/__init__.py) |
| 聊天、英文评估与中文终稿 | `dhub/prompts/` 随应用同步。Main 按调用阶段加载 Chat、英文评估或中文说明的提示词。 [加载顺序](../../dhub/prompts/README.md#v1-加载顺序) |
| 设置与默认值 | [settings.py](../../dhub/config/settings.py) · [settings.yaml](../../dhub/config/settings.yaml) |
| SQLite 和 Trace 回放 | [runs.py](../../dhub/store/runs.py) · [events.py](../../dhub/store/events.py) |

合并时把内网新增的 LLM provider 放入 `dhub/llm/`，在 `PROVIDERS` 中注册。Confluence 接入代码和导出配置合并到 [数据源目录](../../dhub/sources/README.md)，已有的独立 provider 通过原来的配置绑定。内网扩展若引用了迁移前的模块，请改用以下入口。

| 引用内容 | 当前 Python 模块 |
| --- | --- |
| `ConfluencePage`、`write_export` 和导出 CLI | `dhub.sources.confluence` |
| `BoundCodeGraphAdapter`、`CodeGraphIndex` 和 `CodeGraphResult` | `dhub.sources.codegraph` |
| `Knowledge` 与 `Repository` | `dhub.sources.documents` 与 `dhub.sources.repositories` |
| `SourceError`、资料路径检查与文本读取 | `dhub.sources.utils` |

Confluence 导出命令入口是 `python -m dhub.sources.confluence`。模型、配置和存储继续通过 `dhub.llm`、`dhub.config` 和 `dhub.store` 导入。

## Confluence 原文知识库

V0 原文知识库使用项目的 `data/confluence/`。导出器把页版本的 Markdown 存到 `pages/`，用同层的 `manifest.json` 作目录。每条目录记录用 `page_id` 加 `version` 唯一标识页面正文。 [原始需求](../specs/v0/poc-requirements.md#dhub-资料与决策基线) · [知识准备](../architecture/agent-spec.md#知识准备与检索) · [导出器](../../dhub/sources/confluence.py)

```text
data/confluence/
├── manifest.json            # 页版本目录，指向 pages 中的 Markdown
└── pages/
    ├── <编码文件名 A>.md     # Confluence 页正文
    └── <编码文件名 B>.md
```

逻辑目录沿用 Confluence 层级。用 `feature_drop` 表示 FD1–FD5，用 `ancestors` 保留从 Space 根到父页面的标题路径。例如 `Project Management → Core Product - FD2 → FD2 Requirements` 下的 `Decisioning Process`。Agent 可按 FD 或父页面过滤，再按 Markdown 标题定位章节。

| 目标收录范围 | 页面内容 |
| --- | --- |
| FD1–FD5 的 Requirements 与相关变更 | 业务需求、规则及适用范围、条件和例外、跨 FD 的变更、验收条件 |
| FD2 的 Decisioning Process | 六阶段、21 步的初始导航，以及各步的说明。如 P5 Step 18 的 Frequency Cap 与豁免条件 |
| Core Component Documentation 及相关设计页 | 组件职责、架构或设计说明、配置语义，以及用于核对规则的相关页面 |
| 页面链接与附件 | 保留链接、流程图和附件元数据。获准纳入检索的附件正文需要可读的 Markdown |

一份 Markdown 对应一个页面版本，保留原标题和子标题层级，以及各小节下的规则正文、表格、验收标准、适用条件和例外。目录记录还可带源 URL、更新时间、获准提供的更新人、链接及附件元数据。`list_documents` 用目录导航，`search_documents` 定位章节，`read_document` 读出可引用的原文窗口。

Decision Process Baseline、DHub System Overview 与 Glossary 的简版目前供 Agent 导航。调查规则和例外时回读 Confluence 原文，判断实现时核对固定提交的源码。 [共享背景](../../dhub/prompts/common.md) · [术语表](../../dhub/prompts/glossary.md)

### 主题 Wiki 目录设计

主题 Wiki 放在 `data/knowledge/wiki/`，用于按业务主题汇总术语、规则、例外和跨 FD 变化，帮助调查员找到对应的原始页面。目录预留如下。文件名用于说明后续组织方式。

```text
data/knowledge/wiki/
├── index.md                   # 主题目录和导航
└── topics/
    ├── eligibility.md
    ├── contact_policy.md
    ├── suppression_rules.md
    └── frequency_cap.md
```

主题页可包括业务概览、Decision Process 位置、规则与适用条件、例外、各 FD 变化、相关组件和待核实项。每条业务规则都要附原始 Confluence 的 `page_id`、`version`、章节定位和链接。报告引用以 `data/confluence/` 的版本化原文为依据，调查员通过 Wiki 找到线索后回读原文核实。

`data/` 在 `.gitignore` 中，这个目录不会随代码交接。需要时在内网 DHub 根目录创建 `data/knowledge/wiki/` 和 `topics/`。当前代码不读取 Wiki，空目录不影响运行。

本阶段预留目录，并优先验收原文导入、检索、读取和证据溯源。后续可评估用 **OKF Generate Skill** 辅助 OpenCode 把 Confluence 原文整理成主题页，核对规则和原文引用后再使用。Wiki 内容生成和专用检索工具属于后续评估项。 [知识路线图](../README.md#知识库分期)

## 确认现有 Confluence 导出可检索

内网已提供 `data/confluence/pages/` 和 `data/confluence/manifest`。`pages/` 中有编码文件名的 `.md` 和 `.html`。以 manifest 记录的页 ID、版本和路径关联资料，直接沿用编码文件名。检索正文使用 `.md`，HTML 与其一同保留供核对。

`DHUB_CONFLUENCE_MANIFEST` 或 YAML 的 `confluence_manifest` 填**实际清单文件**。如果 `data/confluence/manifest` 就是清单文件，可以直接指定它。若 `manifest` 是子目录、`pages/` 与它同级，当前 `Knowledge` 加载器可使用放在 `data/confluence/manifest.json` 的兼容清单。加载器从清单所在目录解析 `path`，要求正文路径位于该目录内。已有导出记录应保留版本、标题、FD、父层级和源链接。

兼容清单的最小示例使用现有的页信息和编码文件名。

```json
{
  "documents": [
    {
      "page_id": "<实际页面 ID>",
      "version": "<实际版本>",
      "title": "<实际标题>",
      "feature_drop": "<对应 FD>",
      "path": "pages/<现有编码文件名>.md"
    }
  ]
}
```

从项目根运行下面的预检。确认 `document_count` 与应纳入范围的页版本数一致。`skipped_count` 是跳过的清单行数，`skipped_pages` 列出前 50 行的 `row`、`page_id`、`version` 和 `reason`，例如文件不存在、路径越出清单目录、非 UTF-8、重复页版本或缺少字段。清单本身无法读取时，`error` 说明是文件不存在、不是文件还是 JSON 无效。再选一个已知规则，验证 `search_documents` 的命中能用 `page_id`、`version` 和 `section_id` 读回对应原文。

```sh
python -c "from dhub.config import Settings; from dhub.sources.documents import Knowledge; print(Knowledge(Settings.from_env().manifest_path).snapshot())"
```

## 固定仓库并复用 CodeGraph

1. 在 `data/repositories.json` 登记 `decision-engine-instant-decision-svc` 的实际 Git checkout 路径和 `dev`，或本地可用的 `origin/dev`。已有单仓库配置可直接核对。在该业务仓库中执行 `git rev-parse --verify 'dev^{commit}'` 取得准备调查的 SHA，使用远程跟踪分支时将 `dev` 换成 `origin/dev`。
2. 从内网当前版 **MDC Assistant 复用 CodeGraph 工具函数和底层查询、索引读取实现**。以实际版本的源码确定依赖边界，不接入或依赖 MDC Assistant 应用本身。DHub 项目适配器直接调用复用代码，工厂使用 `DHUB_CODEGRAPH_ADAPTER=module:factory` 或 YAML 的 `codegraph_adapter` 注册。 [适配契约](../../dhub/sources/codegraph.py)
3. 实现 `index_info(repo_id, deadline=...)`，返回 `CodeGraphIndex`，提供索引实际对应的 `commit_sha`、稳定的 `index_id`、`provider` 和提供方已知的语言覆盖。SHA 应来自索引构建记录，并与第 1 步的 Git SHA 核对。
4. 实现 `explore(repo_id=..., index=..., query=..., deadline=...)`。将同一索引和剩余时间传给底层操作，返回带实际索引绑定的 `CodeGraphResult`。已有文本用 `content` 保留，结构化关系用 `results`，并传递实际 `status`、`truncated` 和 `warnings`。DHub 对同次运行的结果分页，且会验证图查询前后的索引身份。 [图工具和分页](../contracts/expected-tools.md#34-codegraph_explore)

站点配置可存为 `data/dhub.yaml`，用 `DHUB_CONFIG_FILE=data/dhub.yaml` 加载。以下示例沿用内网已验证的 `DHUB_LLM_*` 或 `LLM_*` 设置。

```yaml
data_mode: project
confluence_manifest: data/confluence/manifest.json
repositories_file: data/repositories.json
codegraph_adapter: intranet_codegraph:create_adapter
llm:
  max_tokens: 32768
```

每次分析或聊天都会调用一次工厂并读取索引信息。快照中的 `codegraph_reason` 区分以下情况，`codegraph_error` 给出简短原因，服务端日志保留完整异常。

| `codegraph_reason` | 含义与处理 |
| --- | --- |
| `codegraph_not_configured` | 未设置 `DHUB_CODEGRAPH_ADAPTER` |
| `codegraph_adapter_invalid` | 配置不是 `module:factory` 格式 |
| `codegraph_adapter_load_failed` | 无法导入模块或找不到工厂，检查 `PYTHONPATH`、模块名和依赖 |
| `codegraph_adapter_init_failed` | 工厂调用失败，检查索引路径、配置和凭证注入 |
| `codegraph_index_unavailable` | `index_info` 抛出异常 |
| `codegraph_unavailable` | `index_info` 返回空，适配器没有该仓库的索引 |
| `codegraph_invalid_index`、`codegraph_timeout` | 索引信息缺少 SHA 或 ID，或查询超时 |
| `codegraph_stale`（`codegraph_status` 为 `stale`） | 索引 SHA 与固定提交不同 |

如目标清单或适配器位置不同，填实际路径与工厂。同名变量以进程环境优先于 `.env`。应用配置优先读取这些环境变量，再读取站点 YAML 和内置 YAML。模型设置中 `DHUB_LLM_*` 优先于相应的 `LLM_*`。相对路径以 DHub 项目根为基准，仓库 JSON 内的路径以该 JSON 所在目录为基准。

### 模型输出额度

`DHUB_LLM_MAX_TOKENS` 和 `LLM_MAX_TOKENS` 控制所有在线调用的单次输出上限，包括调查、Chat、英文评估和本地化。核实模型的 max output、context window 及 Reasoning 计量。两个内置适配器分别发送 `max_tokens` 与 `max_output_tokens`。如果内网另有协议适配，核对该适配器发送字段、实际限额和 usage。

部署默认值为 32768。检查进程环境、`.env` 和站点 YAML，把实际生效的旧 `6000` 修改为 `32768`，或移除同层和下层的旧覆盖以使用默认值。`DHUB_LLM_MAX_TOKENS` 优先于 `LLM_MAX_TOKENS`，二者优先于 YAML。网关拒绝该额度时，依据其支持范围设置明确的合法值，记录实际发送值和拒绝原因。 [额度优先级](../../dhub/config/README.md#模型设置)

重启后用原跨渠道频控需求比较有效的 6000 与 32768。在同一资料快照与模型条件下运行英文和中文版本。保存部署 Git SHA、`run_id`、provider/model、请求额度、各次 `llm.finished` 中的 input/output/total/reasoning、结束原因和阶段耗时。网关未给出的项标记不可用。记录 Canonical Assessment、中文终稿状态和关键证据，并由业务及开发核对。 [DHUB-005 内网验收](../ledger/2026-12-08-output-token-limit-evidence-handoff.md#6-验收实施者回填实际结果)

## 跑一次完整 PoC 并记录结果

1. 在当前 Python 环境运行 `python -m pip check` 和 `python -m unittest discover -s tests -v`。启动 `python -m uvicorn dhub.app:app --host 127.0.0.1 --port 8000`，确认 `/api/health` 的 `data_mode` 为 `project`、`chat_mode` 为 `online`，然后从实际调查 Trace 核对内网 provider 的工具调用。
2. 用一个已知 Python 函数核对图的定义、已知调用方或调用链。查看本次 `source_snapshot` 中图和源码的 SHA、索引 ID、覆盖状态。用 `read_file` 核对图返回的关键调用位置。脚本和配置可用 Git 工具查证。
3. 在桌面页面用一条真实、经业务方或开发核对的需求运行 **Run Analysis**。选择同时涉及文档规则和代码调用关系的案例，例如 Mandatory Outbound Campaign 的频控豁免。核对 Domain 读到实际页版本，Code 调用真实 CodeGraph 并读到相同提交的源码，Main 引用对应 Evidence 形成报告。若文档与代码不同，报告应说明差异并引用两侧证据。用同一需求在 Chat 追问一个影响点，核对回复能否直接回答追问，以及报告与回复是否写清适用条件和证据缺口。
4. 保存 `run_id`、页版本、Git SHA、索引 ID 和已核实的结论。服务端控制台按 `DHUB_LOG_LEVEL`（默认 `INFO`）输出知识快照、仓库固定、CodeGraph 加载和索引查询、每次 LLM 调用的耗时，网关返回 usage 时附带 Token 数，运行结束时输出总耗时、调用次数和 Token 合计。刷新页面或调用 `GET /api/runs/{run_id}` 和 `GET /api/runs/{run_id}/events?after_seq=0` 核对回放。再测一次索引不可用或 SHA 不匹配，确认 Git 调查能继续且报告显示缺口。

### 部署版本与流式复测

1. 从目标 checkout 重启单进程 Uvicorn。确认旧进程已退出、代理指向此次进程，记录该 checkout 的 Git SHA、服务端启动时间和 `GET /api/health` 返回的 `asset_build`。
2. 在桌面 Chrome 打开 DevTools 的 Network，启用 **Disable cache** 后刷新原页面。页面的 `dhub-asset-build` 元数据、CSS、JS、ES module 和 Chat 图表的 iframe/脚本应使用相同指纹。刷新保留 Chat 所在 origin 和 profile 的站点存储。若需复现旧页面或对比版本，先记录旧页的指纹、首个 Console 错误和资源状态。
3. 代理将 `/assets/{asset_build}/` 路由到本版应用或对应的不可变资源。入口 HTML 应可重新验证，API 和 NDJSON 流绕过缓存。对 Chat 和 Report 的流关闭响应缓冲和会延迟小块输出的压缩/转换。以实际代理的最短空闲时限设置更短的 `DHUB_STREAM_HEARTBEAT_SECONDS`。默认间隔 12 秒。使用有静默间隔的运行核对多条心跳在响应结束前逐条到达，例如用 `curl -N` 或浏览器流读取时间戳。分别记录代理空闲与总连接限制、给模型的单次超时和 Agent 总时限。
4. 记录 Chat 最后到达的帧和 `X-DHub-Request-ID`，用同一 ID 对照队列、模型往返和终态日志。Report 检查 POST 是否出现、HTTP 状态和 `run_id`。202 之后对照 `queued`、`run.started`、`run.finalizing` 和终态。断线重连继续读取同一 `run_id`，核对排队与执行时长。测试 Chat 在运行中断开之后 Report 的等待；同时用真实负载确认队列容量和等待配置是否合适。
5. 核对 SQLite 文件与 WAL 路径的写权限、磁盘余量及重启恢复。用相同协议、主机、端口和浏览器 profile 验证原 Chat 会话、存储权限及配额。浏览器本地保留问题、答复与受限调查摘要，内网需确认这类字段的留存许可。诊断保留 ID、状态、摘要和时长等必要元数据即可。

[DHUB-004 内网证据与复测](../ledger/2026-12-08-chat-report-failure-diagnostics.md#7-内网复测所需最小证据) · [接口与浏览器历史](../contracts/api-ui-trace.md#聊天长度与浏览器历史)

### 区分失败与部分完成

- `partial` 可来自正式报告仍有调查缺口、中文生成失败或仅完成取证。先看 `report_status`，再结合 `investigation_status`、`localization_status` 和 `open_questions` 判断可用范围。
- `failed` 时检查运行的 `error`、`phase.issue` 和 `llm.finished`。这些记录含阶段、实际预算、错误类别和脱敏原因。正式报告生成失败时，已登记的证据可按 `evidence_only` 保存并回放。
- 工具失败在 Trace 行内显示错误码，展开可看原因。同样的 `error`、`message` 和恢复提示会返回给调查员，派单结果中的 `tool_errors` 让 Main 判断重试、改查或记录缺口。
- Git 失败保留 Git 自己的说明，例如 `Git said: fatal: detected dubious ownership`。服务账号与仓库属主不同时，按提示设置 `safe.directory`。

检查站点 YAML、`.env` 和进程变量中实际生效的时限。在线默认总时限 600 秒、英文预留 60 秒、中文额外预留 40 秒，单次模型调用默认 60 秒。旧站点可能显式设置了较短值。使用同一跨渠道频控样例复验英文、中文及短预算收尾。 [配置优先级](../../dhub/config/README.md) · [V1 阶段验收](../validation/v1-acceptance.md#阶段预算与降级交付)

V0 完整证据链验收的标志是一份使用**内网实际 Confluence、LLM、Git 提交和复用版 CodeGraph** 生成的可回放影响报告，且关键结论能定位到真实文档和源码。验收后更新 [Current Status](../current-status.md)，不要将单次报告生成成功等同于完整证据链验收。用 [PoC 验收](../validation/v0-acceptance.md#项目资料上的评估) 扩展真实案例覆盖。
