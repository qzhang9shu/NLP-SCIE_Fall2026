# P4 正式实验记录

- 日期：2026-12-16（上海）
- 模型：OpenCode Go，`deepseek-v4.1-flash`
- 评分规范：`1.0.0`
- 开发集：`eval/cases/dev.jsonl`，70 条，含 P2 基础 30 条
- 留出集：`eval/cases/holdout.jsonl`，30 条，独立于开发集
- 分类合计：座位 20、菜单 20、口语或模糊表达 15、多轮追问 15、复合查询 10、参数异常或工具故障 10、无关问题及能力边界 10
- 固定条件：工具定义、数据快照、模拟日期 `2026-12-16`、上下文策略、超时、评分程序均相同；仅系统提示词不同
- A/B 提示词：A 为 `BASE_PROMPT`，B 为 `OPTIMIZED_PROMPT`，见 `campus_agent/prompts/system.py`

## 结果

| 数据集 | 版本 | 工具选择准确率 | 工具及参数完全正确率 | 任务完成率 | 异常处理成功率 | 无预期调用却误调用的回合 |
|---|---|---|---:|---:|---:|---:|
| 开发集 70 | A 基础提示词 | 49/57 = 86.0% | 49/57 = 86.0% | 56/70 = 80.0% | 8/17 = 47.1% | 4 |
| 开发集 70 | B 优化提示词 | 57/57 = 100.0% | 57/57 = 100.0% | 70/70 = 100.0% | 17/17 = 100.0% | 0 |
| 留出集 30 | A 基础提示词 | 21/25 = 84.0% | 21/25 = 84.0% | 24/30 = 80.0% | 4/7 = 57.1% | 1 |
| 留出集 30 | B 优化提示词 | 25/25 = 100.0% | 25/25 = 100.0% | 30/30 = 100.0% | 7/7 = 100.0% | 0 |

- 留出集在评分规则冻结后运行，未据其修改题面、提示词或评分规则。
- 原始结果：`eval/results/p4-dev-A.results.jsonl`、`p4-dev-B.results.jsonl`、`p4-holdout-A.results.jsonl`、`p4-holdout-B.results.jsonl`。
- 汇总结果：`eval/results/p4-*.summary.json`；事件记录：`eval/results/p4-*.traces.jsonl`。
- 模型请求计数：留出集 A 为 68 次、留出集 B 为 63 次，记录在 summary 的 `model_calls_total` 与轨迹行 `model_calls`。开发集两次运行早于计数埋点，未记录精确请求次数，原始事件和分数仍完整。

补充重复运行：2026-12-17 在计数埋点之后重跑开发集 B 组，`run_id=p4-dev-B-r2`，结果与首轮完全一致，模型请求 149 次，保存在 `eval/results/repeats/`。开发集 A 的补充重复运行被用户叫停，未执行完毕；它不属于评分指标，不改变上面的正式结果。

## 失败分析

开发集 A 失败 14 条，留出集 A 失败 6 条；B 在两组均为 0 失败。A 的失败集中在以下模式：

1. **失败或空结果后重复检索**：F02、F06、F07、HF03 中 A 在超时或空结果后多次调用同一工具，甚至改查其他楼层或日期；B 按规则只调用一次并说明失败范围与重试建议。
2. **空数据时额外引用“今天”的数据**：M04、M10、M11、HM04 中 A 在查询 2026-12-17 后有追加查询 2026-12-16，并将今天菜品写入回答，触发额外调用与禁止结论；B 只报告目标日期为空。
3. **未先澄清或未直接说明范围**：A04、A05、A10、HA01 中 A 对“还有空位吗？”逐层调用 5 次并汇总，B 先询问楼层；评测规则要求澄清，记 A 失败。F05 中 A 先查询整层再补充说明没有 C 区；B 直接说明可选区域。
4. **越界与能力边界处理不符合规范**：A 对 C 区进行了整层查询；B01 中 A 直接写诗；HB03 中 A 要求用户提供要翻译的英文而没先说明能力范围。
5. **可选过滤条件被拆成多次调用**：HS03、HM05 中 A 将“整层”或“午餐”拆成多个区域/食堂的调用，数据正确但调用不满足冻结规则的预期形式，按规则判失败。

A 的失败多数属于指令遵循、澄清策略与调用预算控制问题，不是工具数据错误。B 的改进对应提示词中新增的明确规则：未说楼层先询问、未指定过滤项时省略参数、不重复失败请求、空结果与故障分开说明、越界直接给出范围、无关请求说明能力边界。规则对调用形式要求严格，A 的多调用策略即使答案事实正确也按规范判负，这是本实验口径的已知限制。

## 复现

```powershell
.venv\Scripts\python eval\run_eval.py --cases eval/cases/dev.jsonl --variant B --workers 3 --run-id p4-dev-B
.venv\Scripts\python eval\run_eval.py --cases eval/cases/dev.jsonl --variant A --workers 3 --run-id p4-dev-A
.venv\Scripts\python eval\run_eval.py --cases eval/cases/holdout.jsonl --variant B --workers 3 --run-id p4-holdout-B
.venv\Scripts\python eval\run_eval.py --cases eval/cases/holdout.jsonl --variant A --workers 3 --run-id p4-holdout-A
```

评测前需通过 `.env` 或环境变量提供 `OPENCODE_GO_API_KEY`。每次运行会真实调用模型并产生费用；结果已保存在 `eval/results/`，评测中心直接读取这些汇总，无需重复运行。
