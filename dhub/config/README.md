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
| `DHUB_RUN_TIMEOUT` | 单次请求的运行时限，默认 300 秒，可配更短值 |
| `DHUB_CODE_READ_MAX_CHARS` | `read_file` 单次源码窗口的默认及最大字符数，默认 10000，必须为正整数；同名站点 YAML 字段为 `code_read_max_chars` |

配置文件和资料文件的相对路径从 DHub 仓库根解析。仓库数组中单项的 `path` 从数组文件所在目录解析。`ref` 省略时使用 `HEAD`，调查会固定到解析出的提交。 [资料接入](../sources/README.md) · [环境变量示例](../../.env.example)

## 模型设置

[model.py](model.py) 定义 `LLMConfig`。`openai_chat` 需要 `BASE_URL` 和 `MODEL`。`local_responses` 需要 `MODEL`，地址默认 `http://127.0.0.1:4141/v1`。根据实际网关填写 `API_KEY`、`REASONING_EFFORT` 和 `MAX_TOKENS`。单次模型请求的 `TIMEOUT` 默认为 40 秒，还受本次运行剩余时间约束。网关协议和远程 Responses 的连接条件见 [模型适配器](../llm/README.md)。

新增设置时更新 [读取逻辑](settings.py)、[默认值](settings.yaml) 和示例，并验证进程和站点的覆盖关系。`DHUB_CODE_READ_MAX_CHARS` 会在启动时载入；`read_file` 的工具 Schema 在每次运行注册时按该值生成，配置变更后重启服务即可生效，不支持运行中热更新。凭证从部署环境注入。 [内网配置](../../docs/deployment/intranet-poc-handoff.md)
