# P3 Web 演示记录

- 日期：2026-12-16（上海）
- 契约：1.0.0
- 后端：FastAPI + 同步 SSE；前端：React 18 + TypeScript + Vite
- 构建产物：`web/dist/`；FastAPI 直接托管
- 页面：智能查询、执行详情、模型配置、评测中心

## 页面与交互

- 智能查询：Session 内新建/切换/删除对话；SSE 逐条推送真实事件；聊天区显示回答、座位区域余位卡、菜单卡；右侧实时显示执行过程。模型配置下拉可切换，缺少密钥时提示前往配置。
- 执行详情：读取已脱敏事件 JSONL 并按 trace 回放，显示事件类型、顺序、调用 ID、耗时与原始事件 JSON；不展示内部推理。
- 模型配置：服务商预设选择；Base URL、模型、API Key、超时、Temperature、最大输出长度；支持向兼容接口获取模型列表并点击填入，失败时可手动填写；显示每个配置是否已验证、密钥来源；密钥输入框保存后清空；只返回 `has_key/key_source`。切换接口地址且未重新输入密钥时不沿用旧配置的密钥。
- 评测中心：开发集/留出集 × A/B 四格矩阵；未运行的格显示“未运行”；逐项显示分子、分母、百分比；分类指标与失败用例；来自 `eval/results/*.summary.json` 的真实结果。

## 后端与安全

- API：`/api/presets`、`/api/configs`、`/api/configs/models`、`/api/configs/test-connection`、`/api/configs/test-tools`、`/api/conversations`、`/api/conversations/{id}/messages`、`/api/traces`、`/api/evaluation/summaries`。
- 浏览器会话通过 HttpOnly cookie 隔离；配置和密钥保存在当前进程会话内存，不写盘；`.env` / 环境变量可作为服务端默认密钥；输出配置列表不返回 `api_key` 字段。
- SSE 使用 POST + `text/event-stream` 推送实际 `trace` 事件、`end` 与 `error`；断开客户端不会中断服务端本次回答和记录。
- 前端静态资源由后端直接托管，无跨域请求；错误接口返回结构化 `detail`，非法请求不会回显敏感输入。

## 验证结果

- `tests/test_api.py`：7 passed。覆盖预置列表、默认配置、密钥不回显、跨地址不沿用密钥、模型列表、连接/工具检测、非法地址与类型校验、SSE 事件、对话持久化、错误码与 404/400。
- `tests/test_providers.py`：8 passed；`tests/test_eval.py`：23 passed。
- Playwright + 本机 Chrome 无头端到端：
  - 使用真实 OpenCode Go 配置完成提问，SSE 逐事件到达，座位卡、执行过程和回答与真实返回一致，浏览器 console 无错误。
  - 自定义兼容配置完整流程：新增配置 → 填写 Base URL/模型/API Key → 测试连接通过 → 测试工具调用通过 → 保存后密钥输入框清空 → 在对话页切换该配置并提问 → 得到模拟工具结果；事件日志中未出现测试密钥。
- 截图位于 `docs/p3/screenshots/`：
  - `01-chat-welcome.png`
  - `02-chat-answer.png`
  - `03-trace-detail.png`
  - `04-settings.png`
  - `05-settings-test.png`
  - `06-evaluation.png`
  - `07-settings-custom.png`
  - `08-custom-config-chat.png`
- 真实 OpenCode Go 提问耗时：约 13–33 秒；本地 mock 兼容接口连接测试 3–24 毫秒。耗时随模型服务波动，不作为性能承诺。
