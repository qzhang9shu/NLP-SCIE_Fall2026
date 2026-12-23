# P5 交付与复验记录

- 日期：2026-12-16（上海）
- 代码形态：`项目实体v5.0`，历史版本保留原样
- 已验证模型：仅 OpenCode Go `deepseek-v4.1-flash`，验证日期 2026-12-16
- 未实测模板：DeepSeek 官方、OpenAI、通义千问、硅基流动、智谱 GLM、火山引擎方舟、OpenRouter、Ollama；界面均标为模板

## 干净环境复验

1. 使用系统 Python 3.12.10 在临时目录新建独立虚拟环境。
2. 仅按 `requirements.txt` 安装：`.venv\Scripts\python -m pip install -r requirements.txt`；不复制现有 `.venv`。
3. 在项目根目录执行该临时解释器的 `python -m pytest -q`：**132 passed in 9.39s**。
4. 导入检查 `import api.app, campus_agent.agent` 输出 `clean import OK`。
5. 临时虚拟环境已删除。

前端干净安装复验：

- 在 `web` 目录执行 `npm ci --no-audit --no-fund` 后执行 `npm run build`。
- 使用 Vite 5.4.21，40 个模块转换完成，生成 `dist/index.html`、CSS 与 JS 资源。
- 依赖锁文件 `web/package-lock.json` 已保留；`web/node_modules/` 已忽略，不随交付包提交。

交付包：

- 路径：`D:\自然语言处理项目\交付\项目实体v5.0.zip`
- 文件数 102，压缩后约 2.8 MB
- 包含源码、`web/dist`、模拟数据、100 条用例、评分规范、P4 结果与轨迹、截图、报告和答辩步骤
- 不包含 `.venv`、`web/node_modules`、`logs`、`.pytest_cache`、`__pycache__`、`.env`
- 打包前对全目录与压缩内容做真实密钥字符串扫描，命中 0 次

## 本轮验收命令与结果

- `.venv\Scripts\python -m pytest -q`：**132 passed**。
- `.venv\Scripts\python cli.py --replay logs\events.jsonl`：真实 P0 调用记录回放通过。
- 浏览器端到端：真实 OpenCode Go 询问“图书馆三楼还有空位吗？”返回 42 个空位；自定义兼容接口配置完成测试连接、测试工具调用、保存后密钥清空、切换配置对话，日志无测试密钥。
- 模型列表：配置页“获取模型”对真实 OpenCode Go 接口返回 `deepseek-v4.1-flash` 与 `iceman-contributor-free`，点击可回填；失败时保留手动输入。
- 评测中心读取最终四份 summary：开发集 A/B 与留出集 A/B 四格全部有结果，未运行数为 0。

## 脱敏检查

- 全项目扫描不含真实 OpenCode Go 密钥字符串；不存在 `.env` 文件。
- `.env.example` 仅保留占位符；`logs/`、`.env`、`web/node_modules/` 在 `.gitignore` 中。
- 项目代码与文档中的 `sk-...`、`Bearer ...` 样式的串只出现在脱敏测试数据与规则示例中，不是真实密钥。
- 事件记录写入前由 `trace.py` 对文本、错误消息、嵌套参数做 `[REDACTED]`；评测轨迹保存同样经过脱敏。

## 交付清单对应

| 交付项 | 位置 |
|---|---|
| v5.0 源码、依赖、启动说明 | `campus_agent/`、`api/`、`web/`、`cli.py`、`requirements.txt`、`README.md` |
| 模拟数据与 `.env.example` | `campus_agent/data/`、`.env.example` |
| 多模型配置与四页面界面 | `README.md`、`docs/p3/screenshots/` |
| 真实模型完整调用记录 | `logs/events.jsonl`、`logs/p1_events.jsonl`、`logs/web_events.jsonl`；交付包内另有 `eval/results/*.traces.jsonl` |
| 失败处理说明 | `README.md`、`docs/p3/README.md`、`docs/p4/README.md` |
| 四份接口与契约测试 | `项目文档/v5.0-开发协作/contracts.schema.json`、`examples.json`、`check-contracts.cjs` |
| 100 条用例与评分规范 | `eval/cases/dev.jsonl`、`eval/cases/holdout.jsonl`、`eval/rules/scoring_spec.md` |
| A/B 结果与失败分析 | `eval/results/p4-*.jsonl`、`docs/p4/README.md`、`docs/课程报告.md` |
| 课程报告 | `docs/课程报告.md` |
| 答辩演示步骤 | `docs/答辩演示.md` |
| P6 跨模型可行性 | `docs/p6/README.md` |

## 剩余的可选事项

- P6 跨模型实验因当前 OpenCode Go 工作区只开放 `deepseek-v4.1-flash` 而未执行，其他模型的权限提示记录在 `docs/p6/README.md`；需要账号持有人在控制台开启模型访问或提供其他厂商 Key。
- 课程报告 5.3 的成员姓名需要项目组按实际名单填写。

## 仍在运行的服务

最终演示服务通过 FastAPI + Uvicorn 运行在 `http://127.0.0.1:8000`；由进程环境变量提供 OpenCode Go 密钥，密钥不落盘。重启命令见 `README.md`。
