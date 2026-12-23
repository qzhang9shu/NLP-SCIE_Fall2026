# P1 模型适配与可靠性记录

- 日期：2026-12-16（上海）
- 契约版本：1.0.0（四份数据结构未改动）
- 范围：模型适配层、自定义兼容入口、连接与工具检测、多轮上下文、超时与轮次上限

## 适配层

- `campus_agent/providers/credentials.py`：`ModelConfig` 用 `provider / base_url / model / api_key / timeout_s / temperature / max_tokens` 描述一次调用配置；密钥字段不进入 repr。环境变量优先于项目 `.env`。
- `campus_agent/providers/presets.py`：OpenCode Go、DeepSeek 官方、OpenAI、通义千问、硅基流动、智谱 GLM、火山引擎方舟、OpenRouter、Ollama、自定义入口 10 个模板。仅 OpenCode Go 标记 `verified=true, verified_at=2026-12-16`。
- `campus_agent/providers/protocol.py`：OpenAI Chat Completions 兼容客户端；仅 HTTPS，或回环地址的 HTTP；拒绝带账号、查询串和片段的 URL；只在 OpenCode Go 地址注入 `x-opencode-session`；保留 `reasoning_content` 回传；区分 AUTH / RATE_LIMIT / MODEL_TIMEOUT / MODEL_UNAVAILABLE / MODEL_PROTOCOL；无自动重试。
- `campus_agent/providers/checks.py`：连接测试只发最小对话请求；工具调用测试走真实 `run_turn`，核验工具选择、参数、模拟工具结果和最终回答。
- 环境变量密钥只在该预设的规范地址上生效：`env_key_for(provider, base_url)` 对非规范地址返回空，避免切换地址时错误复用其他服务商的密钥。

## 验证结果

- `tests/test_providers.py`：8 passed。
  - 本地 OpenAI 兼容 mock 服务端完成完整 Function Calling 流程，校验 Authorization、请求路径、工具声明和 tool 消息配对。
  - 连接测试覆盖成功、401、429、500、非法 JSON 和超时；断言异常分类与 retryable。
  - 工具调用检测覆盖成功与模型未选择工具。
  - 解析层覆盖 OpenCode Go `reasoning` 与 `reasoning_content`、重复 ID、非法参数 JSON、非法结构。
  - 地址校验拒绝非 HTTPS 非回环地址及带账号/查询的地址。
  - 环境变量密钥按预设规范地址隔离。
  - 模型列表拉取与 mock 服务端 `GET /v1/models` 解析。
- 离线集成测试 `tests/integration/test_offline_agent.py` 新增：
  - 复合查询中一条工具超时、另一条成功时保留成功结果并在回答中体现。
  - `prompt_variant=A/B` 只改变系统提示词，非法版本拒绝。
- 真实 OpenCode Go 多轮验证：`logs/p1_events.jsonl`（已忽略），`run_id` 级联日志——
  - 第一问“图书馆三楼还有空位吗？”→ `query_library_seats({"floor": 3})` → 空余 42，回答正确；
  - 追问“那二楼呢？”→ `query_library_seats({"floor": 2})` → 空余 68，回答正确；
  - 同一 `trace_id=3d7fc428-080c-42a1-9a98-307a71474876`，`seq` 1–8 连续。
- 自定义兼容入口通过本地 mock 服务端验证完整链路；其他厂商模板没有可用密钥，未宣称实测，仅 OpenCode Go 为实测模型。

## 未覆盖与说明

- 跨厂商真实调用因没有其他厂商 API Key 未进行；界面和预设保留模板状态。
- 自定义入口的“测试工具调用”同样使用真实 `run_turn` 链路，可用本地兼容服务离线验证。
