"""集中配置：路径、数据库连接参数与默认设置常量。

所有可调参数统一收敛到本模块，禁止在 UI 或服务层散落魔法值。
便携要求：运行时数据（数据库 / 设置 / 日志）统一写入程序目录下的 data/。
"""
from __future__ import annotations

import sys
from pathlib import Path


def app_dir() -> Path:
    """程序目录（便携）。

    源码运行 = 项目根目录；PyInstaller 打包后 = exe 所在目录。
    运行态数据只写该目录（不写 _MEIPASS 只读资源区）。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------
BASE_DIR: Path = app_dir()
DATA_DIR: Path = BASE_DIR / "data"
ASSETS_DIR: Path = BASE_DIR / "assets"
LOGS_DIR: Path = DATA_DIR / "logs"

# 运行时学习数据库（新 schema）
DB_PATH: Path = DATA_DIR / "words.db"

# 旧版根目录 words.db（仅用于一次性无损迁移读取；迁移后保留原文件不删除）
LEGACY_DB_PATH: Path = BASE_DIR / "words.db"

# 离线词典（ECDICT，只读；由 tools/fetch_ecdict.py 生成）
ECDICT_DB_PATH: Path = DATA_DIR / "ecdict.db"

# 自定义近义词表（一行一组，词之间用逗号或竖线分隔；设置页里可以维护）
SYNONYMS_PATH: Path = DATA_DIR / "synonyms.txt"

# 每日一句（一行一句，格式「句子|作者」，可不写作者）
QUOTES_PATH: Path = DATA_DIR / "quotes.txt"

# 同义词词林扩展版（一行一组：编码 词 词 词；缺失时判分自动退回字面规则）
CILIN_PATH: Path = DATA_DIR / "cilin.txt"

# 内置分纲词单目录（学习词库来源）
WORDLISTS_DIR: Path = ASSETS_DIR / "wordlists"


# ---------------------------------------------------------------------------
# SQLite 连接参数
# ---------------------------------------------------------------------------
DB_TIMEOUT_SECONDS: float = 5.0
DB_ISOLATION_LEVEL: str | None = None  # None = 默认（由事务上下文控制提交）


# ---------------------------------------------------------------------------
# 默认设置常量
# ---------------------------------------------------------------------------
DEFAULT_DAILY_GOAL_NEW: int = 20
DEFAULT_DAILY_GOAL_REVIEW: int = 50
DEFAULT_THEME: str = "light"
DEFAULT_ONLINE_ENABLED: bool = True

# ---------------------------------------------------------------------------
# LLM 默认值（OpenAI 兼容接口）
# ---------------------------------------------------------------------------
DEFAULT_LLM_MODEL: str = "deepseek-chat"
LLM_MAX_RETRIES: int = 1
LLM_TIMEOUT_SECONDS: float = 8.0


def ensure_directories() -> None:
    """创建运行时目录（data/、data/logs/），幂等。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
