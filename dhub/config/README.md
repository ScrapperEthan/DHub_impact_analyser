# Config

FastAPI 启动时调用 `Settings.from_env()` 读取应用配置。优先级从高到低为进程环境、项目根的 `.env`、站点 YAML、内置 YAML。模型字段优先使用 `DHUB_LLM_*`，然后读取对应的 `LLM_*`。 [配置入口](settings.py) · [内置默认值](settings.yaml)

## 运行模式与路径

`DHUB_DATA_MODE=demo` 使用合成资料，默认选择 `offline`。`project` 需要在线模型，默认选择 `openai_chat`，并按已配置的资料准备快照。设置 `DHUB_CONFIG_FILE` 可以加载站点 YAML，`llm` 段按字段合并。

| 设置 | 用途 |
| --- | --- |
| `DHUB_CONFLUENCE_MANIFEST` | Confluence Markdown 的页版本清单 |
| `DHUB_REPOS_FILE` | 仓库数组，每项有唯一的 `repo_id`、`path` 与可选的 `ref` |
| `DHUB_CODEGRAPH_ADAPTER` | 图适配器工厂，格式为 `module:factory` |
| `DHUB_DB_PATH` | SQLite 文件，默认为 `.local/runs.sqlite3` |
| `DHUB_RUN_TIMEOUT` / `run_timeout` | 从快照准备开始计时，默认 600 秒，范围为大于 0 至 3600 秒 |
| `DHUB_REPORT_RESERVED_SECONDS` / `report_reserved_seconds` | 在线英文评估和校验预留，默认 60 秒 |
| `DHUB_LOCALIZATION_RESERVED_SECONDS` / `localization_reserved_seconds` | 在线中文说明和收尾预留，默认 40 秒 |
| `DHUB_QUEUE_MAX_PENDING` / `queue_max_pending` | 单 worker 之外可等待的 Chat 和 Report 任务总数，默认 8，须为正整数 |
| `DHUB_QUEUE_WAIT_SECONDS` / `queue_wait_seconds` | 任务到达等待队列后可等待的秒数，默认 120，须为有限正数 |
| `DHUB_STREAM_HEARTBEAT_SECONDS` / `stream_heartbeat_seconds` | 两条流静默时的保活间隔，默认 12 秒，须为有限正数 |
| `DHUB_CODE_READ_MAX_CHARS` | `read_file` 单次源码窗口的默认及最大字符数，默认 10000，必须为正整数；同名站点 YAML 字段为 `code_read_max_chars` |

配置文件和资料文件的相对路径从 DHub 仓库根解析。仓库数组中单项的 `path` 从数组文件所在目录解析。`ref` 省略时使用 `HEAD`，调查会固定到解析出的提交。 [资料接入](../sources/README.md) · [环境变量示例](../../.env.example)

预留必须为有限正数。在线分析提交时按所选语言校验适用预留之和小于总时限，冲突时返回配置错误。默认英文留 540 秒准备与调查，中文留 500 秒准备与调查，英文评估截止在第 560 秒。提前完成即进入下一阶段。Chat 和离线 Demo 直接使用总时限。 [运行预算](../agents/README.md#预算与结束状态)

队列适用单进程，排队时间与 Agent 总时限分别计算。按内网负载确认队列数和等待时限，确保保活间隔短于代理最短空闲时限，并通过实际网络检查保活是否逐条到达。 [部署核对](../../docs/deployment/intranet-poc-handoff.md#部署版本与流式复测)

## 模型设置

[model.py](model.py) 定义 `LLMConfig`。`openai_chat` 需要 `BASE_URL` 和 `MODEL`。`local_responses` 需要 `MODEL`，地址默认 `http://127.0.0.1:4141/v1`。按网关填写 `API_KEY` 和 `REASONING_EFFORT`。单次模型请求的 `TIMEOUT` 默认为 60 秒，范围为大于 0 至 600 秒，实际超时同时受当前阶段截止限制。 [模型适配器](../llm/README.md)

`LLM_MAX_TOKENS` 是所有在线模型请求共用的单次输出上限，默认 **32768**。调查、Chat、英文评估和中文本地化都会发送此值。输入窗口与运行时限由各自的配置和模型能力决定。推理 Token 是否计入输出，以网关实际计量为准。

生效顺序为 `DHUB_LLM_MAX_TOKENS` → `LLM_MAX_TOKENS` → 站点 YAML `llm.max_tokens` → `LLMConfig` 默认。缺省和空值继续读取下一层，选中的值必须是正整数。旧部署中显式设置的 `6000` 仍然生效。部署时核实模型支持的输出额度和上下文窗口。 [更新内网输出额度](../../docs/deployment/intranet-poc-handoff.md#模型输出额度)

新增设置时更新 [读取逻辑](settings.py)、[默认值](settings.yaml) 和示例，并验证进程和站点的覆盖关系。`DHUB_CODE_READ_MAX_CHARS` 会在启动时载入；`read_file` 的工具 Schema 在每次运行注册时按该值生成，配置变更后重启服务即可生效，不支持运行中热更新。凭证从部署环境注入。 [内网配置](../../docs/deployment/intranet-poc-handoff.md)
