# legacy/ —— 旧 Tkinter 版本归档

本目录归档从「单文件 Tkinter 桌面版」遗留下来的旧文件，仅供历史参考，不再被运行或被任何新代码引用：

- `database.py` —— 旧 SQLite 数据层（含旧 words 表结构：`consecutive_correct` 等）
- `memory.py` —— 旧固定间隔记忆算法（1/3/7/14 天），已由 `core/scheduler.py`（SM-2，P3）取代
- `import_vocab.py` —— 旧 CSV 导入工具

新架构的数据访问统一走 `core/`（`word_repo` / `study_log_repo` / `settings_repo`），
迁移逻辑在 `core/database.py`（`migrate_legacy` / `migrate_if_needed`）。
