# API

[app.py](../app.py) 启动时建立本进程共用的服务：配置、SQLite `RunStore`、有界任务队列和静态资源版本。随后注册异常处理，再按 [`ROUTERS`](__init__.py) 的顺序挂载本目录的路由。每个功能一个模块。路由负责校验、入队和响应，排队后的工作由同模块的 `execute_*()` 完成，这些函数不读取 HTTP 请求。

| 文件 | 职责 |
| --- | --- |
| [pages.py](pages.py) | 分析页、聊天页、带版本的静态资源，以及页面启动时读取的 `/api/health` |
| [chat.py](chat.py) | `ChatRequest`、`/api/chat` 和 `/api/chat/stream`、排队提交、`execute_chat()` 及模型错误到 `chat.error` 的映射 |
| [runs.py](runs.py) | `RunRequest`、提交分析、历史列表、快照、事件分页和 NDJSON 回放，`execute_run()` 及终态写入重试 |
| [deps.py](deps.py) | 从 `app.state` 取服务的类型化依赖 `ConfigDep`、`StoreDep`、`QueueDep`、`AssetsDep`，以及页面版本检查 |
| [errors.py](errors.py) | 诊断响应头、队列拒绝，以及全局的请求校验和存储错误处理 |
| [streaming.py](streaming.py) | NDJSON 事件行和流式响应头 |

## 新增或修改接口

1. 已有功能的接口加到对应模块。新功能新建模块，定义 `router = APIRouter()`，再加入 `ROUTERS`。
2. 路由通过依赖取服务，例如 `store: StoreDep`。需要新的进程级服务时，在 `create_app()` 的 lifespan 中创建并放入 `app.state`，再在 `deps.py` 加对应依赖。测试可用 `app.dependency_overrides` 替换任一服务。
3. 错误响应用 `diagnostic_headers()` 带上错误码和类别，前端按这两个头显示诊断。`chat.py` 中的路由接收客户端 `request_id`，请求校验失败时回显该 ID，新增的 Chat 路由自动适用。
4. 排队执行的函数只接收配置、存储和请求参数。查询快照和回放时，`get_run()` 与 `replay_events()` 仍用进程内队列的 `is_active()` 判断运行是否还在执行。改成多 worker 或独立任务进程时，要同时替换这一判断。
5. 同步 [API 契约](../../docs/contracts/api-ui-trace.md)，并在测试中覆盖状态码、诊断头和流的终态事件。 [测试入口](../../tests/README.md)

接口日志使用 `dhub.api.chat`、`dhub.api.runs` 和 `dhub.api.errors` 三个 logger，控制台格式中的 `%(name)s` 显示这些名字。排查单次请求时按 `[task_id]` 或 `X-DHub-Request-ID` 关联。
