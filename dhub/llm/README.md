# LLM

网关适配器把 `AgentRuntime` 的消息和工具定义转换为 provider 请求，并用 `ChatResult` 返回回复、工具调用和用量。运行时负责真正执行工具和维护对话轮次。

| 入口 | 职责 |
| --- | --- |
| [types.py](types.py) | 定义 `ChatClient.chat()`、`ChatResult` 和 `LLMError` |
| [http.py](http.py) | 校验地址，发送请求，提取 HTTP 状态、网关错误或连接异常，遮盖错误中的 API key |
| [openai_chat.py](openai_chat.py) | 发送 Chat Completions 请求，标准化工具 ID 和参数。`MAX_TOKENS` 传给 `max_tokens`，推理设置传给 `reasoning_effort` |
| [local_responses.py](local_responses.py) | 发送 Responses 请求，把工具返回转为 `function_call_output`，保留多轮调用、reasoning 项与 `call_id`。`MAX_TOKENS` 传给 `max_output_tokens`，推理设置传给 `reasoning.effort` |
| [__init__.py](__init__.py) | 用 `PROVIDERS` 和 `create_client()` 选择在线客户端 |

## 接线与排查

两种适配器都接受带版本路径的根地址或完整协议端点。远程 Responses 需要 HTTPS、API key 和 `LLM_ALLOW_NONLOOPBACK=true`，可以用 `SSL_CERT_FILE` 指定企业 CA。Responses 发送 `store: false`，使用直连。Chat Completions 遵循 HTTPX 的环境代理设置。 [模型配置](../config/README.md)

应用的 NDJSON 流由 FastAPI 根据调查事件生成。网关适配器逐次等待完整模型结果，Runtime 按单次配置与当前阶段的较短时限传递请求超时，并丢弃过期返回。两种适配器在 provider 标记达到输出 Token 上限时返回截断标志和可用用量。网关诊断保存 HTTP 状态或异常类别与简短说明，排除可能回显请求的原始响应正文。 [API 与 Trace](../../docs/contracts/api-ui-trace.md)

新增 provider 时，在独立文件实现客户端接口并加入 `PROVIDERS`。用模拟网关核对正常回复、原生工具调用往返、用量和错误，再核对真实网关支持的模型 ID 与工具协议。 [网关测试](../../tests/README.md)
