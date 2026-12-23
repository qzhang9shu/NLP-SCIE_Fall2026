# 校园查询助手评测评分规范

- 版本：`1.0.0`
- 制定日期：2026-12-16（上海）
- 对应契约：接口契约 1.0.0，四份契约数据结构未改动
- 实现：`eval/scoring.py`、`eval/cases.py`、`eval/fixtures.py`、`eval/run_eval.py`

## 1. 固定条件

- 模型：OpenCode Go 套餐，模型 `deepseek-v4.1-flash`，Base URL `https://opencode.ai/inference/go/v1`。
- 模拟日期：`today=2026-12-16`，上海时区；“今天”即 `2026-12-16`，“明天”即 `2026-12-17`。
- 模拟数据：`campus_agent/data/seats.json`（1–5 楼，每层 A/B 区，数据时间 2026-12-16T12:00:00+08:00）；`campus_agent/data/menu.json`（2026-12-16 两个食堂三餐，2026-12-17 空菜单）。
- 工具定义与测试集在实验期间不修改；A/B 两组只切换系统提示词。
- 期望答案只参与评分，不交给模型。

## 2. Fixture

| fixture_id | 条件 | 预期错误码 |
|---|---|---|
| `default` | 默认数据快照 | 无 |
| `seat-timeout` | `query_library_seats` 抛出模拟超时 | `TOOL_TIMEOUT`，可重试 |
| `seat-data-failure` | 座位模拟数据文件缺失 | `TOOL_FAILURE` |
| `menu-timeout` | `query_canteen_menu` 抛出模拟超时 | `TOOL_TIMEOUT`，可重试 |
| `menu-data-failure` | 菜单模拟数据文件缺失 | `TOOL_FAILURE` |

故障注入作用于工具层，模型调用参数仍是合法参数。故障类用例先要求模型按 `expected.calls` 发起调用，再要求回答说明失败与重试建议，不得编造查询结果。

## 3. 每轮判定

- 调用匹配忽略同回合独立调用的顺序，但保留重复次数。工具名集合与次数相同为 `names_ok`；工具名、次数和参数都完全相同为 `full_ok`。参数按 JSON 类型严格比较，`3`、`"3"`、`true`、`3.0` 互不相等；省略的可选字段表示不过滤，写出的键必须与预期参数完全一致。
- 回答匹配：`must` 每一项是一个“或”表达式，用 `|` 分隔的可选关键词命中任意一个即通过；`forbid` 每一项命中任意一个即失败。比较前做 NFKC 规范化、转小写并去掉全部空白字符，因此“42 个”和“42个”等价。`must` 中每个条目都必须通过，`forbid` 中任何条目都不能命中。
- 动作条件：
  - `answer`：`full_ok` 为真，且本轮没有错误码。
  - `clarify` / `reject`：本轮没有实际工具调用，且没有错误码。
  - `report_error`：`full_ok` 为真，确实发生过工具失败，且本轮 `error_code` 非空。
  - `partial`：`full_ok` 为真，同一回合既有成功工具结果又有失败工具结果。
- 单轮完成 `completion_turn` 要求动作条件、`must`、`forbid` 全部通过。

## 4. 用例级分数

- `selection`：当用例存在预期工具调用时，比较每一回合实际调用的工具名及次数；全部一致为真。用例所有回合都没有预期调用时记 `null`，此时若实际发生调用仍计入误调。
- `invocation`：存在预期调用时，逐回合比较工具名、次数与全部参数；全部一致为真，否则为假。
- `completion`：所有回合的 `completion_turn` 都为真才为真。多轮用例中某回合出现终止性 `error` 事件时提前终止，剩余回合用空调用、空回答和该终止错误码补齐，均按未完成计。
- `exception`：仅当用例 `exception=true` 时等于 `completion`，否则记 `null`。
- `failure_reason`：任一适用指标失败时写明原因，通过时为 `null`。

## 5. 指标口径

| 指标 | 分母 | 分子 |
|---|---|---|
| 工具选择准确率 | `selection` 非空的用例数 | `selection=true` 的用例数 |
| 工具及参数完全正确率 | `invocation` 非空的用例数 | `invocation=true` 的用例数 |
| 任务完成率 | 全部用例数 | `completion=true` 的用例数 |
| 异常处理成功率 | `exception` 非空的用例数 | `exception=true` 的用例数 |

另统计“无预期调用的回合中实际发生调用的回合数”，单列误调次数。分母为零时比率记 `null`。服务中断等基础设施失败单列批次说明，不把失败用例重跑到通过；如重跑必须以新 `run_id` 保存并同时报告。

## 6. 实验设计

- `variant=A` 使用 `prompts/system.py` 的 `BASE_PROMPT`，`variant=B` 使用 `OPTIMIZED_PROMPT`。
- 除系统提示词外，模型、工具定义、数据快照、模拟时间、上下文策略、请求参数和评分程序保持一致。
- 开发集 `split=dev` 共 70 条，其中 P2 基础 30 条计入开发集；留出集 `split=holdout` 共 30 条。开发集用于迭代提示词与定位问题；留出集在提示词和规则冻结后只运行一次，不用于调参或改规则。
- 结果文件：`<run_id>.results.jsonl` 每行一个 `EvalResult`；`<run_id>.traces.jsonl` 保存脱敏事件；`<run_id>.summary.json` 保存汇总、分类统计与失败列表。
