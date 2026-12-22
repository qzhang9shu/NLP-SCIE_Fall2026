# P6 跨模型实验可行性记录

- 日期：2026-12-17（上海）
- 状态：未执行，等待账号开放其他模型
- 计划依据：实施方案 P6，可选扩展，取决于可用模型和调用预算

## 已做的探测

使用当前工作区的 OpenCode Go 凭据做了最小探测请求，没有修改项目配置，也没有把凭据写入仓库。

1. `GET /inference/go/v1/models` 返回 200，当前工作区可见的模型 ID 为：
   - `deepseek-v4.1-flash`
   - `iceman-contributor-free`
2. 直接用其他目录模型做最小聊天请求时：
   - `deepseek-v4-pro`、`glm-5.3-flash`、`kimi-k3`：HTTP 403 `permission_error`，提示该模型在当前工作区未启用，需要在 OpenCode Go 控制台调整模型访问权限。
   - `glm-5.2`、`hy3`：HTTP 400，提示模型不包含在 OpenCode Go 套餐内。
   - `iceman-contributor-free`：HTTP 400，提示使用前需要在控制台隐私设置中开启允许在请求数据上训练的服务端点。
3. 只有 `deepseek-v4.1-flash` 的最小请求成功，因此无法在同一 OpenCode Go 工作区完成第二模型的正式评测。

补充探测：还尝试了 OpenCode Zen 免费模型。`glm-5.3-flash-free` 与 `minimax-m3.1-flash-free` 返回 HTTP 400 `Upstream request failed: Model is unavailable.`，`deepseek-v4.1-flash-free` 返回 HTTP 429 `FreeUsageLimitError`。没有调用任何付费模型，也没有产生可用的第二模型结果。

## 需要的用户操作

- 在 OpenCode Go 控制台为本工作区启用至少一个其他模型，或为 iceman-contributor-free 打开对应的隐私训练选项；或者提供其他兼容厂商的独立 API Key。
- 这是账号权限和隐私设置，只能由账号持有人操作；本项目不会代为修改账号设置。

## 启用后的运行方式

基座代码已支持模型覆盖，无需改代码。设置环境变量后运行同一批用例和评分程序即可：

```powershell
$env:OPENCODE_GO_MODEL = "模型ID"
.venv\Scripts\python eval\run_eval.py --cases eval\cases\holdout.jsonl --variant B --workers 3 --run-id p6-<模型ID>-holdout-B
```

结果会按相同评分规范写入 `eval/results/`。跨模型实验属于可选项，未执行不阻塞 P0–P5 的课程交付。
