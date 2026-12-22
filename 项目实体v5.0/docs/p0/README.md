# P0 验证记录

- 日期：2026-12-16（上海）
- 契约版本：1.0.0
- 解释器：`D:\自然语言处理项目\项目实体v5.0\.venv\Scripts\python.exe`，Python 3.12.10
- 依赖版本：pydantic 2.14.4、pytest 9.2.0

## 自动测试摘要

| 测试范围 | 命令 | 结果 |
|---|---|---:|
| 图书馆座位工具 D01 | `.venv\Scripts\python -m pytest -q tests/test_seats.py` | 29 passed |
| 食堂菜单工具 D02 | `.venv\Scripts\python -m pytest -q tests/test_menu.py` | 26 passed |
| 事件校验、脱敏与回放 D03 | `.venv\Scripts\python -m pytest -q tests/test_trace.py` | 29 passed |
| 离线集成 D03 | `.venv\Scripts\python -m pytest -q tests/integration/test_offline_agent.py` | 8 passed |
| 全量 | `.venv\Scripts\python -m pytest -q` | **92 passed** |

离线集成覆盖：`UNKNOWN_TOOL`、`TOOL_TIMEOUT`、工具参数错误 `INVALID_ARGS`、同响应重复 `call_id` 触发 `MODEL_PROTOCOL` 且不执行调用、连续 5 次模型请求后 `TURN_LIMIT` 且不发第 6 次请求、同回合多个调用按 `call_id` 配对、多轮复用同一 `trace_id` 且 `seq` 连续、日志中不出现注入的敏感值。

## 真实模型运行记录

- 记录文件：`logs/events.jsonl`，已由 `.gitignore` 忽略。共 2 条 trace，每条 4 个事件，依次为 `user_input`、`tool_call`、`tool_result`、`final_answer`。
- 回放命令：`.venv\Scripts\python cli.py --replay logs\events.jsonl`，校验并回放 8 条事件通过。
- 实际模型请求：每次运行 2 次，共 4 次；工具调用 2 次。敏感信息检查：记录中无 `sk-`、`Bearer`、`OPENCODE` 字样，密钥未写入仓库。

### 记录一：三楼还有空位吗

- `trace_id`：`75ccdf6d-4401-49fc-b298-6d89a2b2cd5f`
- 工具调用：`query_library_seats({"floor": 3})`，`call_id` 为 `call_c416d917d39040f2b6f09443`
- 工具返回：`ok=true`，总数 240、已占用 198、空余 42；A 区空余 18，B 区空余 24
- 最终回答：图书馆三楼还有空位，共 42 个：A 区 18 个，B 区 24 个。以上是模拟快照数据（截至 2026-12-16 12:00）。
- 耗时：`tool_call` 2515ms，`tool_result` 2547ms，`final_answer` 4937ms

### 记录二：今天一食堂午餐有什么

- `trace_id`：`ea17305a-0988-478c-87b1-46f23b32b4f1`
- 工具调用：`query_canteen_menu({"date": "2026-12-16", "canteen": "一食堂", "meal": "午餐"})`，`call_id` 为 `call_fd5aa7679dd24e02b61639cb`
- 工具返回：`ok=true`，一食堂午餐菜品为番茄炒蛋、青菜
- 最终回答：今天（2026-12-16）一食堂午餐的模拟菜单是：番茄炒蛋、青菜。
- 耗时：`tool_call` 2906ms，`tool_result` 2922ms，`final_answer` 8016ms

两条记录中的工具参数、返回数据和回答与预期一致，`replay_events` 逐条通过契约校验。
