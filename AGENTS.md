# DHub Impact Analyser

## 代码导航与目录约定

- 修改前读 [dhub/README.md](dhub/README.md) 和目标核心模块的 README。存在 `.codegraph/` 索引时优先用 CodeGraph 定位代码，建立新索引由用户决定。
- `dhub/` 顶层用于应用入口 `app.py`、分析入口 `analyzer.py` 和包初始化。功能实现按职责放入对应目录。
- `api/` 按功能放 HTTP 路由，共用的依赖、诊断错误和 NDJSON 流也在这里。`app.py` 只建立服务并挂载路由。
- `agents/` 管理 Agent、调查计划和共享运行时。`prompts/` 存放提示词，`reports/` 维护报告结构和证据引用校验。
- `sources/` 管理 Confluence、Markdown、固定 Git 提交和 CodeGraph。资料工具依赖来源后端。`sources/manager.py` 在单次运行中组装资料快照和工具，是两者的组合入口。
- 一个模型工具对应 `tools/<工具名>.py`。在所属工具集中注册，通用资料路径、读取和匹配逻辑放在 `sources/utils.py`，工具专用验证和包装放在 `tools/utils/`。
- 模型适配、应用配置和 SQLite 记录分别在 `llm/`、`config/` 和 `store/`。新增 provider 或配置时沿用现有注册和加载入口。
- 以当前代码、配置和测试核实现有行为。变更职责、入口或工具契约时，同步模块 README 与相关的 `docs/` 说明，保持内网交接可按当前路径执行。
- 开始接手或联调前查看 [docs/current-status.md](docs/current-status.md)。功能实现、测试结果或内网进度变化时同步更新该文件，区分本地实现、测试通过、内网验证和待确认；其他文档引用该入口，不重复维护动态进度。

## 文档与问题台账

- 测试发现、缺陷、故障复盘和待实施修复统一记录在 [docs/ledger/](docs/ledger/README.md)，按 `YYYY-MM-DD-short-topic.md` 命名、分配唯一 DHUB ID，并维护索引、状态和验收结果；同一事项更新原文件，不另建重复版本。
- `docs/specs/` 存放版本化正式规格，`docs/validation/` 存放可重复使用的验收标准，`docs/current-status.md` 存放总体进度。修复生效后同步正式契约和模块 README；Ledger 保留问题历史，不作为永久规范的替代。
- `docs/architecture/` 存放共享架构与工作流，`docs/contracts/` 存放工具/API/Trace 契约，`docs/domain/` 存放业务背景，`docs/deployment/` 存放部署与内网交接，`docs/diagrams/` 存放图。根目录只保留 README 与 current-status；迁移指引是临时兼容文件。新增文档前先判断能否更新现有文档，并维护 [文档导航](docs/README.md) 与相对链接。

## 前端范围

DHub Impact Analyser 只面向桌面浏览器。前端实现、视觉检查和验收均使用桌面浏览器尺寸。

## 验证

按 [tests/README.md](tests/README.md) 运行对应测试。重构共用入口后，核对工具接口、离线演示、模拟网关调用和回放。
