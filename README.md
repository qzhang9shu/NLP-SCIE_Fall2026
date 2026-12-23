# 校园智能查询助手 v5.0

基于大语言模型 Function Calling 的校园生活查询 Agent。提供图书馆座位与食堂菜单两个模拟数据工具，模型自主选择工具与参数，程序完成参数校验、事件记录和回答生成。前端为 React 单页应用，后端为 FastAPI。

已实现：多模型配置与自定义 API Key、SSE 实时执行过程、脱敏 JSONL 轨迹、评测中心、100 条评测集与 A/B 提示词对照实验。

## 仓库结构

```text
README.md               本文件：项目介绍、运行环境与使用说明
requirements.txt        Python 依赖清单（与 项目实体v5.0/requirements.txt 一致）
zryy.py                 可选的单文件 tkinter 桌面版
项目实体v5.0/           v5.0 完整项目（主交付）
  README.md             详细说明（失败处理、评测、目录等）
  api/ campus_agent/ web/ cli.py eval/ tests/ docs/
  requirements.txt      与仓库根目录相同的依赖清单
```

## 运行环境

- Windows 10/11，Python 3.12（开发与测试环境为 3.12.10）
- Node.js 24 / npm 11（仅构建前端时需要，开发环境为 v24.14.1 / 11.11.0）
- Python 依赖见 [requirements.txt](requirements.txt)：pydantic 2.14.4、pytest 9.2.0、fastapi 0.168.1、uvicorn 0.58.0、httpx2 2.18.1

## 快速开始

以下命令在仓库根目录的 PowerShell 或 cmd 中执行：

```powershell
cd 项目实体v5.0
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web
npm install
npm run build
cd ..
```

也可以直接双击 `项目实体v5.0\启动助手.bat`：它会自动创建 `.venv` 并安装 Python 依赖；如果 `web\dist` 尚未构建，会尝试调用 npm 安装前端依赖并构建（需要本机已安装 Node.js 与 npm），然后启动服务并打开浏览器。

手动启动 Web（在 `项目实体v5.0` 目录执行）：

```powershell
.venv\Scripts\python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000`。页面包括：

- **智能查询**：对话、模型切换、座位区域卡、菜单卡、右侧实时执行过程；支持多轮追问和 SSE 逐步显示。
- **执行详情**：按顺序回放事件，显示工具调用、参数、返回结果、耗时和原始事件 JSON，不展示模型内部推理。
- **模型配置**：服务商预设、自定义接口、连接测试、工具调用测试；保存后密钥输入框清空。
- **评测中心**：开发集/留出集 × A/B 对照矩阵、四项指标、分类结果与失败用例；未运行的组合显示“未运行”。

模拟数据的“今天”固定为上海日期 `2026-12-16`，与评测的模拟时间一致。

## 模型配置与密钥

默认模型为 OpenCode Go 套餐的 `deepseek-v4.1-flash`，接口地址 `https://opencode.ai/inference/go/v1`。

1. 在 `项目实体v5.0` 目录中复制 `.env.example` 为 `.env`，把 `OPENCODE_GO_API_KEY` 改为自己的 Key；或在该终端设置同名环境变量。`.env` 已被忽略，不要提交到版本库。
2. 也可以启动 Web 后进入“模型配置”，选择服务商预设或自定义 OpenAI 兼容接口，填写 Base URL、模型名和自己的 API Key。
3. OpenCode Go 已通过真实 Function Calling 链路验证并标记“已实测”；DeepSeek、OpenAI、通义千问、硅基流动、智谱、火山引擎、OpenRouter、Ollama 和自定义入口作为模板提供，实际可用性取决于对应账号与模型，未实测前不承诺兼容。
4. API Key 只保存在当前浏览器会话对应的服务端内存或环境变量中，配置列表和接口响应只返回是否已设置及来源；切换接口地址时不会沿用旧地址的密钥。

不配置 Key 时页面和命令行仍可启动，但调用模型会返回认证类错误提示；可按提示在“模型配置”中填写自己的 Key。

## 命令行查询

在 `项目实体v5.0` 目录执行：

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

在 `项目实体v5.0` 目录执行：

```powershell
.venv\Scripts\python -m pytest -q
```

共 132 项测试，覆盖两个模拟工具及错误码、事件校验/脱敏/回放、mock HTTP 兼容接口的 Function Calling 全链路、模型列表、工具超时/失败注入、部分失败保留、多轮与复合查询、FastAPI 接口与密钥隔离、SSE 事件，以及评分程序。测试所需的案例数据随仓库提交在 `项目实体v5.0/eval/cases/`。

## 评测与实验

以下命令在 `项目实体v5.0` 目录执行，重复运行会产生模型费用：

```powershell
.venv\Scripts\python eval\run_eval.py --cases eval\cases\dev.jsonl --variant B --workers 3 --run-id p4-dev-B
.venv\Scripts\python eval\run_eval.py --cases eval\cases\holdout.jsonl --variant A --workers 3 --run-id p4-holdout-A
```

- 评分规范：`eval/rules/scoring_spec.md`，版本 `1.0.0`，2026-12-16 冻结。
- 开发集 `eval/cases/dev.jsonl` 70 条，留出集 `eval/cases/holdout.jsonl` 30 条，查看全部集合见 `eval/cases/`。
- 结果写入 `eval/results/`：`<run_id>.results.jsonl` 保存 EvalResult，`<run_id>.traces.jsonl` 保存脱敏事件，`<run_id>.summary.json` 保存汇总。评测中心直接读取这些汇总；原始结果与轨迹文件不随仓库提交，仓库保留已运行的汇总文件。
- 正式结果摘要见 `项目实体v5.0/docs/p4/README.md`；P2 基础评测过程见 `项目实体v5.0/docs/p2/README.md`。

## 可选：单文件桌面版 zryy.py

仓库根目录的 [zryy.py](zryy.py) 是一个独立的单文件 tkinter 桌面版（可选演示，不属于 v5.0 主实现），提供座位/菜单查询、工具调用过程展示和可选的大模型调用。在仓库根目录执行：

```powershell
python zryy.py
```

- 需要自带 tkinter 的 Python（Windows 官方 Python 安装包已包含）。
- 未配置 API Key 或未安装 `openai` 时自动切换到本地规则模式，可直接查询内置模拟数据；配置 `AGENT_LLM_API_KEY`、`DEEPSEEK_API_KEY` 或 `OPENAI_API_KEY` 后使用 DeepSeek `deepseek-chat`（OpenAI 兼容接口，需先 `pip install openai`）。
- 运行轨迹写入当前目录下的 `logs/gui_traces.jsonl`，该目录已被忽略。

## 安全与数据

- 数据均为本地教学模拟快照，不对接真实图书馆或食堂系统。
- 仓库不包含真实 API Key；`.env`、`.venv/`、`logs/`、`web/node_modules/`、`web/dist/` 已忽略；`.env.example` 只含占位符。
- 评测期望答案只由评分程序读取，不进入模型上下文；评测用例文件不含密钥。

## 更多说明

失败处理、事件脱敏、模型错误分类、目录说明与阶段记录见 [项目实体v5.0/README.md](项目实体v5.0/README.md) 与 `项目实体v5.0/docs/`。
