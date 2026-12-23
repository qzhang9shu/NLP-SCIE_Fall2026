# 校园智能查询助手 v5.0

基于大语言模型 Function Calling 的校园生活查询 Agent。提供图书馆座位与食堂菜单两个模拟数据工具，模型自主选择工具与参数，程序完成参数校验、事件记录和回答生成。

已实现：多模型配置与自定义 API Key、SSE 实时执行过程、脱敏 JSONL 轨迹、评测中心、100 条评测集与 A/B 提示词对照实验。

## 环境与依赖

- Python 3.12.10，虚拟环境 `.venv`
- 依赖版本：pydantic 2.14.4、pytest 9.2.0、fastapi 0.168.1、uvicorn 0.58.0、httpx2 2.18.1
- Node.js v24.14.1、npm 11.11.0；前端 React 18 + TypeScript 5 + Vite 5

```powershell
# 在仓库根目录执行
cd 项目实体v5.0
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web
npm install
npm run build
cd ..
```

## 模型配置与密钥

默认模型为 OpenCode Go 套餐的 `deepseek-v4.1-flash`，接口地址 `https://opencode.ai/inference/go/v1`。

1. 复制 `.env.example` 为 `.env`，将 `OPENCODE_GO_API_KEY` 改为自己的 Key；或在当前终端设置同名环境变量。`.env` 已被忽略，不要提交到版本库。
2. 也可以启动 Web 后进入“模型配置”，选择服务商预设或自定义 OpenAI 兼容接口，填写 Base URL、模型名和自己的 API Key。
3. OpenCode Go 已通过真实 Function Calling 链路验证并标记“已实测”；DeepSeek、OpenAI、通义千问、硅基流动、智谱、火山引擎、OpenRouter、Ollama 和自定义入口作为模板提供，实际可用性取决于对应账号与模型，未实测前不承诺兼容。
4. API Key 只保存在当前浏览器会话对应的服务端内存或环境变量中，配置列表和接口响应只返回是否已设置及来源；切换接口地址时不会沿用旧地址的密钥。
5. 配置页支持向兼容接口请求模型列表并点击填入；获取失败或接口不支持时可以继续手动填写模型名称。

## 启动 Web

双击本目录下的 `启动助手.bat` 即可：首次运行会自动创建 `.venv`、安装 Python 依赖；如果 `web\dist` 尚未构建，会先调用 npm 安装前端依赖并构建（需要本机已安装 Node.js 与 npm），随后启动服务并打开 `http://127.0.0.1:8000`；如果 8000 端口已有服务在运行，会直接打开页面。首次使用仍需在“模型配置”填写自己的 API Key（或先按上一节配置 `.env`）。

也可以手动启动：

```powershell
# 项目根目录执行；如通过 .env 提供密钥则无需先设置环境变量
.venv\Scripts\python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000`。页面包括：

- **智能查询**：对话、模型切换、座位区域卡、菜单卡、右侧实时执行过程；支持多轮追问和 SSE 逐步显示。
- **执行详情**：按顺序回放事件，显示工具调用、参数、返回结果、耗时和原始事件 JSON，不展示模型内部推理。
- **模型配置**：服务商预设、自定义接口、连接测试、工具调用测试；保存后密钥输入框清空。
- **评测中心**：开发集/留出集 × A/B 对照矩阵、四项指标、分类结果与失败用例；未运行的组合显示“未运行”。

模拟数据的“今天”固定为上海日期 `2026-12-16`，与评测的模拟时间一致。

## 命令行 P0 流程

```powershell
# 单条问题
.venv\Scripts\python cli.py "三楼还有空位吗"

# 交互输入，支持多轮追问；输入 exit 退出
.venv\Scripts\python cli.py

# 校验并回放脱敏事件
.venv\Scripts\python cli.py --replay logs\events.jsonl
```

命令行默认演示日期为 2026-12-16，可用 `--today YYYY-MM-DD` 覆盖；事件写入 `logs/events.jsonl`，可用 `--log PATH` 更改。

## 运行测试

```powershell
.venv\Scripts\python -m pytest -q
```

当前结果：`132 passed`。测试覆盖两个模拟工具及错误码、事件校验/脱敏/回放、mock HTTP 兼容接口的 Function Calling 全链路、模型列表、工具超时/失败注入、部分失败保留、多轮与复合查询、FastAPI 接口与密钥隔离、SSE 事件，以及评分程序。

测试所需的案例数据（如 `eval/cases/p2_basic.jsonl`）随仓库提交在 `eval/cases/` 中。

## 评测与实验

- 评分规范：`eval/rules/scoring_spec.md`，版本 `1.0.0`，2026-12-16 冻结。
- 开发集 `eval/cases/dev.jsonl` 70 条，留出集 `eval/cases/holdout.jsonl` 30 条；分类与分母规则见规范。
- 运行真实评测：

```powershell
.venv\Scripts\python eval\run_eval.py --cases eval/cases/dev.jsonl --variant B --workers 3 --run-id p4-dev-B
.venv\Scripts\python eval\run_eval.py --cases eval/cases/holdout.jsonl --variant A --workers 3 --run-id p4-holdout-A
```

- 结果写入 `eval/results/`：`<run_id>.results.jsonl` 保存 EvalResult，`<run_id>.traces.jsonl` 保存脱敏事件，`<run_id>.summary.json` 保存汇总。评测中心直接读取这些汇总；重复运行会产生模型费用。
- 正式结果摘要见 `docs/p4/README.md`；P2 基础评测过程见 `docs/p2/README.md`。

## 失败处理说明

- 工具参数缺失、字段多余、类型错误、无效日期返回 `INVALID_ARGS`；楼层、区域、食堂或餐次越界返回 `OUT_OF_RANGE`；未知工具返回 `UNKNOWN_TOOL`；工具执行超时返回 `TOOL_TIMEOUT` 且 `retryable=true`；模拟文件损坏或数据矛盾返回 `TOOL_FAILURE`。失败时统一为 `ok=false`、`data=null`、`error` 包含 `code`、`message`、`retryable`，不会冒充零空位或空菜单。
- 模型认证、限流、超时、服务不可用、返回结构异常分别归类为 `AUTH`、`RATE_LIMIT`、`MODEL_TIMEOUT`、`MODEL_UNAVAILABLE`、`MODEL_PROTOCOL`。`run_turn` 将这些错误转为终止性 `error` 事件并返回可展示提示，本轮消息不写入对话历史。
- 每轮最多请求模型 5 次，达到上限仍未得到最终回答时发出 `TURN_LIMIT`，不再发起下一次模型请求，本轮不提交历史。
- `trace.py` 校验事件结构与配对；`seq` 不连续、`elapsed_ms` 倒退、`tool_result` 没有先行 `tool_call`、`call_id` 重复或回合结束时仍有未配对调用都会被拒绝。写入前对文本、错误消息和嵌套工具参数中的敏感值做 `[REDACTED]` 脱敏，再校验并追加 JSONL。
- 模型调用失败时 `run_turn` 回滚本轮消息并保留已发事件；复合查询中一条工具失败时保留另一条成功结果，不把失败当作空数据。

## 目录

```text
campus_agent/
  agent.py       run_turn、ConversationHistory、轮次与回滚
  registry.py    两个工具声明与唯一分发入口
  prompts/       A/B 系统提示词
  tools/         图书馆座位与食堂菜单工具
  data/          本地模拟数据快照
  providers/     模型配置、预设、协议与检测
  trace.py       事件校验、脱敏、JSONL 写入与回放
api/             FastAPI 会话、配置、SSE、轨迹与评测接口
web/             React + TypeScript + Vite 前端源码与构建产物
cli.py           命令行入口
eval/            测试用例、fixture、评分程序与实验结果
eval/rules/      评分规范文档
tests/           单元测试、mock 服务端与接口测试
docs/            P0–P4 记录、截图、课程报告与答辩步骤
logs/            本地运行记录，已忽略
```

## 安全与数据

- 数据均为本地教学模拟快照，不对接真实图书馆或食堂系统。
- 仓库不包含真实 API Key；`.env`、`logs/` 和 `web/node_modules/` 已忽略；`.env.example` 只含占位符。
- 评测期望答案只由评分程序读取，不进入模型上下文。
