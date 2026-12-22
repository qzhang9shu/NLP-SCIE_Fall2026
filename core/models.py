"""数据模型（dataclass）。

硬性约束：全项目用 dataclass 承载数据，禁止用元组下标访问字段。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Word:
    """学习记录（words 表，扩展后，见规格 6.1）。"""

    word: str
    meaning: str
    id: int | None = None
    phonetic: str = ""
    definition_en: str = ""
    example: str = ""
    example_trans: str = ""
    tags: str = ""
    frequency: int | None = None
    collins_star: int = 0
    # SM-2 记忆状态
    ef: float = 2.5
    interval_days: int = 0
    repetitions: int = 0
    stability: float | None = None
    # 统计
    correct_count: int = 0
    wrong_count: int = 0
    review_count: int = 0
    last_review: str = ""
    next_review: str = ""
    mastered: int = 0
    book: str = "CET4-1039"
    created_at: str = ""
    updated_at: str = ""


@dataclass
class StudyLog:
    """学习日志（study_logs 表，见规格 6.2），驱动遗忘分析。"""

    word: str
    id: int | None = None
    book: str = ""
    mode: str = ""
    quality: int = 0
    interval_before: int = 0
    elapsed_days: int = 0
    remembered: int = 0
    answer_text: str = ""
    ts: str = ""


@dataclass
class Settings:
    """应用设置（带默认值），持久化于 settings 表（KV）。"""

    daily_goal_new: int = 20
    daily_goal_review: int = 50
    daily_ratio: float = 2.5  # 复习 : 新词，用来联动两个目标值
    order_mode: str = "review_first"  # review_first / new_first / mixed
    team_name: str = "Group 5"  # 侧边栏品牌后面跟的小字
    theme: str = "light"
    online_enabled: bool = True
    dict_providers: str = "{}"  # JSON 字符串
    api_keys: str = "{}"  # JSON 字符串
    llm_base_url: str = ""  # OpenAI 兼容接口地址（LLM 出题/讲解/对话用）
    llm_api_key: str = ""
    llm_model: str = ""


@dataclass
class DictEntry:
    """词典条目（多源统一模型，见规格 8.2）。"""

    word: str
    phonetic: str = ""
    definitions: list[str] = field(default_factory=list)  # 英文释义
    translations: list[str] = field(default_factory=list)  # 中文释义
    examples: list[str] = field(default_factory=list)
    pos: str = ""
    frequency: int | None = None
    collins_star: int = 0
    source: str = "offline"


@dataclass
class MemoryState:
    """外部记忆档案（memory_state 表，见规格 P8-2）。

    scope/key 唯一确定一条档案；payload 是检索用精炼档案的 JSON 内容。
    """

    scope: str
    key: str
    payload: dict = field(default_factory=dict)
    updated_at: str = ""
